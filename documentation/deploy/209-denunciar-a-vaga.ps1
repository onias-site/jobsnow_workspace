# Link "Denunciar" no fim do rodape das vagas dos grupos do Telegram e do texto do WhatsApp (pedido do usuario em
# 2026-12-21): <a href="https://onias.site/meus-dados/vagas?tab=posts&jobPostingId=<id>">Denunciar</a>, a tela da vaga
# sozinha, sem login. Item novo VisJobPostingPublishingTexts.report; este script leva os seus 2 registros do
# jn_system_message (portugues e ingles), gerados do codigo pelo DumpBotConfigurationSeeds.java
# (209-sementes-denunciar-a-vaga.jsonl; o .py grava so o que difere).
# Ordem: ANTES do deploy dos consumidores e da API vis (o codigo novo le o item report; sem ele a publicacao da vaga e a
# gravacao da vaga com ddd falham). Sem -Gravar so mostra o que mudaria. Idempotente.
# Uso: powershell -NoProfile -ExecutionPolicy Bypass -File 209-denunciar-a-vaga.ps1 [-Local] [-Gravar]
param([switch]$Gravar, [switch]$Local)
$ErrorActionPreference = 'Stop'
$deploy = $PSScriptRoot
$workspace = (Resolve-Path (Join-Path $deploy '..\..')).Path
$tests = Join-Path $workspace 'ccp_rest-api-tests_jobsnow'
$java = 'C:\Program Files\Java\jdk-17\bin\java.exe'
$dumper = Join-Path $workspace 'documentation\roteiros-de-teste\automacao\DumpBotConfigurationSeeds.java'
$seeds = Join-Path $deploy '209-sementes-denunciar-a-vaga.jsonl'
$applier = Join-Path $deploy '209-denunciar-a-vaga.py'
Push-Location $tests
try {
	$ErrorActionPreference = 'Continue'
	& cmd /c "mvn -o -q test-compile dependency:build-classpath -Dmdep.outputFile=target\create-entities-cp.txt -Dmdep.includeScope=test"
	if ($LASTEXITCODE -ne 0) { throw 'falha na compilacao do Maven' }
	$ErrorActionPreference = 'Stop'
	$classpath = (Get-Content -Raw 'target\create-entities-cp.txt').Trim() -replace '\\', '/'
	Set-Content -Encoding ascii 'target\create-entities-args.txt' ('-cp "target/test-classes;target/classes;' + $classpath + '"')
	$ErrorActionPreference = 'Continue'
	& $java '-Dfile.encoding=UTF-8' '@target\create-entities-args.txt' $dumper $seeds 'com.vis.entities.VisEntityJobPosting' 2>&1 | Where-Object { "$_" -notmatch 'Commons Logging' } | ForEach-Object { "$_" }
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
