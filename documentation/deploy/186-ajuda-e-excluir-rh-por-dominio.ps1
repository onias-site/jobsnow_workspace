# Sementes que faltavam em producao depois do deploy de 2026-12-10 (checar-producao): o texto de ajuda
# (jn_bot_command_explanation) de /verificarDenunciaDeVagaFalsa, que o script 185 nao levou, e as mensagens e a ajuda do
# /excluirRh por dominio (vis 13c9685, 2026-12-09), cujo codigo foi pelos consumidores no mesmo deploy sem as sementes.
# O DumpBotConfigurationSeeds.java gera do codigo as sementes de VisEntityRecruiterUnsubscribed e de
# VisEntityJobPostingReport (186-sementes-ajuda-e-excluir-rh-por-dominio.jsonl); o .py grava so o que difere do destino.
# O motor do bot le os passos ao iniciar: reiniciar os consumidores do PM2 depois. Sem -Gravar so mostra o que mudaria.
# Uso: powershell -NoProfile -ExecutionPolicy Bypass -File 186-ajuda-e-excluir-rh-por-dominio.ps1 [-Local] [-Gravar]
param([switch]$Gravar, [switch]$Local)
$ErrorActionPreference = 'Stop'
$deploy = $PSScriptRoot
$workspace = (Resolve-Path (Join-Path $deploy '..\..')).Path
$tests = Join-Path $workspace 'ccp_rest-api-tests_jobsnow'
$java = 'C:\Program Files\Java\jdk-17\bin\java.exe'
$dumper = Join-Path $workspace 'documentation\roteiros-de-teste\automacao\DumpBotConfigurationSeeds.java'
$seeds = Join-Path $deploy '186-sementes-ajuda-e-excluir-rh-por-dominio.jsonl'
$applier = Join-Path $deploy '186-ajuda-e-excluir-rh-por-dominio.py'
Push-Location $tests
try {
	$ErrorActionPreference = 'Continue'
	& cmd /c "mvn -o -q test-compile dependency:build-classpath -Dmdep.outputFile=target\create-entities-cp.txt -Dmdep.includeScope=test"
	if ($LASTEXITCODE -ne 0) { throw 'falha na compilacao do Maven' }
	$ErrorActionPreference = 'Stop'
	$classpath = (Get-Content -Raw 'target\create-entities-cp.txt').Trim() -replace '\\', '/'
	Set-Content -Encoding ascii 'target\create-entities-args.txt' ('-cp "target/test-classes;target/classes;' + $classpath + '"')
	$ErrorActionPreference = 'Continue'
	& $java '-Dfile.encoding=UTF-8' '@target\create-entities-args.txt' $dumper $seeds 'com.vis.entities.VisEntityRecruiterUnsubscribed' 'com.vis.entities.VisEntityJobPostingReport' 2>&1 | Where-Object { "$_" -notmatch 'Commons Logging' } | ForEach-Object { "$_" }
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
