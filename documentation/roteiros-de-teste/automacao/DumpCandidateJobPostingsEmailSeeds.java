import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.List;

import com.ccp.decorators.CcpJsonRepresentation;
import com.ccp.dependency.injection.CcpDependencyInjection;
import com.ccp.especifications.db.bulk.CcpBulkItem;
import com.ccp.implementations.json.gson.CcpGsonJsonHandler;
import com.vis.entities.VisEntityRecruiterResumes;

/**
 * Grava em jsonl (um registro por linha: index, id e source) as sementes do e-mail mensal das vagas aos candidatos
 * (2026-12-11): os 2 templates de VisNotifyCandidateAboutJobPostingsOfTheWeek e os seus parametros de envio, lidos do
 * getFirstRecordsToInsert de VisEntityRecruiterResumes, com o id que o codigo calcula (script 187).
 * Uso: {@code <arquivo de saida>}
 */
public class DumpCandidateJobPostingsEmailSeeds {

	public static void main(String[] args) throws Exception {
		CcpDependencyInjection.loadAllDependencies(CcpGsonJsonHandler.INSTANCE,
				com.ccp.implementations.http.apache.mime.CcpApacheMimeHttp.INSTANCE,
				com.ccp.implementations.db.utils.elasticsearch.CcpElasticSearchDbRequest.INSTANCE,
				com.ccp.implementations.db.crud.elasticsearch.CcpElasticSearchCrud.INSTANCE,
				com.ccp.local.testings.implementations.cache.CcpLocalCacheInstances.mock);
		List<String> lines = new ArrayList<>();
		for (CcpBulkItem seed : VisEntityRecruiterResumes.INSTANCE.getFirstRecordsToInsert()) {
			String entityName = seed.entity.getEntityMetaData().entityName;
			String text = seed.json.asUgglyJson();
			boolean configuration = List.of("jn_email_template_message", "jn_email_parameters_to_send").contains(entityName);
			if(false == configuration) {
				continue;
			}
			boolean wanted = text.contains("VisNotifyCandidateAboutJobPostingsOfTheWeek");
			if(false == wanted) {
				continue;
			}
			String line = "{\"index\": \"" + entityName + "\", \"id\": \"" + seed.id + "\", \"source\": " + text + "}";
			lines.add(line);
		}
		Files.write(Path.of(args[0]), lines, StandardCharsets.UTF_8);
		System.out.println("sementes: " + lines.size());
	}
}
