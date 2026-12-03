# Vagas do /salvarVaga publicadas de minuto em minuto (2026-12-03): o Cloud Scheduler publica a cada minuto uma mensagem
# na fila com.vis.business.job.posting.VisBusinessPublishJobPostingsOfTheMinute, que o consumidor da VM (PM2, 1 thread)
# executa: le os grupos de vis_virtual_job_posting_minute do minuto atual e dos 60 anteriores, publica as vagas nos grupos
# de tecnologia do bot user e as tira dos grupos (mensagens acumuladas com o consumidor parado nao repetem nada). Sem JVM
# nova por execucao, ao contrario dos jobs do Cloud Run do script 32.
#
# O que faz (idempotente):
#   1. cria o topico e a assinatura da fila (como o 03-criar-filas.ps1, so esta linha de topicos.tsv);
#   2. da ao agente de servico do Cloud Scheduler a permissao de publicar no topico;
#   3. cria (ou atualiza) o agendamento jobsnow-vagas-do-bot-por-minuto, '* * * * *', America/Sao_Paulo, alvo Pub/Sub,
#      corpo {"mensageriaReceiver":"com.jn.mensageria.JnMensageriaReceiver","operation":""} (o mesmo receptor dos jobs).
# Ordem: depois do deploy dos consumidores e do script 152 completo. O job jobsnow-vagas-do-bot-por-hora sai no proximo
# /ccp-deploy cron (lista de aposentados do script 32).
# Uso: .\153-agendamento-das-vagas-por-minuto.ps1
param(
	[string]$Project = 'jobsnow-prd',
	[string]$Region = 'southamerica-east1',
	[string]$TimeZone = 'America/Sao_Paulo'
)

$gcloud = Join-Path $env:LOCALAPPDATA 'Google\Cloud SDK\google-cloud-sdk\bin\gcloud.cmd'
$topic = 'com.vis.business.job.posting.VisBusinessPublishJobPostingsOfTheMinute'
$job = 'jobsnow-vagas-do-bot-por-minuto'
$body = '{"mensageriaReceiver":"com.jn.mensageria.JnMensageriaReceiver","operation":""}'

function Run([string]$what, [string[]]$arguments) {
	& $gcloud @arguments
	if ($LASTEXITCODE -ne 0) { throw "falhou: $what" }
	Write-Output "ok: $what"
}

function Exists([string[]]$arguments) {
	& $gcloud @arguments *> $null
	return $LASTEXITCODE -eq 0
}

if (-not (Exists @('pubsub', 'topics', 'describe', $topic, "--project=$Project"))) {
	Run 'topico' @('pubsub', 'topics', 'create', $topic, "--project=$Project", "--message-storage-policy-allowed-regions=$Region", '--quiet')
}
if (-not (Exists @('pubsub', 'subscriptions', 'describe', $topic, "--project=$Project"))) {
	# 1 h de retencao: uma mensagem velha so leria os 60 minutos antes dela, e a mais nova ja os publica
	Run 'assinatura' @('pubsub', 'subscriptions', 'create', $topic, "--project=$Project", "--topic=$topic", '--ack-deadline=600',
		'--message-retention-duration=1h', '--expiration-period=never', '--min-retry-delay=10s', '--max-retry-delay=600s', '--quiet')
}

$projectNumber = (& $gcloud projects describe $Project '--format=value(projectNumber)').Trim()
$schedulerAgent = "service-$projectNumber@gcp-sa-cloudscheduler.iam.gserviceaccount.com"
Run 'permissao de publicar do Cloud Scheduler' @('pubsub', 'topics', 'add-iam-policy-binding', $topic, "--project=$Project",
	"--member=serviceAccount:$schedulerAgent", '--role=roles/pubsub.publisher', '--quiet')

# o corpo vai num arquivo: o PowerShell 5.1 estraga as aspas do JSON quando o passa ao gcloud.cmd
$bodyFile = Join-Path $env:TEMP 'jobsnow-vagas-por-minuto.json'
[System.IO.File]::WriteAllText($bodyFile, $body, (New-Object System.Text.UTF8Encoding $false))
$schedulerArguments = @($job, "--project=$Project", "--location=$Region", '--schedule=* * * * *', "--time-zone=$TimeZone",
	"--topic=$topic", "--message-body-from-file=$bodyFile", '--quiet')
if (Exists @('scheduler', 'jobs', 'describe', $job, "--project=$Project", "--location=$Region")) {
	Run "agendamento de $job (atualizado)" (@('scheduler', 'jobs', 'update', 'pubsub') + $schedulerArguments)
} else {
	Run "agendamento de $job" (@('scheduler', 'jobs', 'create', 'pubsub') + $schedulerArguments)
}
& $gcloud scheduler jobs describe $job "--project=$Project" "--location=$Region" '--format=value(schedule,timeZone,state,pubsubTarget.topicName)'
