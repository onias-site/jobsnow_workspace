import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;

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
import com.jn.json.fields.validation.JnJsonCommonsFields;
import com.jn.utils.JnGroupers;
import com.vis.business.job.posting.VisBusinessJobPostingsOfTheDdd;
import com.vis.entities.VisEntityJobPosting;
import com.vis.entities.VisEntityVirtualJobPostingDddHour;
import com.vis.json.transformers.VisJobPostingDddHourCombinations;
import com.vis.json.transformers.VisJobPostingWhatsAppTextChildField;

/**
 * Executor do script 199 (2026-12-17): poe no grupo do ddd 10 as vagas home office ja gravadas, com o mesmo filho que o
 * save da entidade grava (o texto com cabecalho e rodape, o timestamp e o id), no grupo da hora em que cada uma foi salva.
 * O campo ddd do registro ja foi posto pelo 199-vagas-home-office.py: a vaga nunca e regravada pela entidade, que
 * refaria a busca de curriculos e os e-mails. Idempotente: a vaga que ja esta no grupo da sua hora e pulada.
 * Entrada: jsonl com os registros (o _source com o campo id). Sem --gravar so mostra o plano.
 * Uso: java @target/create-entities-args.txt LoadHomeOfficeJobPostings.java (arquivo.jsonl) [--gravar]
 */
public class LoadHomeOfficeJobPostings {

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
		String parentName = VisEntityVirtualJobPostingDddHour.ENTITY.getEntityMetaData().entityName;
		String childName = VisEntityJobPosting.ENTITY.getEntityMetaData().entityName;
		int loaded = 0, alreadyThere = 0, differentIds = 0;

		for (String line : Files.readAllLines(Path.of(args[0]), StandardCharsets.UTF_8)) {
			if(line.isBlank()) {
				continue;
			}
			CcpJsonRepresentation jobPosting = new CcpJsonRepresentation(line);
			String id = jobPosting.getAsString(JnJsonCommonsFields.id);
			// o id do filho e o que o delete da entidade procura: tem de ser o calculado pelo codigo
			if(false == id.equals(VisEntityJobPosting.ENTITY.calculateId(jobPosting))) {
				differentIds++;
				System.out.println("ID DIFERENTE " + id);
				continue;
			}
			Long timestamp = jobPosting.getAsLongNumber(JnJsonCommonsFields.timestamp);
			String child = VisJobPostingWhatsAppTextChildField.INSTANCE.apply(jobPosting)
					.put(JnJsonCommonsFields.timestamp, timestamp)
					.put(JnJsonCommonsFields.id, id)
					.asUgglyJson();
			for (CcpJsonRepresentation parentJson : VisJobPostingDddHourCombinations.INSTANCE.apply(jobPosting)) {
				String parentId = VisEntityVirtualJobPostingDddHour.ENTITY.calculateId(parentJson);
				List<String> children = new ArrayList<>(JnGroupers.getChildren(false, parentName, childName, parentId));
				boolean inTheGroup = children.stream().anyMatch(text -> text.contains("\"id\":\"" + id + "\""));
				if(inTheGroup) {
					alreadyThere++;
					continue;
				}
				if(write) {
					JnGroupers.addChild(JnGroupers.getGrouper(false), parentName, childName, child, Map.of(parentId, parentJson));
				}
				loaded++;
			}
		}
		System.out.println((write ? "carregadas " : "a carregar ") + loaded + ", ja no grupo " + alreadyThere + ", ids diferentes " + differentIds);
		CcpJsonRepresentation homeOffice = CcpOtherConstants.EMPTY_JSON.put(VisBusinessJobPostingsOfTheDdd.Fields.ddd, 10);
		CcpJsonRepresentation list = VisBusinessJobPostingsOfTheDdd.INSTANCE.execute(homeOffice);
		System.out.println("vagas do ddd 10 nas ultimas 24 horas: " + list.getAsIntegerNumber(VisBusinessJobPostingsOfTheDdd.ResponseFields.total));
		System.exit(differentIds == 0 ? 0 : 1);
	}
}
