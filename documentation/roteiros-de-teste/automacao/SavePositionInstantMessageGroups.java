import java.util.ArrayList;
import java.util.LinkedHashMap;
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
import com.ccp.json.validations.fields.annotations.type.CcpJsonFieldTypeNumberUnsigned;
import com.ccp.local.testings.implementations.CcpLocalInstances;
import com.ccp.local.testings.implementations.cache.CcpLocalCacheInstances;
import com.vis.entities.VisEntityPositionInstantMessageGroup;
import com.vis.json.fields.validation.VisJsonCommonsFields;
import com.vis.json.transformers.VisSeniorityType;

/**
 * Grava em {@code vis_position_instant_message_group} os grupos de mensagem instantânea das vagas (2026-11-23): cada grupo
 * cobre uma área ({@code resumeType}), então o chat dele entra no registro de toda senioridade ({@code VisSeniorityType}) e
 * de todo ddd aceito pela vaga ({@code VisJsonCommonsFields.ddd}, inclusive o 10, home office) daquela área. Dois grupos da
 * mesma área ficam juntos na lista {@code chatId}. O bot é o padrão da entidade ({@code user}). Desde 2026-12-15 um grupo
 * pode cobrir só algumas senioridades da área ({@code 1:estag+junior=<chatId>}, o grupo de estágio, JR e trainee de T.I):
 * o chat entra só nos registros dessas senioridades. Toda área passada tem os registros de todas as senioridades
 * regravados com os chats passados para cada uma; as áreas não passadas ficam como estão.
 * <p>
 * Grava pelo {@code save} da entidade, sobrescrevendo: rodar de novo com os mesmos grupos não muda nada. Sem
 * {@code --gravar}, só mostra quantos registros cada área teria.
 * <p>
 * Uso: {@code <resumeType>[:<senioridade>+<senioridade>...]=<chatId> [...] [--gravar]}, por exemplo
 * {@code 1=-1001234567890 1:estag+junior=-1009876543210}
 */
public class SavePositionInstantMessageGroups {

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
		VisSeniorityType[] seniorities = VisSeniorityType.values();
		// área -> senioridade -> chats, na ordem dos argumentos
		Map<Integer, Map<String, List<Long>>> chatsByResumeType = new LinkedHashMap<>();
		for (String arg : args) {
			if (false == arg.contains("=")) {
				continue;
			}
			String[] pair = arg.split("=");
			String[] areaAndSeniorities = pair[0].trim().split(":");
			Integer resumeType = Integer.valueOf(areaAndSeniorities[0].trim());
			Long chatId = Long.valueOf(pair[1].trim());
			Map<String, List<Long>> chatsBySeniority = chatsByResumeType.computeIfAbsent(resumeType, key -> new LinkedHashMap<>());
			for (VisSeniorityType seniority : seniorities) {
				chatsBySeniority.putIfAbsent(seniority.name(), new ArrayList<>());
			}
			List<String> senioritiesOfTheChat = new ArrayList<>();
			if (areaAndSeniorities.length > 1) {
				for (String name : areaAndSeniorities[1].split("\\+")) {
					senioritiesOfTheChat.add(VisSeniorityType.valueOf(name.trim()).name());
				}
			}
			if (areaAndSeniorities.length == 1) {
				for (VisSeniorityType seniority : seniorities) {
					senioritiesOfTheChat.add(seniority.name());
				}
			}
			for (String seniority : senioritiesOfTheChat) {
				chatsBySeniority.get(seniority).add(chatId);
			}
		}
		if (chatsByResumeType.isEmpty()) {
			System.out.println("Uso: <resumeType>[:<senioridade>+<senioridade>...]=<chatId> [...] [--gravar]");
			System.exit(1);
		}
		long[] ddds = VisJsonCommonsFields.class.getField(VisJsonCommonsFields.ddd.name()).getAnnotation(CcpJsonFieldTypeNumberUnsigned.class).allowedValues();
		int total = 0;
		for (Map.Entry<Integer, Map<String, List<Long>>> entry : chatsByResumeType.entrySet()) {
			int saved = 0;
			for (Map.Entry<String, List<Long>> chatsOfTheSeniority : entry.getValue().entrySet()) {
				List<Long> chats = chatsOfTheSeniority.getValue();
				// uma senioridade sem chat nenhum na área não teria grupo: a entidade exige ao menos um
				if (chats.isEmpty()) {
					System.out.println("resumeType " + entry.getKey() + ", " + chatsOfTheSeniority.getKey() + ": sem chat, registros deixados como estão");
					continue;
				}
				for (long ddd : ddds) {
					CcpJsonRepresentation group = CcpOtherConstants.EMPTY_JSON
							.put(VisEntityPositionInstantMessageGroup.Fields.seniority, chatsOfTheSeniority.getKey())
							.put(VisEntityPositionInstantMessageGroup.Fields.resumeType, entry.getKey())
							.put(VisEntityPositionInstantMessageGroup.Fields.ddd, ddd)
							.put(VisEntityPositionInstantMessageGroup.Fields.chatId, chats);
					saved++;
					if (false == write) {
						continue;
					}
					VisEntityPositionInstantMessageGroup.ENTITY.save(group);
				}
				System.out.println("resumeType " + entry.getKey() + ", " + chatsOfTheSeniority.getKey() + ": chats " + chats);
			}
			total += saved;
			System.out.println("resumeType " + entry.getKey() + ": " + saved + " registros (senioridades x " + ddds.length + " ddds)" + (write ? " gravados" : " a gravar"));
		}
		System.out.println("total: " + total + (write ? " gravados" : " a gravar (rode com --gravar)"));
	}
}
