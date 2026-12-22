import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.List;

import com.ccp.dependency.injection.CcpDependencyInjection;
import com.ccp.especifications.db.bulk.CcpBulkItem;
import com.ccp.implementations.json.gson.CcpGsonJsonHandler;
import com.vis.entities.VisEntityPositionResumes;
import com.vis.entities.VisEntityRecruiterResumes;
import com.vis.entities.VisEntityResume;

/**
 * Grava em jsonl (um registro por linha: index, id e source) o que o layout de cartoes dos e-mails de curriculos mudou
 * (2026-12-21, script 212): os templates com {resumesTable} ou com o estilo dos cartoes e os textos card* de
 * VisRecruiterResumesTexts, com o id que o codigo calcula. So le o codigo; nao grava em nenhum banco.
 * Uso: {@code <arquivo de saida>}
 */
public class DumpResumeCardSeeds {

	public static void main(String[] args) throws Exception {
		CcpDependencyInjection.loadAllDependencies(CcpGsonJsonHandler.INSTANCE,
				com.ccp.implementations.http.apache.mime.CcpApacheMimeHttp.INSTANCE,
				com.ccp.implementations.db.utils.elasticsearch.CcpElasticSearchDbRequest.INSTANCE,
				com.ccp.implementations.db.crud.elasticsearch.CcpElasticSearchCrud.INSTANCE,
				com.ccp.local.testings.implementations.cache.CcpLocalCacheInstances.mock);
		List<CcpBulkItem> seeds = new ArrayList<>();
		seeds.addAll(VisEntityRecruiterResumes.INSTANCE.getFirstRecordsToInsert());
		seeds.addAll(VisEntityPositionResumes.INSTANCE.getFirstRecordsToInsert());
		seeds.addAll(VisEntityResume.INSTANCE.getFirstRecordsToInsert());
		List<String> lines = new ArrayList<>();
		for (CcpBulkItem seed : seeds) {
			String index = seed.entity.getEntityMetaData().entityName;
			String source = seed.json.asUgglyJson();
			boolean template = "jn_email_template_message".equals(index) && source.contains(".rc td{");
			boolean cardText = "jn_system_message".equals(index) && source.contains("VisRecruiterResumesTexts.card");
			if(template || cardText) {
				lines.add("{\"index\": \"" + index + "\", \"id\": \"" + seed.id + "\", \"source\": " + source + "}");
			}
		}
		Files.write(Path.of(args[0]), lines, StandardCharsets.UTF_8);
		System.out.println("sementes: " + lines.size());
	}
}
