import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.List;

import com.ccp.dependency.injection.CcpDependencyInjection;
import com.ccp.especifications.db.bulk.CcpBulkEntityOperationType;
import com.ccp.especifications.db.bulk.CcpBulkItem;
import com.ccp.especifications.db.utils.entity.decorators.enums.CcpEntityDecoratorOperationType;
import com.ccp.implementations.json.gson.CcpGsonJsonHandler;
import com.jn.entities.JnEntityDataExclusionRequestPending;
import com.jn.entities.JnEntityWriteEventSubscribers;
import com.js.business.data.exclusion.JsBusinessDeleteTheDataOfTheEmailFromJs;
import com.vis.business.data.exclusion.VisBusinessDeleteTheDataOfTheEmailFromVis;

/**
 * Grava em jsonl (um registro por linha: index, id, operation e source) as sementes da exclusao de dados (2026-12-14): os 2
 * templates e os parametros de envio de JnNotifyUserAboutDataExclusionToken, lidos do getFirstRecordsToInsert de
 * JnEntityDataExclusionRequestPending, e as assinaturas de js e vis ao delete de jn_data_exclusion_request_pending em
 * jn_write_event_subscribers (as mesmas de JsEntityContactUs e VisEntityRecruiter), com o id que o codigo calcula (script 192).
 * As assinaturas sao scriptedUpdate: o source traz script, params e upsert. As versoes do historico (jn_grouper) ficam de fora.
 * Uso: {@code <arquivo de saida>}
 */
public class DumpDataExclusionSeeds {

	@SuppressWarnings("unchecked")
	public static void main(String[] args) throws Exception {
		CcpDependencyInjection.loadAllDependencies(CcpGsonJsonHandler.INSTANCE,
				com.ccp.implementations.http.apache.mime.CcpApacheMimeHttp.INSTANCE,
				com.ccp.implementations.db.utils.elasticsearch.CcpElasticSearchDbRequest.INSTANCE,
				com.ccp.implementations.db.crud.elasticsearch.CcpElasticSearchCrud.INSTANCE,
				com.ccp.local.testings.implementations.cache.CcpLocalCacheInstances.mock);
		List<CcpBulkItem> seeds = new ArrayList<>(JnEntityDataExclusionRequestPending.INSTANCE.getFirstRecordsToInsert());
		seeds.addAll(JnEntityWriteEventSubscribers.getSeeds(JnEntityDataExclusionRequestPending.ENTITY, CcpEntityDecoratorOperationType.delete, JsBusinessDeleteTheDataOfTheEmailFromJs.class));
		seeds.addAll(JnEntityWriteEventSubscribers.getSeeds(JnEntityDataExclusionRequestPending.ENTITY, CcpEntityDecoratorOperationType.delete, VisBusinessDeleteTheDataOfTheEmailFromVis.class));
		List<String> lines = new ArrayList<>();
		for (CcpBulkItem seed : seeds) {
			String entityName = seed.entity.getEntityMetaData().entityName;
			// the versions of the history of the templates and parameters (jn_grouper) are not taken, as in script 187
			if("jn_grouper".equals(entityName)) {
				continue;
			}
			String text = seed.json.asUgglyJson();
			CcpBulkEntityOperationType operation = seed.operation;
			String line = "{\"index\": \"" + entityName + "\", \"id\": \"" + seed.id + "\", \"operation\": \"" + operation.name() + "\", \"source\": " + text + "}";
			lines.add(line);
		}
		Files.write(Path.of(args[0]), lines, StandardCharsets.UTF_8);
		System.out.println("sementes: " + lines.size());
	}
}
