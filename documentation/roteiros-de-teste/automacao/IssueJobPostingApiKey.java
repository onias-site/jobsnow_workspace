import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.security.SecureRandom;
import java.util.Base64;
import java.util.List;

import com.ccp.constants.CcpOtherConstants;
import com.ccp.decorators.CcpJsonRepresentation;
import com.ccp.dependency.injection.CcpDependencyInjection;
import com.ccp.implementations.json.gson.CcpGsonJsonHandler;
import com.vis.business.job.posting.VisBusinessValidateTheJobPostingApiKey;
import com.vis.business.job.posting.VisJobPostingLocks;
import com.vis.entities.VisEntityJobPostingApiKey;

/**
 * Emite uma chave de API do endpoint POST /resume/{email}/job-postings (2026-12-16, script 198): 32 bytes aleatorios em
 * base64url, valida por 1 ano, so para o e-mail dado. Grava a chave (texto puro) no arquivo de segredo dado, fora do
 * repositorio, e em jsonl o registro de vis_job_posting_api_key (index, id e source, com o id que o codigo calcula), que
 * guarda so o SHA-256 da chave; o script Python grava o registro no destino.
 * Uso: {@code <arquivo jsonl de saida> <arquivo da chave> <e-mail>}
 */
public class IssueJobPostingApiKey {

	private static final long ONE_YEAR = 365L * 24 * 60 * 60 * 1000;

	public static void main(String[] args) throws Exception {
		CcpDependencyInjection.loadAllDependencies(CcpGsonJsonHandler.INSTANCE);
		String email = args[2].trim().toLowerCase();
		byte[] randomBytes = new byte[32];
		new SecureRandom().nextBytes(randomBytes);
		String apiKey = Base64.getUrlEncoder().withoutPadding().encodeToString(randomBytes);
		long expiresAt = System.currentTimeMillis() + ONE_YEAR;
		CcpJsonRepresentation record = CcpOtherConstants.EMPTY_JSON
				.put(VisEntityJobPostingApiKey.Fields.apiKeyHash, VisBusinessValidateTheJobPostingApiKey.hashOf(apiKey))
				.put(VisEntityJobPostingApiKey.Fields.posterEmail, VisJobPostingLocks.hashOf(email))
				.put(VisEntityJobPostingApiKey.Fields.expiresAt, expiresAt);
		String id = VisEntityJobPostingApiKey.ENTITY.calculateId(record);
		String line = "{\"index\": \"vis_job_posting_api_key\", \"id\": \"" + id + "\", \"source\": " + record.asUgglyJson() + "}";
		Files.write(Path.of(args[0]), List.of(line), StandardCharsets.UTF_8);
		Files.writeString(Path.of(args[1]), apiKey, StandardCharsets.UTF_8);
		System.out.println("chave emitida para " + email + ", valida ate " + new java.util.Date(expiresAt) + "; gravada em " + args[1]);
	}
}
