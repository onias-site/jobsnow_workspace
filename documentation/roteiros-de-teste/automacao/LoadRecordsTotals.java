import java.util.List;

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
import com.jn.entities.JnEntityVirtualRecordsTotal;

/**
 * Carga inicial do total de registros (GTE, {@code @CcpEntityGrouperChildTotal}) de entidades que passaram a ser contadas
 * depois de já terem registros (2026-12-15, script 193: {@code vis_job_posting} e {@code vis_job_posting_email_recipient}):
 * para cada entidade, soma ao grupo de {@code jn_virtual_records_total} no {@code jn_grouper} a diferença entre a contagem
 * do índice (passada pelo script, lida logo antes) e o total do grupo, pelo mesmo script atômico do decorator. Rodar de
 * novo com a mesma contagem não muda nada. Sem {@code --gravar}, só mostra as diferenças.
 * <p>
 * Uso: {@code <indice>=<contagem> [<indice>=<contagem> ...] [--gravar]}
 */
public class LoadRecordsTotals {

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
		for (String arg : args) {
			if (false == arg.contains("=")) {
				continue;
			}
			String[] pair = arg.split("=");
			String entityName = pair[0].trim();
			long count = Long.parseLong(pair[1].trim());
			long total = JnEntityVirtualRecordsTotal.getTotal(false, entityName);
			long difference = count - total;
			System.out.println(entityName + ": indice " + count + ", total no jn_grouper " + total + ", diferenca " + difference + (write && difference != 0 ? " | gravada" : ""));
			if (false == write || difference == 0) {
				continue;
			}
			JnEntityVirtualRecordsTotal.addToTheTotal(false, entityName, difference);
			long totalAfter = JnEntityVirtualRecordsTotal.getTotal(false, entityName);
			System.out.println(entityName + ": total agora " + totalAfter);
		}
	}
}
