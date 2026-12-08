# /salvarRh e /salvarVaga recusam o e-mail suprimido (jn_email_suppressed) ou descadastrado (vis_recruiter_unsubscribed)
# (pedido do usuario em 2026-12-08). O codigo (vis c2eb6bd) vai pelos consumidores; este script leva as sementes do bot que
# mudaram: os passos saveRecruiter, saveRecruiterConfirmReactivation, saveJobPostingText e
# saveJobPostingConfirmRecruiterReactivation com os desvios emailSuppressed (403) e emailUnsubscribed (451), e os 4 textos
# novos (VisSupportSaveRecruiterMessages.emailSuppressed/emailUnsubscribed, portugues e ingles) do jn_system_message.
# O DumpBotConfigurationSeeds.java gera do codigo as sementes de configuracao de VisEntityRecruiterSignUpReturn e de
# VisEntityJobPosting (178-sementes-bot-salvar-rh.jsonl); o .py compara cada uma com o destino e grava so o que difere.
# Ordem: DEPOIS do deploy dos consumidores (os desvios novos so tem sentido com o jar novo; com o antigo nada quebra).
# O motor do bot le os passos ao iniciar: reiniciar os consumidores do PM2 depois (o deploy ja reinicia; se o script rodar
# depois do deploy, reiniciar de novo ou esperar a hora do cache). Sem -Gravar so mostra o que mudaria. Idempotente.
# Uso: powershell -NoProfile -ExecutionPolicy Bypass -File 178-salvar-rh-recusa-suprimidos-e-descadastrados.ps1 [-Local] [-Gravar]
param([switch]$Gravar, [switch]$Local)
$ErrorActionPreference = 'Stop'
$deploy = $PSScriptRoot
$workspace = (Resolve-Path (Join-Path $deploy '..\..')).Path
$tests = Join-Path $workspace 'ccp_rest-api-tests_jobsnow'
$java = 'C:\Program Files\Java\jdk-17\bin\java.exe'
$dumper = Join-Path $workspace 'documentation\roteiros-de-teste\automacao\DumpBotConfigurationSeeds.java'
$seeds = Join-Path $deploy '178-sementes-bot-salvar-rh.jsonl'
$applier = Join-Path $deploy '178-salvar-rh-recusa-suprimidos-e-descadastrados.py'
Push-Location $tests
try {
	$ErrorActionPreference = 'Continue'
	& cmd /c "mvn -o -q test-compile dependency:build-classpath -Dmdep.outputFile=target\create-entities-cp.txt -Dmdep.includeScope=test"
	if ($LASTEXITCODE -ne 0) { throw 'falha na compilacao do Maven' }
	$ErrorActionPreference = 'Stop'
	$classpath = (Get-Content -Raw 'target\create-entities-cp.txt').Trim() -replace '\\', '/'
	Set-Content -Encoding ascii 'target\create-entities-args.txt' ('-cp "target/test-classes;target/classes;' + $classpath + '"')
	$ErrorActionPreference = 'Continue'
	& $java '-Dfile.encoding=UTF-8' '@target\create-entities-args.txt' $dumper $seeds 'com.vis.entities.VisEntityRecruiterSignUpReturn' 'com.vis.entities.VisEntityJobPosting' 2>&1 | Where-Object { "$_" -notmatch 'Commons Logging' } | ForEach-Object { "$_" }
	if ($LASTEXITCODE -ne 0) { throw 'falha ao gerar as sementes' }
} finally {
	Pop-Location
}
$applyArguments = @()
if ($Gravar) { $applyArguments += '--gravar' }
$env:PYTHONIOENCODING = 'utf-8'
if ($Local) {
	& python -I $applier 'http://127.0.0.1:9200' @applyArguments
	exit $LASTEXITCODE
}
$state = @{ exitCode = 9 }
& (Join-Path $deploy 'com-tunel-de-producao.ps1') -Bloco { & python -I $applier @applyArguments; $state.exitCode = $LASTEXITCODE }
"saiu com $($state.exitCode)"
exit $state.exitCode
