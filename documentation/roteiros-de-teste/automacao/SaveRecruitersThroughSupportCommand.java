import java.nio.file.Files;
import java.nio.file.Path;
import java.util.List;

import com.ccp.constants.CcpOtherConstants;
import com.ccp.decorators.CcpJsonRepresentation;
import com.ccp.dependency.injection.CcpDependencyInjection;
import com.ccp.flow.CcpErrorFlowDisturb;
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
import com.vis.business.bots.recruiter.VisSupportSaveRecruiter;
import com.vis.entities.VisEntityRecruiter;
import com.vis.entities.VisEntityRecruiterUnsubscribed;

/**
 * Executor do script 177 (2026-12-08): aplica o {@code /salvarRh} ({@code /saveRecruiter}) do bot de suporte a cada
 * e-mail de uma lista, rodando o mesmo primeiro passo do comando ({@link VisSupportSaveRecruiter}): normaliza o e-mail,
 * valida e, se ele nao esta em nenhum lado, grava em {@code vis_recruiter} com a origem {@code support} pela entidade, com
 * os decorators. Um recrutador ja ativo ou inativo nao e alterado: o comando so perguntaria ao operador se quer
 * inativar ou reativar ({@code askInactivation}/{@code askReactivation}), e isso fica registrado na saida. Roda contra o
 * Elasticsearch da {@code application_properties} do processo (o .ps1 troca pelo de producao, pelo tunel). Os e-mails
 * nunca sao impressos: cada linha sai pelo numero e pelo dominio.
 * <p>
 * Sem {@code --gravar}, so mostra onde cada e-mail esta. Idempotente.
 * <p>
 * Uso: {@code <arquivo com um e-mail por linha> [--gravar]}
 */
public class SaveRecruitersThroughSupportCommand {

	public static void main(String[] args) throws Exception {
		if(args.length < 1) {
			System.out.println("Uso: <arquivo com um e-mail por linha> [--gravar]");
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
		boolean write = List.of(args).contains("--gravar");
		List<String> lines = Files.readAllLines(Path.of(args[0]));
		List<String> emails = lines.stream().map(String::trim).filter(line -> false == line.isEmpty()).toList();
		int saved = 0, failures = 0;
		for (int index = 0; index < emails.size(); index++) {
			String email = emails.get(index).toLowerCase();
			String label = "#" + (index + 1) + " (" + email.substring(email.indexOf('@') + 1) + ")";
			String before = where(email);
			if(false == write) {
				System.out.println(label + ": " + before);
				continue;
			}
			CcpJsonRepresentation session = CcpOtherConstants.EMPTY_JSON.put(JnJsonCommonsFields.email, email);
			String result;
			try {
				VisSupportSaveRecruiter.INSTANCE.execute(session);
				result = "saved";
			} catch (CcpErrorFlowDisturb flow) {
				result = "status " + flow.status;
			}
			String after = where(email);
			boolean ok = after.startsWith("ativo");
			saved += "saved".equals(result) && ok ? 1 : 0;
			failures += ok ? 0 : 1;
			System.out.println(label + ": antes " + before + " -> " + result + " -> agora " + after + (ok ? "" : " FALHOU"));
		}
		System.out.println(write ? "salvos: " + saved + ", falhas: " + failures : "(simulacao: use --gravar)");
		System.exit(failures == 0 ? 0 : 2);
	}

	private static String where(String email) {
		CcpJsonRepresentation key = CcpOtherConstants.EMPTY_JSON.put(VisEntityRecruiter.Fields.email, email);
		boolean active = VisEntityRecruiter.ENTITY.exists(key);
		boolean inactive = VisEntityRecruiter.ENTITY.getTwinEntity().exists(key);
		CcpJsonRepresentation unsubscribedKey = CcpOtherConstants.EMPTY_JSON.put(VisEntityRecruiterUnsubscribed.Fields.email, email);
		boolean unsubscribed = VisEntityRecruiterUnsubscribed.ENTITY.exists(unsubscribedKey);
		String unsubscription = unsubscribed ? ", descadastrado" : "";
		if(active) {
			return "ativo" + unsubscription;
		}
		if(inactive) {
			return "inativo" + unsubscription;
		}
		return "ausente" + unsubscription;
	}
}
