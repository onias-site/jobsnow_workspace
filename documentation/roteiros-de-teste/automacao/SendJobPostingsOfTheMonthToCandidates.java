import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.StandardOpenOption;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;

import com.ccp.constants.CcpOtherConstants;
import com.ccp.decorators.CcpEmailDecorator;
import com.ccp.decorators.CcpFieldName;
import com.ccp.decorators.CcpJsonRepresentation;
import com.ccp.decorators.CcpStringDecorator;
import com.ccp.decorators.CcpTextDecorator;
import com.ccp.decorators.CcpTimeDecorator;
import com.ccp.dependency.injection.CcpDependencyInjection;
import com.ccp.especifications.db.bulk.CcpBulkItem;
import com.ccp.especifications.db.query.CcpQueryOptions;
import com.ccp.especifications.db.utils.entity.CcpEntity;
import com.ccp.hash.CcpHashAlgorithm;
import com.ccp.implementations.db.bulk.elasticsearch.CcpElasticSerchDbBulk;
import com.ccp.implementations.db.crud.elasticsearch.CcpElasticSearchCrud;
import com.ccp.implementations.db.query.elasticsearch.CcpElasticSearchQueryExecutor;
import com.ccp.implementations.db.utils.elasticsearch.CcpElasticSearchDbRequest;
import com.ccp.implementations.email.sendgrid.CcpSendGridEmailProvider;
import com.ccp.implementations.http.apache.mime.CcpApacheMimeHttp;
import com.ccp.implementations.json.gson.CcpGsonJsonHandler;
import com.ccp.implementations.password.mindrot.CcpMindrotPasswordHandler;
import com.ccp.local.testings.implementations.CcpLocalInstances;
import com.ccp.local.testings.implementations.cache.CcpLocalCacheInstances;
import com.jn.business.messages.JnMessageSenderExceptionHandler;
import com.jn.business.messages.JnMessageType;
import com.jn.entities.JnEntityEmailParametersToSend;
import com.jn.entities.JnEntityEmailSuppressed;
import com.jn.entities.JnEntityEmailTemplateMessage;
import com.jn.json.fields.validation.JnJsonCommonsFields;
import com.jn.messages.JnSendMessageToUser;
import com.jn.utils.JnLanguage;
import com.vis.business.job.posting.VisBusinessBuildTheCandidateJobPostingsEmail;
import com.vis.business.job.posting.VisBusinessJobPostingsOfTheLastDays;
import com.vis.business.recruiter.resumes.VisBusinessBuildLegacyCandidateTable;
import com.vis.business.recruiter.resumes.VisRecruiterResumesFields;
import com.vis.entities.VisEntityRecruiterResumes;
import com.vis.entities.VisEntityResume;
import com.vis.messages.VisMessages;

/**
 * E-mail mensal das vagas aos candidatos (pedido de 2026-12-11; tarefa do Windows "JobsNow - vagas do mes aos
 * candidatos", dia 1 de cada mes as 00:00): as vagas do /salvarVaga dos ultimos 7 dias que a aba {@code posts} de
 * "Meus dados → Minhas vagas" mostra ao candidato ({@code VisBusinessJobPostingsOfTheLastDays}), as 10 primeiras e o
 * botao "ver todas" quando ha mais, a quem tem pelo menos 2.
 *
 * <p>Destinatarios, so de producao (pela {@code application_properties} que o .ps1 aponta para o tunel):
 * <ul>
 * <li>todo dono de curriculo ativo de {@code vis_resume} cujo e-mail legivel se conhece: a producao guarda so o SHA-1, e o
 * endereco vem do arquivo acumulado de {@code coletar-emails-legiveis.py} (SendGrid e logs do Cloud Run) ou do proprio
 * legado, casado pelo hash. Curriculo com LinkedIn invalido ou com restricao tambem recebe (pedido do usuario);</li>
 * <li>todo candidato do legado {@code profissionais2} sem curriculo em producao (nem ativo, nem inativo): as vagas que o
 * cadastro antigo acharia, pelas habilidades do texto do curriculo antigo e a regra das habilidades exigidas.</li>
 * </ul>
 * Ficam de fora: endereco invalido, suprimido em {@code jn_email_suppressed}, quem tem menos de 2 vagas e quem ja recebeu no
 * mes (o arquivo de controle: rodar de novo continua de onde parou; uma falha do provedor para tudo).
 *
 * <p>Uso: {@code <candidatos do legado> <e-mails conhecidos> <endereco https do front> <arquivo de controle> <modo> [quantidade] [pasta da previa]}.
 * Modos: {@code contar} (nada e enviado), {@code previa} (grava o HTML dos primeiros na pasta, com o template das sementes,
 * sem gravar nada no Elasticsearch) e {@code enviar}.
 */
public class SendJobPostingsOfTheMonthToCandidates {

	private static final CcpFieldName CANDIDATES = new CcpFieldName("candidates");

	public static void main(String[] args) throws Exception {
		if(args.length < 5 || false == args[2].startsWith("https://")) {
			System.out.println("Uso: <candidatos do legado> <e-mails conhecidos> <endereco https do front> <arquivo de controle> <contar|previa|enviar> [quantidade] [pasta da previa]");
			System.exit(1);
		}
		String candidatesText = Files.readString(Path.of(args[0]), StandardCharsets.UTF_8);
		List<String> knownEmails = Files.readAllLines(Path.of(args[1]), StandardCharsets.UTF_8);
		String frontendUrl = args[2];
		Path controlFile = Path.of(args[3]);
		String mode = args[4];
		int limit = args.length > 5 ? Integer.parseInt(args[5]) : Integer.MAX_VALUE;
		Path previewFolder = args.length > 6 ? Path.of(args[6]) : Path.of("c:/logs/vagas-do-mes/previa");
		boolean send = "enviar".equals(mode);
		boolean preview = "previa".equals(mode);

		CcpDependencyInjection.loadAllDependencies(
				CcpGsonJsonHandler.INSTANCE,
				CcpSendGridEmailProvider.INSTANCE,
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

		Files.createDirectories(controlFile.getParent());
		Set<String> alreadySent = new HashSet<>();
		if(Files.exists(controlFile)) {
			alreadySent.addAll(Files.readAllLines(controlFile, StandardCharsets.UTF_8));
		}

		Map<String, CcpJsonRepresentation> activeResumes = getActiveResumes();
		Set<String> inactiveResumes = getInactiveResumes();

		// destinatario por hash: e-mail legivel, curriculo e origem
		Map<String, String[]> recipients = new LinkedHashMap<>();
		Map<String, CcpJsonRepresentation> resumeOfTheRecipient = new HashMap<>();
		List<CcpJsonRepresentation> candidates = new CcpJsonRepresentation(candidatesText).getAsJsonList(CANDIDATES);
		List<String> readableEmails = new ArrayList<>(knownEmails);
		for (CcpJsonRepresentation candidate : candidates) {
			readableEmails.add(candidate.getAsString(VisBusinessBuildLegacyCandidateTable.Legacy.id));
		}
		int invalid = 0;
		for (String readable : readableEmails) {
			String email = readable.trim().toLowerCase();
			CcpEmailDecorator emailDecorator = new CcpStringDecorator(email).email();
			if(false == emailDecorator.isValid()) {
				invalid++;
				continue;
			}
			String hash = emailDecorator.hash().asString(CcpHashAlgorithm.SHA1);
			if(false == activeResumes.containsKey(hash) || recipients.containsKey(hash)) {
				continue;
			}
			recipients.put(hash, new String[] {email, "curriculo"});
			resumeOfTheRecipient.put(hash, activeResumes.get(hash));
		}
		int platformRecipients = recipients.size();
		for (CcpJsonRepresentation candidate : candidates) {
			String email = candidate.getAsString(VisBusinessBuildLegacyCandidateTable.Legacy.id).trim().toLowerCase();
			CcpEmailDecorator emailDecorator = new CcpStringDecorator(email).email();
			if(false == emailDecorator.isValid()) {
				continue;
			}
			String hash = emailDecorator.hash().asString(CcpHashAlgorithm.SHA1);
			if(activeResumes.containsKey(hash) || inactiveResumes.contains(hash) || recipients.containsKey(hash)) {
				continue;
			}
			CcpJsonRepresentation legacyWithTheEmail = candidate.put(VisBusinessBuildLegacyCandidateTable.Legacy.id, email);
			CcpJsonRepresentation resume = VisBusinessBuildLegacyCandidateTable.toResume(legacyWithTheEmail);
			recipients.put(hash, new String[] {email, "legado"});
			resumeOfTheRecipient.put(hash, resume);
		}
		System.out.println("curriculos ativos em producao: " + activeResumes.size() + " | com e-mail legivel conhecido: " + platformRecipients
				+ " | candidatos do legado sem curriculo: " + (recipients.size() - platformRecipients));

		CcpJsonRepresentation template = preview ? getSeed(JnEntityEmailTemplateMessage.ENTITY) : CcpOtherConstants.EMPTY_JSON;
		CcpJsonRepresentation parameters = preview ? getSeed(JnEntityEmailParametersToSend.ENTITY) : CcpOtherConstants.EMPTY_JSON;
		if(preview) {
			Files.createDirectories(previewFolder);
		}

		long now = new CcpTimeDecorator().getContent();
		String language = JnLanguage.portuguese.name();
		Map<String, Integer> byOrigin = new HashMap<>();
		Map<String, CcpJsonRepresentation> jobPostingsBySkills = new HashMap<>();
		int suppressed = 0, sentBefore = 0, fewJobPostings = 0, sent = 0, pending = 0;
		for (Map.Entry<String, String[]> recipient : recipients.entrySet()) {
			String hash = recipient.getKey();
			String email = recipient.getValue()[0];
			String origin = recipient.getValue()[1];
			// a previa para nos primeiros: nao precisa calcular as vagas dos demais
			if(preview && sent >= limit) {
				break;
			}
			if(alreadySent.contains(hash)) {
				sentBefore++;
				continue;
			}
			CcpJsonRepresentation suppressionKey = CcpOtherConstants.EMPTY_JSON.put(JnJsonCommonsFields.email, email);
			if(JnEntityEmailSuppressed.ENTITY.exists(suppressionKey)) {
				suppressed++;
				continue;
			}
			CcpJsonRepresentation resume = resumeOfTheRecipient.get(hash);
			// o legado nao tem grupo da semana: candidatos com as mesmas habilidades acham as mesmas vagas
			String cacheKey = "legado".equals(origin) ? "" + resume.getOrDefault(VisEntityResume.Fields.skill, () -> List.of()) : hash;
			CcpJsonRepresentation found = jobPostingsBySkills.get(cacheKey);
			if(found == null) {
				CcpJsonRepresentation input = CcpOtherConstants.EMPTY_JSON
						.put(VisBusinessJobPostingsOfTheLastDays.Fields.resumeId, hash)
						.put(VisBusinessJobPostingsOfTheLastDays.Fields.resume, resume)
						.put(VisBusinessJobPostingsOfTheLastDays.Fields.timestamp, now);
				found = VisBusinessJobPostingsOfTheLastDays.INSTANCE.execute(input);
				jobPostingsBySkills.put(cacheKey, found);
			}
			List<CcpJsonRepresentation> jobPostings = found.getAsJsonList(VisBusinessJobPostingsOfTheLastDays.Fields.jobPostings);
			if(jobPostings.size() < 2) {
				fewJobPostings++;
				continue;
			}
			if(sent >= limit || "contar".equals(mode)) {
				pending++;
				byOrigin.merge(origin, 1, Integer::sum);
				continue;
			}
			CcpJsonRepresentation buildInput = CcpOtherConstants.EMPTY_JSON
					.put(VisBusinessJobPostingsOfTheLastDays.Fields.jobPostings, jobPostings)
					.put(JnJsonCommonsFields.language, language)
					.put(VisRecruiterResumesFields.frontendUrl, frontendUrl);
			CcpJsonRepresentation values = VisBusinessBuildTheCandidateJobPostingsEmail.INSTANCE.execute(buildInput)
					.put(JnJsonCommonsFields.email, email);
			if(preview) {
				writePreview(previewFolder, sent + 1, origin, template, parameters, values);
			}
			if(send) {
				String topic = VisMessages.VisNotifyCandidateAboutJobPostingsOfTheWeek.class.getName();
				JnMessageType[] messageTypes = {JnMessageType.email};
				new JnSendMessageToUser().sendAllMessages(values, topic, messageTypes, JnMessageSenderExceptionHandler.THROWS);
				Files.writeString(controlFile, hash + System.lineSeparator(), StandardCharsets.UTF_8, StandardOpenOption.CREATE, StandardOpenOption.APPEND);
			}
			sent++;
			byOrigin.merge(origin, 1, Integer::sum);
			if(sent % 250 == 0) {
				System.out.println("processados ate agora: " + sent);
			}
		}
		String verb = send ? "enviados" : preview ? "previas" : "aEnviar";
		System.out.println("OK modo=" + mode + " destinatarios=" + recipients.size() + " invalidos=" + invalid + " suprimidos=" + suppressed
				+ " jaReceberamNoMes=" + sentBefore + " menosDe2Vagas=" + fewJobPostings + " " + verb + "=" + sent + " pendentes=" + pending
				+ " porOrigem=" + byOrigin);
		System.exit(0);
	}

	/** O registro semeado da entidade, em portugues quando ha idioma: a previa nao depende do template ja estar em producao. */
	private static CcpJsonRepresentation getSeed(CcpEntity entity) {
		List<CcpBulkItem> seeds = VisEntityRecruiterResumes.INSTANCE.getCandidateJobPostingsSeeds();
		for (CcpBulkItem seed : seeds) {
			boolean otherEntity = false == seed.entity.getEntityMetaData().entityName.equals(entity.getEntityMetaData().entityName);
			if(otherEntity) {
				continue;
			}
			// a semente guarda o idioma como o enum JnLanguage
			String seedLanguage = seed.json.containsAllFields(JnJsonCommonsFields.language) ? seed.json.getAsString(JnJsonCommonsFields.language) : JnLanguage.portuguese.name();
			if(JnLanguage.portuguese.name().equals(seedLanguage)) {
				return seed.json;
			}
		}
		throw new IllegalStateException("semente nao encontrada: " + entity);
	}

	/** O e-mail resolvido como o envio resolveria (parametros, depois os valores), gravado num arquivo HTML. */
	private static void writePreview(Path folder, int index, String origin, CcpJsonRepresentation template,
			CcpJsonRepresentation parameters, CcpJsonRepresentation values) throws Exception {
		CcpJsonRepresentation moreParameters = parameters.getInnerJson(JnJsonCommonsFields.moreParameters);
		CcpJsonRepresentation allValues = moreParameters.mergeWithAnotherJson(values);
		CcpTextDecorator subject = template.getAsTextDecorator(JnJsonCommonsFields.subject).resolveTemplate(allValues);
		CcpTextDecorator message = template.getAsTextDecorator(JnJsonCommonsFields.message).resolveTemplate(allValues);
		String html = message.content.replace("<body ", "<!-- Assunto: " + subject.content + " --><body ");
		Path file = folder.resolve(String.format("%03d-%s.html", index, origin));
		Files.writeString(file, html, StandardCharsets.UTF_8);
	}

	/** Os curriculos ativos de producao, por hash do e-mail, so com o que a lista de vagas usa. */
	private static Map<String, CcpJsonRepresentation> getActiveResumes() {
		Map<String, CcpJsonRepresentation> resumes = new HashMap<>();
		String emailField = VisEntityResume.Fields.email.getValue();
		String skillField = VisEntityResume.Fields.skill.getValue();
		CcpQueryOptions.INSTANCE.matchAll().selectFrom(VisEntityResume.ENTITY)
			.consumeQueryResult("5m", 200, resume -> resumes.put(resume.getAsString(VisEntityResume.Fields.email), resume), emailField, skillField);
		return resumes;
	}

	/** Os hashes dos e-mails dos curriculos inativos de producao: o dono cadastrou curriculo, nao e candidato do legado. */
	private static Set<String> getInactiveResumes() {
		CcpEntity inactiveResume = VisEntityResume.ENTITY.getTwinEntity();
		Set<String> emails = new HashSet<>();
		String emailField = VisEntityResume.Fields.email.getValue();
		CcpQueryOptions.INSTANCE.matchAll().selectFrom(inactiveResume)
			.consumeQueryResult("5m", 200, resume -> emails.add(resume.getAsString(VisEntityResume.Fields.email)), emailField);
		return emails;
	}
}
