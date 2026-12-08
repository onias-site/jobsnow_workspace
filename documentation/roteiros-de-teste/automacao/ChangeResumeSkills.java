import java.util.ArrayList;
import java.util.Arrays;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Set;

import com.ccp.constants.CcpOtherConstants;
import com.ccp.decorators.CcpJsonRepresentation;
import com.ccp.decorators.CcpTimeDecorator;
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
import com.vis.entities.VisEntityResume;
import com.vis.entities.VisEntitySkill;
import com.vis.json.fields.validation.VisJsonFieldsSkills;

/**
 * Executor do script 179 (2026-12-08): troca habilidades da lista principal (skillsFromText) de um curriculo ativo, a
 * pedido do dono. Le o curriculo pela entidade, tira as habilidades pedidas, acrescenta as pedidas com os pais do
 * vis_skill, recalcula as implicitas (category parent) como a aba Habilidades (pais da lista principal fora dela) e grava
 * pela entidade, com os decorators (grupos e contadores do jn_grouper, historico do versionavel). Nao gasta a cota diaria
 * de alteracao do dono (VisEntityResumeDailyAction) e mantem invalidLinkedinAddress. A experiencia gravada (ano de
 * inicio) volta a anos, que o transformer converte de novo. Sem --gravar so mostra o que mudaria.
 * <p>
 * Uso: {@code <email> <tirar,separadas,por,virgula> <acrescentar,separadas,por,virgula> [--gravar]}
 */
public class ChangeResumeSkills {

	public static void main(String[] args) {
		if(args.length < 3) {
			System.out.println("Uso: <email> <tirar,a,b> <acrescentar,c,d> [--gravar]");
			System.exit(1);
		}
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
		String email = args[0].trim().toLowerCase();
		List<String> toRemove = Arrays.stream(args[1].split(",")).map(s -> s.trim().toUpperCase()).filter(s -> false == s.isEmpty()).toList();
		List<String> toAdd = Arrays.stream(args[2].split(",")).map(s -> s.trim().toUpperCase()).filter(s -> false == s.isEmpty()).toList();
		boolean write = List.of(args).contains("--gravar");

		CcpJsonRepresentation key = CcpOtherConstants.EMPTY_JSON.put(VisEntityResume.Fields.email, email);
		boolean active = VisEntityResume.ENTITY.exists(key);
		if(false == active) {
			System.out.println("curriculo nao esta ativo em vis_resume");
			System.exit(2);
		}
		CcpJsonRepresentation stored = VisEntityResume.ENTITY.getOneById(key);
		List<CcpJsonRepresentation> skills = stored.getAsJsonList(VisEntityResume.Fields.skill);
		System.out.println("antes: " + summary(skills));

		List<CcpJsonRepresentation> main = new ArrayList<>();
		List<CcpJsonRepresentation> others = new ArrayList<>();
		for (CcpJsonRepresentation skill : skills) {
			String category = skill.getAsString(VisJsonFieldsSkills.category);
			if("parent".equals(category)) {
				continue;
			}
			if(false == "skillsFromText".equals(category)) {
				others.add(skill);
				continue;
			}
			String name = skill.getAsString(VisJsonFieldsSkills.skill);
			if(toRemove.contains(name)) {
				System.out.println("tirando " + name);
				continue;
			}
			main.add(skill);
		}
		for (String name : toRemove) {
			boolean found = skills.stream().anyMatch(s -> "skillsFromText".equals(s.getAsString(VisJsonFieldsSkills.category)) && name.equals(s.getAsString(VisJsonFieldsSkills.skill)));
			if(false == found) {
				System.out.println("AVISO: " + name + " nao esta na lista principal");
			}
		}
		for (String name : toAdd) {
			boolean already = main.stream().anyMatch(s -> name.equals(s.getAsString(VisJsonFieldsSkills.skill)));
			if(already) {
				System.out.println("AVISO: " + name + " ja esta na lista principal");
				continue;
			}
			CcpJsonRepresentation skillKey = CcpOtherConstants.EMPTY_JSON.put(VisEntitySkill.Fields.skill, name);
			boolean exists = VisEntitySkill.ENTITY.exists(skillKey);
			if(false == exists) {
				System.out.println("ERRO: " + name + " nao existe em vis_skill");
				System.exit(3);
			}
			CcpJsonRepresentation dictionarySkill = VisEntitySkill.ENTITY.getOneById(skillKey);
			List<String> parents = dictionarySkill.getOrDefault(VisEntitySkill.Fields.parent, () -> List.of());
			CcpJsonRepresentation item = CcpOtherConstants.EMPTY_JSON
					.put(VisJsonFieldsSkills.skill, name)
					.put(VisJsonFieldsSkills.word, name)
					.put(VisJsonFieldsSkills.type, "skillsFromResume")
					.put(VisJsonFieldsSkills.category, "skillsFromText");
			CcpJsonRepresentation itemWithParents = parents.isEmpty() ? item : item.put(VisJsonFieldsSkills.parent, parents);
			System.out.println("acrescentando " + name + " pais " + parents);
			main.add(itemWithParents);
		}
		Set<String> mainNames = new LinkedHashSet<>();
		main.forEach(s -> mainNames.add(s.getAsString(VisJsonFieldsSkills.skill)));
		Set<String> implicit = new LinkedHashSet<>();
		for (CcpJsonRepresentation skill : main) {
			List<String> parents = skill.getOrDefault(VisJsonFieldsSkills.parent, () -> List.of());
			parents.stream().filter(p -> false == mainNames.contains(p)).forEach(implicit::add);
		}
		List<CcpJsonRepresentation> newSkills = new ArrayList<>(others);
		newSkills.addAll(main);
		for (String parent : implicit) {
			CcpJsonRepresentation item = CcpOtherConstants.EMPTY_JSON
					.put(VisJsonFieldsSkills.skill, parent)
					.put(VisJsonFieldsSkills.word, parent)
					.put(VisJsonFieldsSkills.type, "parent")
					.put(VisJsonFieldsSkills.category, "parent");
			newSkills.add(item);
		}
		System.out.println("depois: " + summary(newSkills));

		int experienceStartYear = stored.getAsIntegerNumber(VisEntityResume.Fields.experience);
		int currentYear = new CcpTimeDecorator().getYear();
		int yearsOfExperience = experienceStartYear > 70 ? currentYear - experienceStartYear : experienceStartYear;
		CcpJsonRepresentation resume = stored
				.removeFields(VisEntityResume.Fields.hash, VisEntityResume.Fields.insertionDate)
				.put(VisEntityResume.Fields.email, email)
				.put(VisEntityResume.Fields.experience, yearsOfExperience)
				.put(VisEntityResume.Fields.skill, newSkills);
		if(false == write) {
			System.out.println("(simulacao: use --gravar)");
			System.exit(0);
		}
		VisEntityResume.ENTITY.save(resume);
		CcpJsonRepresentation after = VisEntityResume.ENTITY.getOneById(key);
		List<CcpJsonRepresentation> afterSkills = after.getAsJsonList(VisEntityResume.Fields.skill);
		System.out.println("gravado: " + summary(afterSkills) + ", experiencia " + after.getAsIntegerNumber(VisEntityResume.Fields.experience));
		System.exit(0);
	}

	private static String summary(List<CcpJsonRepresentation> skills) {
		List<String> main = new ArrayList<>();
		List<String> parents = new ArrayList<>();
		for (CcpJsonRepresentation skill : skills) {
			String category = skill.getAsString(VisJsonFieldsSkills.category);
			String name = skill.getAsString(VisJsonFieldsSkills.skill);
			if("skillsFromText".equals(category)) main.add(name);
			if("parent".equals(category)) parents.add(name);
		}
		return "principal " + main.size() + ", implicitas " + parents.size() + " " + parents + ", total " + skills.size();
	}
}
