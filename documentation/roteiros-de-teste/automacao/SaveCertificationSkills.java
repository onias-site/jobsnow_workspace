import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;

import com.ccp.constants.CcpOtherConstants;
import com.ccp.decorators.CcpJsonRepresentation;
import com.ccp.dependency.injection.CcpDependencyInjection;
import com.ccp.implementations.db.bulk.elasticsearch.CcpElasticSerchDbBulk;
import com.ccp.implementations.db.crud.elasticsearch.CcpElasticSearchCrud;
import com.ccp.implementations.db.query.elasticsearch.CcpElasticSearchQueryExecutor;
import com.ccp.implementations.db.utils.elasticsearch.CcpElasticSearchDbRequest;
import com.ccp.implementations.http.apache.mime.CcpApacheMimeHttp;
import com.ccp.implementations.json.gson.CcpGsonJsonHandler;
import com.ccp.implementations.password.mindrot.CcpMindrotPasswordHandler;
import com.ccp.local.testings.implementations.CcpLocalInstances;
import com.ccp.local.testings.implementations.cache.CcpLocalCacheInstances;
import com.vis.business.bots.skill.VisSupportSkillWords;
import com.vis.business.skill.VisBusinessSkillFixHierarchyItem;
import com.vis.business.skill.VisBusinessSkillSuggestionApply;
import com.vis.entities.VisEntitySkill;
import com.vis.entities.VisEntitySkillApproved;
import com.vis.entities.VisEntitySkillFixHierarchyItemApproved;
import com.vis.json.fields.validation.VisSkillFixHierarchyTypes;

/**
 * Executor do script 163 (2026-12-07): cadastra as certificacoes como habilidades pelos motores dos comandos do
 * operador do bot de suporte, com as mesmas recusas deles (VisSupportSkillWords):
 * <ul>
 * <li>/salvarHabilidade: a certificacao (sigla) com os sinonimos (nome por extenso, siglas antigas, codigos da prova)
 * vai ao VisBusinessSkillSuggestionApply; habilidade que ja existe so ganha os sinonimos que nao tinha;</li>
 * <li>/alterarHierarquiaDeHabilidades add: cada pai da linha e os ancestrais gravados dele vao ao
 * VisBusinessSkillFixHierarchyItem (o parent do vis_skill guarda a hierarquia achatada, como SPRINGBOOT: JAVA, JVM).</li>
 * </ul>
 * Recusas (como o bot): palavra fora de 2 a 50 caracteres; certificacao sem registro que ja e sinonimo de outra
 * habilidade; sinonimo ja conhecido como habilidade ou sinonimo de outra; pai sem registro em vis_skill. A linha recusada
 * por inteiro nao grava nada; um sinonimo recusado so sai da lista. Idempotente. Sem --gravar so mostra o plano.
 * Uso: java @target/create-entities-args.txt SaveCertificationSkills.java <arquivo.tsv> [--gravar]
 */
public class SaveCertificationSkills {

	public static void main(String[] args) throws Exception {
		CcpDependencyInjection.loadAllDependencies(
				CcpGsonJsonHandler.INSTANCE,
				CcpLocalInstances.email,
				CcpLocalInstances.instantMessenger,
				CcpLocalInstances.syncMensageriaListener,
				CcpLocalCacheInstances.mock,
				CcpMindrotPasswordHandler.INSTANCE,
				CcpElasticSerchDbBulk.INSTANCE,
				CcpApacheMimeHttp.INSTANCE,
				CcpElasticSearchDbRequest.INSTANCE,
				CcpElasticSearchCrud.INSTANCE,
				CcpElasticSearchQueryExecutor.INSTANCE
		);
		boolean write = List.of(args).contains("--gravar");
		List<String> lines = Files.readAllLines(Path.of(args[0]), StandardCharsets.UTF_8);

		// cada palavra (habilidade ou sinonimo) pertence a uma unica linha do arquivo
		Map<String, String> ownerOfTheWord = new HashMap<>();
		int refusedLines = 0, refusedSynonyms = 0, created = 0, synonymsAdded = 0, parentsAdded = 0, failures = 0;

		for (String line : lines.subList(1, lines.size())) {
			if(line.isBlank()) {
				continue;
			}
			String[] columns = line.split("\t", -1);
			String skill = VisSupportSkillWords.normalize(columns[0]);
			List<String> typedSynonyms = VisSupportSkillWords.split(columns.length > 1 ? columns[1] : "");
			List<String> directParents = VisSupportSkillWords.split(columns.length > 2 ? columns[2] : "");

			if(false == VisSupportSkillWords.hasValidLength(skill)) {
				System.out.println("RECUSADA " + skill + ": fora de 2 a 50 caracteres");
				refusedLines++;
				continue;
			}

			List<String> skillsToRead = new ArrayList<>();
			skillsToRead.add(skill);
			skillsToRead.addAll(directParents);
			Map<String, CcpJsonRepresentation> records = new HashMap<>();
			for (CcpJsonRepresentation skillRecord : VisSupportSkillWords.getSkillRecords(skillsToRead)) {
				records.put(skillRecord.getAsString(VisEntitySkill.Fields.skill), skillRecord);
			}

			List<String> missingParents = new ArrayList<>();
			for (String parent : directParents) {
				if(false == records.containsKey(parent)) {
					missingParents.add(parent);
				}
			}
			if(false == missingParents.isEmpty()) {
				System.out.println("RECUSADA " + skill + ": pais sem registro em vis_skill: " + missingParents);
				refusedLines++;
				continue;
			}

			CcpJsonRepresentation storedSkill = records.getOrDefault(skill, CcpOtherConstants.EMPTY_JSON);
			boolean newSkill = storedSkill.isEmpty();
			if(newSkill && false == VisSupportSkillWords.getKnownWords(List.of(skill)).isEmpty()) {
				System.out.println("RECUSADA " + skill + ": ja e sinonimo de outra habilidade");
				refusedLines++;
				continue;
			}
			String ownerOfTheSkill = ownerOfTheWord.putIfAbsent(skill, skill);
			if(ownerOfTheSkill != null && false == ownerOfTheSkill.equals(skill)) {
				System.out.println("RECUSADA " + skill + ": ja aparece no arquivo como sinonimo de " + ownerOfTheSkill);
				refusedLines++;
				continue;
			}

			List<String> currentSynonyms = storedSkill.getAsStringList(VisEntitySkill.Fields.synonym);
			List<String> newSynonyms = new ArrayList<>();
			for (String synonym : typedSynonyms) {
				if(synonym.equals(skill) || currentSynonyms.contains(synonym)) {
					continue;
				}
				String reason = getRefusalReason(synonym, skill, ownerOfTheWord);
				if(reason != null) {
					System.out.println("  sinonimo recusado em " + skill + ": " + synonym + " (" + reason + ")");
					refusedSynonyms++;
					continue;
				}
				ownerOfTheWord.put(synonym, skill);
				newSynonyms.add(synonym);
			}

			// o pai direto e os ancestrais gravados dele, que o parent achatado do vis_skill repete
			Set<String> ancestors = new LinkedHashSet<>();
			for (String parent : directParents) {
				ancestors.add(parent);
				ancestors.addAll(records.get(parent).getAsStringList(VisEntitySkill.Fields.parent));
			}
			ancestors.remove(skill);
			List<String> currentParents = storedSkill.getAsStringList(VisEntitySkill.Fields.parent);
			List<String> newParents = new ArrayList<>();
			for (String ancestor : ancestors) {
				if(false == currentParents.contains(ancestor)) {
					newParents.add(ancestor);
				}
			}

			boolean nothingToDo = false == newSkill && newSynonyms.isEmpty() && newParents.isEmpty();
			String plan = skill + (newSkill ? " (nova)" : " (existente)") + " sinonimos+" + newSynonyms + " pais+" + newParents;
			if(nothingToDo) {
				System.out.println("ja aplicada: " + skill);
				continue;
			}
			if(false == write) {
				System.out.println("FALTA: " + plan);
				created += newSkill ? 1 : 0;
				synonymsAdded += newSynonyms.size();
				parentsAdded += newParents.size();
				continue;
			}

			// /salvarHabilidade
			if(newSkill || false == newSynonyms.isEmpty()) {
				CcpJsonRepresentation approvedSkill = CcpOtherConstants.EMPTY_JSON
						.put(VisEntitySkillApproved.Fields.skill, skill)
						.put(VisEntitySkillApproved.Fields.synonym, newSynonyms);
				VisBusinessSkillSuggestionApply.INSTANCE.execute(approvedSkill);
			}
			// /alterarHierarquiaDeHabilidades add <pai>
			for (String parent : newParents) {
				CcpJsonRepresentation item = CcpOtherConstants.EMPTY_JSON
						.put(VisEntitySkillFixHierarchyItemApproved.Fields.skill, skill)
						.put(VisEntitySkillFixHierarchyItemApproved.Fields.parent, parent)
						.put(VisEntitySkillFixHierarchyItemApproved.Fields.type, VisSkillFixHierarchyTypes.add.name());
				VisBusinessSkillFixHierarchyItem.INSTANCE.execute(item);
			}

			CcpJsonRepresentation saved = VisSupportSkillWords.getSkillRecords(List.of(skill)).stream().findFirst().orElse(CcpOtherConstants.EMPTY_JSON);
			boolean ok = false == saved.isEmpty()
					&& saved.getAsStringList(VisEntitySkill.Fields.synonym).containsAll(newSynonyms)
					&& saved.getAsStringList(VisEntitySkill.Fields.parent).containsAll(ancestors);
			System.out.println((ok ? "gravada: " : "FALHOU: ") + plan);
			failures += ok ? 0 : 1;
			created += ok && newSkill ? 1 : 0;
			synonymsAdded += ok ? newSynonyms.size() : 0;
			parentsAdded += ok ? newParents.size() : 0;
		}

		System.out.println();
		System.out.println((write ? "gravado" : "simulacao (use --gravar)") + ": habilidades novas " + created + ", sinonimos novos " + synonymsAdded
				+ ", pais novos " + parentsAdded + ", linhas recusadas " + refusedLines + ", sinonimos recusados " + refusedSynonyms + ", falhas " + failures);
		System.exit(failures == 0 ? 0 : 2);
	}

	/** null = aceito. */
	private static String getRefusalReason(String synonym, String skill, Map<String, String> ownerOfTheWord) {
		if(false == VisSupportSkillWords.hasValidLength(synonym)) {
			return "fora de 2 a 50 caracteres";
		}
		String owner = ownerOfTheWord.get(synonym);
		if(owner != null && false == owner.equals(skill)) {
			return "ja usado no arquivo por " + owner;
		}
		if(false == VisSupportSkillWords.getKnownWords(List.of(synonym)).isEmpty()) {
			return "ja conhecido como habilidade ou sinonimo";
		}
		return null;
	}
}
