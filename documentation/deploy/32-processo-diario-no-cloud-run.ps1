# Processos agendados do cron.jar no Cloud Run, fora da VM (nao disputam a memoria da VM com o Elasticsearch e os
# consumidores). Desde 2026-11-17 a mesma imagem (processo-diario.Dockerfile) serve a dois Cloud Run Jobs, cada um com o
# seu agendamento no Cloud Scheduler (4 jobs desde 2026-11-24, 6 desde 2026-12-02, 7 desde 2026-12-03) e o processo (a classe) e a entrada JSON nos args do job:
#   jobsnow-backup-diario                todo dia as 00:10  JnBusinessBackupTheDatabase (backup por snapshot)
#   (desde 2026-11-24 o backup e seguido, no mesmo job, do e-mail diario dos curriculos das vagas de frequencia daily;
#   o processo aceita varios topicos separados por virgula, cada um roda mesmo que o anterior falhe; desde 2026-11-27,
#   entre os dois, JnBusinessKeepOnlyTheLatestBackup apaga do bucket jobsnow-backup todo snapshot menos o mais recente
#   que deu certo: se o backup do dia falhar, fica o ultimo bom, e sem nenhum bom nada e apagado)
#   jobsnow-curriculos-aos-recrutadores  de hora em hora, das 04:00 as 23:00, de segunda a sexta (desde 2026-11-27; antes todo
#                                        dia as 10:00)  VisBusinessSendResumesToRecruiters: cada execucao envia a 20a parte
#                                        de recruitersPerDay (100 de 2000) e pula quem ja recebeu no dia (e ainda pula sabado e domingo sozinho)
#   jobsnow-publicacao-das-vagas         toda hora cheia (desde 2026-12-02; antes todo dia as 10:00)  VisBusinessPublishPositionsInTheGroups:
#                                        as vagas do dia cuja publishingHour e a hora da execucao (10 por padrao) nos grupos do bot user
#   jobsnow-curriculos-semanais-das-vagas segunda as 09:30  VisBusinessSendWeeklyResumesOfThePositions (vagas de frequencia weekly)
#   jobsnow-vagas-do-bot-por-hora        toda hora cheia, 00:00 as 23:00 (desde 2026-11-27)  VisBusinessPublishJobPostingsOfTheHour:
#                                        as vagas do /salvarVaga do grupo da hora (vis_virtual_job_posting_hour) nos grupos de
#                                        tecnologia do bot user; sem nova tentativa (repetiria as mensagens nos grupos); a hora 0
#                                        tem as vagas gravadas as 23h do dia anterior (o job das 23:00 ja rodou)
#   jobsnow-reativacao-dos-recrutadores  dias 9 e 24 de cada mes as 03:00 (desde 2026-12-02)
#                                        VisBusinessReactivateRecruitersNotUnsubscribedNorSuppressed: volta a vis_recruiter
#                                        todo recrutador de vis_inactive_recruiter que nao esta em vis_recruiter_unsubscribed
#                                        nem em jn_email_suppressed, refazendo os seus grupos no jn_grouper; um a um, como a
#                                        visualizacao de curriculo, por isso com 4 h de limite (Timeout)
#   jobsnow-relatorio-das-vagas          todo dia as 20:00 (desde 2026-12-03)  VisBusinessReportTheJobPostingTotals: e-mail a
#                                        cada linha do parametro VisJobPostingReportSystemParameters.recipients com os
#                                        totais do dia e do mes das vagas do /salvarVaga (vagas, rh adicionados, e-mails)
#                                        lidos dos contadores do jn_grouper; templates pelo script 150
# Antes de 2026-11-17 havia um job so, jobsnow-processo-diario, com VisBusinessDailyScheduledProcess (o e-mail e depois o
# backup) as 00:10; o backup virou jobsnow-backup-diario (Cloud Run nao renomeia: o script cria o novo e apaga o antigo
# e o seu agendamento, com o historico de execucoes). O expurgo dos disposable e as supressoes do SendGrid rodam de hora em hora no jobsnow-reenvio-token-login (54).
# Um agendamento que ja existe mantem a pausa (ou a retomada); um novo nasce ligado.
# Rodar uma vez:  gcloud run jobs execute <job> --region=southamerica-east1 --project=jobsnow-prd
# O crontab da VM nunca foi instalado; com os jobs, ele nao deve ser instalado.
# Concessoes de IAM: a conta jobsnow-vm@ dispara cada job (roles/run.invoker no proprio job) e quem roda este script
# precisa de iam.serviceAccounts.actAs sobre ela; como as demais concessoes, roda como administrador.
# Uso: .\32-processo-diario-no-cloud-run.ps1 [-JarDoProcesso <cron.jar>] [-SemImagem]
#   -JarDoProcesso: outro jar (um montado so com o codigo ja comitado, quando ha trabalho em andamento no workspace).
#   -SemImagem: mantem a imagem atual e so refaz configuracao, permissao e agendamento.
param(
	[string]$Project = 'jobsnow-prd',
	[string]$Region = 'southamerica-east1',
	[string]$Repository = 'jobsnow',
	[string]$Network = 'jobsnow-vpc',
	[string]$Subnet = 'jobsnow-subnet',
	[string]$PropertiesSecret = 'jobsnow-application-properties',
	[string]$TimeZone = 'America/Sao_Paulo',
	[string]$JarDoProcesso = '',
	[switch]$SemImagem
)

$gcloud = Join-Path $env:LOCALAPPDATA 'Google\Cloud SDK\google-cloud-sdk\bin\gcloud.cmd'
$workspace = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
$registry = "$Region-docker.pkg.dev/$Project/$Repository"
$runtimeAccount = "jobsnow-vm@$Project.iam.gserviceaccount.com"
$tag = Get-Date -Format 'yyyyMMdd-HHmmss'
$receiver = '{"mensageriaReceiver":"com.jn.mensageria.JnMensageriaReceiver","operation":""}'

# cada job: nome, agendamento e processo (a classe executada pelo cron.jar)
$jobs = @(
	@{ Name = 'jobsnow-backup-diario'; Schedule = '10 0 * * *'; Process = 'com.jn.business.database.JnBusinessBackupTheDatabase,com.jn.business.database.JnBusinessKeepOnlyTheLatestBackup,com.vis.business.recruiter.resumes.VisBusinessSendDailyResumesOfThePositions' },
	@{ Name = 'jobsnow-curriculos-aos-recrutadores'; Schedule = '0 4-23 * * 1-5'; Process = 'com.vis.business.recruiter.resumes.VisBusinessSendResumesToRecruiters' },
	@{ Name = 'jobsnow-publicacao-das-vagas'; Schedule = '0 * * * *'; Process = 'com.vis.business.position.VisBusinessPublishPositionsInTheGroups' },
	@{ Name = 'jobsnow-curriculos-semanais-das-vagas'; Schedule = '30 9 * * 1'; Process = 'com.vis.business.recruiter.resumes.VisBusinessSendWeeklyResumesOfThePositions' },
	@{ Name = 'jobsnow-vagas-do-bot-por-hora'; Schedule = '0 * * * *'; Process = 'com.vis.business.job.posting.VisBusinessPublishJobPostingsOfTheHour'; Retries = 0 },
	@{ Name = 'jobsnow-reativacao-dos-recrutadores'; Schedule = '0 3 9,24 * *'; Process = 'com.vis.business.recruiter.VisBusinessReactivateRecruitersNotUnsubscribedNorSuppressed'; Timeout = '14400s' },
	@{ Name = 'jobsnow-relatorio-das-vagas'; Schedule = '0 20 * * *'; Process = 'com.vis.business.job.posting.VisBusinessReportTheJobPostingTotals' }
)

function Run([string]$label, [string[]]$arguments) {
	Write-Host "== $label"
	& $gcloud @arguments 2>&1 | ForEach-Object { "$_" } | Select-Object -Last 6 | ForEach-Object { Write-Host $_ }
	if ($LASTEXITCODE -ne 0) { throw "falhou: $label" }
}

function Exists([string[]]$arguments) {
	& $gcloud @arguments *> $null
	return $LASTEXITCODE -eq 0
}

Run 'APIs do Cloud Scheduler e do Cloud Run' @('services', 'enable', 'cloudscheduler.googleapis.com', 'run.googleapis.com', "--project=$Project", '--quiet')

$firstJob = $jobs[0].Name
$firstJobExists = Exists @('run', 'jobs', 'describe', $firstJob, "--project=$Project", "--region=$Region")
$image = ''
if ($SemImagem -and $firstJobExists) {
	$image = (& $gcloud run jobs describe $firstJob "--project=$Project" "--region=$Region" '--format=value(spec.template.spec.template.spec.containers[0].image)' 2>$null)
} else {
	$jar = $JarDoProcesso
	if (-not $jar) { $jar = Join-Path $workspace 'ccp_cron-tasks_jobsnow\target\ccp_cron-tasks_jobsnow-0.0.1-SNAPSHOT-all.jar' }
	$context = Join-Path $env:TEMP 'jobsnow-contexto-processo-diario'
	if (Test-Path $context) { Remove-Item $context -Recurse -Force -Confirm:$false }
	New-Item -ItemType Directory $context | Out-Null
	Copy-Item $jar (Join-Path $context 'app.jar')
	Copy-Item (Join-Path $PSScriptRoot 'processo-diario.Dockerfile') (Join-Path $context 'Dockerfile')
	$image = "$registry/processo-diario:$tag"
	$config = Join-Path $PSScriptRoot '08-cloudbuild.yaml'
	Run 'imagem do processo diario' @('builds', 'submit', $context, "--project=$Project", "--region=$Region", "--config=$config", "--substitutions=_IMAGE=$image,_VIS_URL=,_LOGIN_URL=", '--quiet')
	Remove-Item $context -Recurse -Force -Confirm:$false
}

foreach ($definition in $jobs) {
	$job = $definition.Name
	# os args vao num arquivo de flags: o PowerShell 5.1 estraga as aspas da entrada JSON quando a passa ao gcloud.cmd
	$flagsFile = Join-Path $env:TEMP "jobsnow-args-$job.yaml"
	$yaml = "--args:`n- $($definition.Process)`n- '$receiver'`n"
	[System.IO.File]::WriteAllText($flagsFile, $yaml, (New-Object System.Text.UTF8Encoding $false))
	$jobArguments = "--flags-file=$flagsFile"
	# uma tarefa por execucao, sem paralelismo; 1 h de limite (o e-mail aos recrutadores e o snapshot passam dos 10 min
	# padrao) e uma nova tentativa se falhar (Retries muda, 0 no job que publica em grupos). Mesma rede e mesma conta das
	# APIs, para chegar ao ES e ao Valkey da VPC.
	$retries = if ($null -ne $definition.Retries) { $definition.Retries } else { 1 }
	$timeout = if ($definition.Timeout) { $definition.Timeout } else { '3600s' }
	Run "job $job" @('run', 'jobs', 'deploy', $job, "--image=$image", "--project=$Project", "--region=$Region", $jobArguments,
		"--service-account=$runtimeAccount", '--memory=1Gi', '--cpu=1', '--tasks=1', '--parallelism=1', "--max-retries=$retries",
		"--task-timeout=$timeout", "--network=$Network", "--subnet=$Subnet", '--vpc-egress=private-ranges-only',
		"--set-secrets=application_properties=${PropertiesSecret}:latest", '--quiet')

	Run "permissao de disparar o job $job" @('run', 'jobs', 'add-iam-policy-binding', $job, "--project=$Project", "--region=$Region",
		"--member=serviceAccount:$runtimeAccount", '--role=roles/run.invoker', '--quiet')

	$uri = "https://run.googleapis.com/v2/projects/$Project/locations/$Region/jobs/${job}:run"
	$schedulerArguments = @($job, "--project=$Project", "--location=$Region", "--schedule=$($definition.Schedule)", "--time-zone=$TimeZone",
		"--uri=$uri", '--http-method=POST', "--oauth-service-account-email=$runtimeAccount", '--attempt-deadline=180s', '--quiet')
	if (Exists @('scheduler', 'jobs', 'describe', $job, "--project=$Project", "--location=$Region")) {
		Run "agendamento de $job (atualizado, estado mantido)" (@('scheduler', 'jobs', 'update', 'http') + $schedulerArguments)
	} else {
		Run "agendamento de $job" (@('scheduler', 'jobs', 'create', 'http') + $schedulerArguments)
	}
}

# jobs aposentados: apagados (agendamento e job) depois que os novos ja estao no ar
foreach ($retired in @('jobsnow-processo-diario')) {
	if (Exists @('scheduler', 'jobs', 'describe', $retired, "--project=$Project", "--location=$Region")) {
		Run "agendamento aposentado $retired" @('scheduler', 'jobs', 'delete', $retired, "--project=$Project", "--location=$Region", '--quiet')
	}
	if (Exists @('run', 'jobs', 'describe', $retired, "--project=$Project", "--region=$Region")) {
		Run "job aposentado $retired" @('run', 'jobs', 'delete', $retired, "--project=$Project", "--region=$Region", '--quiet')
	}
}

'== situacao'
foreach ($definition in $jobs) {
	$job = $definition.Name
	& $gcloud run jobs describe $job "--project=$Project" "--region=$Region" '--format=value(metadata.name,spec.template.spec.template.spec.containers[0].image,spec.template.spec.template.spec.containers[0].args)' 2>&1 | ForEach-Object { "$_" }
	& $gcloud scheduler jobs describe $job "--project=$Project" "--location=$Region" '--format=value(schedule,timeZone,state)' 2>&1 | ForEach-Object { "$_" }
}
