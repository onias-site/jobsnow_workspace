import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.List;

import com.ccp.dependency.injection.CcpDependencyInjection;
import com.ccp.especifications.db.bulk.CcpBulkItem;
import com.ccp.especifications.db.utils.entity.decorators.interfaces.CcpEntityConfigurator;
import com.ccp.implementations.json.gson.CcpGsonJsonHandler;

/**
 * Grava em jsonl (um registro por linha: index, id e source) as sementes de configuracao dos bots (passos, mensagens de
 * fim, nomes e textos do jn_system_message) do getFirstRecordsToInsert das entidades dadas, com o id que o codigo
 * calcula (2026-12-08, script 178). O script Python do deploy compara cada uma com a producao e grava so o que difere.
 * Uso: {@code <arquivo de saida> <classe da entidade> [<classe da entidade> ...]}
 */
public class DumpBotConfigurationSeeds {

	private static final List<String> CONFIGURATION_INDEXES = List.of("jn_bot_command", "jn_bot_command_step",
			"jn_bot_command_step_end_message", "jn_bot_command_name", "jn_system_message",
			// desde 2026-12-10 (script 185): os templates e os parametros das mensagens instantaneas, como o chamado ao operador
			"jn_instant_messenger_template_message", "jn_instant_messenger_parameters_to_send",
			// desde 2026-12-10 (script 186): o texto de ajuda de cada comando
			"jn_bot_command_explanation");

	public static void main(String[] args) throws Exception {
		CcpDependencyInjection.loadAllDependencies(CcpGsonJsonHandler.INSTANCE,
				com.ccp.implementations.http.apache.mime.CcpApacheMimeHttp.INSTANCE,
				com.ccp.implementations.db.utils.elasticsearch.CcpElasticSearchDbRequest.INSTANCE,
				com.ccp.implementations.db.crud.elasticsearch.CcpElasticSearchCrud.INSTANCE,
				com.ccp.local.testings.implementations.cache.CcpLocalCacheInstances.mock);
		List<String> lines = new ArrayList<>();
		for (int index = 1; index < args.length; index++) {
			Class<?> entityClass = Class.forName(args[index]);
			CcpEntityConfigurator configurator = (CcpEntityConfigurator) entityClass.getField("INSTANCE").get(null);
			for (CcpBulkItem seed : configurator.getFirstRecordsToInsert()) {
				String entityName = seed.entity.getEntityMetaData().entityName;
				boolean configuration = CONFIGURATION_INDEXES.contains(entityName);
				if(false == configuration) {
					continue;
				}
				String text = seed.json.asUgglyJson();
				String line = "{\"index\": \"" + entityName + "\", \"id\": \"" + seed.id + "\", \"source\": " + text + "}";
				lines.add(line);
			}
		}
		Files.write(Path.of(args[0]), lines, StandardCharsets.UTF_8);
		System.out.println("sementes: " + lines.size());
	}
}
