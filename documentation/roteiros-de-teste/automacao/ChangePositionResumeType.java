import java.util.Arrays;
import java.util.List;

import com.ccp.decorators.CcpJsonRepresentation;
import com.ccp.dependency.injection.CcpDependencyInjection;
import com.ccp.especifications.db.crud.CcpCrud;
import com.ccp.implementations.db.bulk.elasticsearch.CcpElasticSerchDbBulk;
import com.ccp.implementations.db.crud.elasticsearch.CcpElasticSearchCrud;
import com.ccp.implementations.db.query.elasticsearch.CcpElasticSearchQueryExecutor;
import com.ccp.implementations.db.utils.elasticsearch.CcpElasticSearchDbRequest;
import com.ccp.implementations.http.apache.mime.CcpApacheMimeHttp;
import com.ccp.implementations.json.gson.CcpGsonJsonHandler;
import com.ccp.implementations.password.mindrot.CcpMindrotPasswordHandler;
import com.ccp.local.testings.implementations.CcpLocalInstances;
import com.ccp.local.testings.implementations.cache.CcpLocalCacheInstances;
import com.vis.business.job.posting.VisBusinessClassifyTheAreaOfTheJobPosting;
import com.vis.entities.VisEntityPosition;

/**
 * Executor do script 202 (2026-12-17): troca a area (resumeType) de vagas ativas de um recrutador, lidas pelo id em
 * vis_position, e grava cada uma pela entidade, com os decorators (grupos e contadores do jn_grouper, dia de publicacao).
 * Confere que o hash do e-mail e o recrutador da vaga e que a chave recalculada da o mesmo id (a vaga nao muda de id).
 * Mostra quantas habilidades o skills/fromText acha na descricao. Sem --gravar so mostra o que mudaria.
 * <p>
 * Uso: {@code <email do recrutador> <resumeType novo> <id,id,...> [--gravar]}
 */
public class ChangePositionResumeType {

	public static void main(String[] args) {
		if(args.length < 3) {
			System.out.println("Uso: <email> <resumeType> <id,id,...> [--gravar]");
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
		int resumeType = Integer.parseInt(args[1].trim());
		List<String> ids = Arrays.stream(args[2].split(",")).map(String::trim).filter(id -> false == id.isEmpty()).toList();
		boolean write = List.of(args).contains("--gravar");
		CcpCrud crud = CcpDependencyInjection.getDependency(CcpCrud.class);
		int failures = 0;
		for (String id : ids) {
			CcpJsonRepresentation stored = crud.getOneById("vis_position", id);
			if(stored.isEmpty()) {
				System.out.println(id + ": FALHA, nao esta em vis_position");
				failures++;
				continue;
			}
			VisEntityPosition.Fields[] fields = VisEntityPosition.Fields.values();
			CcpJsonRepresentation position = stored.getJsonPiece(fields)
					.put(VisEntityPosition.Fields.recruiter, email)
					.put(VisEntityPosition.Fields.resumeType, resumeType);
			String recalculatedId = VisEntityPosition.ENTITY.calculateId(position);
			if(false == id.equals(recalculatedId)) {
				System.out.println(id + ": FALHA, a chave com " + email + " da o id " + recalculatedId + " (outro recrutador?)");
				failures++;
				continue;
			}
			String title = stored.getAsString(VisEntityPosition.Fields.title);
			String description = stored.getAsString(VisEntityPosition.Fields.description);
			int skills = VisBusinessClassifyTheAreaOfTheJobPosting.countSkills(description);
			String before = stored.getAsString(VisEntityPosition.Fields.resumeType);
			System.out.println(id + " | " + title + " | habilidades na descricao: " + skills + " | resumeType " + before + " -> " + resumeType);
			if(false == write) {
				continue;
			}
			VisEntityPosition.ENTITY.save(position);
			CcpJsonRepresentation written = crud.getOneById("vis_position", id);
			Integer writtenResumeType = written.getAsIntegerNumber(VisEntityPosition.Fields.resumeType);
			boolean ok = writtenResumeType == resumeType;
			System.out.println("  " + (ok ? "gravado e conferido" : "FALHA: resumeType gravado " + writtenResumeType));
			failures += ok ? 0 : 1;
		}
		if(false == write) {
			System.out.println("simulacao: nada gravado (passe --gravar)");
		}
		System.out.println("falhas: " + failures);
		System.exit(failures == 0 ? 0 : 1);
	}
}
