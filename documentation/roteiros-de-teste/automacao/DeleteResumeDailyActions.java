import java.util.List;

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
import com.vis.entities.VisEntityResumeDailyAction;
import com.vis.json.fields.validation.VisResumeDailyActions;

/**
 * Executor do script 180 (2026-12-08): apaga pela entidade os registros de {@code vis_resume_daily_action} de um
 * curriculo (um por acao do dia: inactivation, reactivation, exclusion, update), devolvendo ao dono as cotas diarias.
 * Sem {@code --gravar} so mostra quais existem. Idempotente.
 * <p>
 * Uso: {@code <email> [--gravar]}
 */
public class DeleteResumeDailyActions {

	public static void main(String[] args) {
		if(args.length < 1) {
			System.out.println("Uso: <email> [--gravar]");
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
		boolean write = List.of(args).contains("--gravar");
		int failures = 0;
		for (VisResumeDailyActions action : VisResumeDailyActions.values()) {
			CcpJsonRepresentation key = VisEntityResumeDailyAction.getKey(email, action);
			boolean before = VisEntityResumeDailyAction.ENTITY.exists(key);
			if(false == write || false == before) {
				System.out.println(action + ": " + (before ? "existe" : "nao existe"));
				continue;
			}
			VisEntityResumeDailyAction.ENTITY.delete(key);
			boolean after = VisEntityResumeDailyAction.ENTITY.exists(key);
			failures += after ? 1 : 0;
			System.out.println(action + ": existia -> " + (after ? "AINDA EXISTE" : "apagado"));
		}
		System.out.println(write ? "falhas: " + failures : "(simulacao: use --gravar)");
		System.exit(failures == 0 ? 0 : 2);
	}
}
