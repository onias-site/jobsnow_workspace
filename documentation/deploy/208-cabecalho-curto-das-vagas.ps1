# Cabecalho curto das vagas (pedido do usuario em 2026-12-21): "Vaga demais pra ver aqui? Veja so as do seu cv aqui e
# gratuitamente enviamos teu cv para 2 mil rhs diferentes todos os dias aqui", nos grupos do Telegram (item opening) e no
# texto do WhatsApp (whatsAppOpening, filhos do vis_virtual_job_posting_ddd_hour). Leva os 4 registros do
# jn_system_message (portugues e ingles), gerados do codigo pelo DumpBotConfigurationSeeds.java
# (208-sementes-cabecalho-curto-das-vagas.jsonl; o .py grava so o que difere), e depois troca o cabecalho dos filhos ja
# gravados (208-filhos-do-whatsapp-com-cabecalho-curto.py). Nao depende de deploy: o codigo le o texto do banco. O texto
# fica 1 hora no cache: rodar de novo uma hora depois, para os filhos gravados nesse meio tempo. Sem -Gravar so mostra o
# que mudaria. Idempotente.
# Uso: powershell -NoProfile -ExecutionPolicy Bypass -File 208-cabecalho-curto-das-vagas.ps1 [-Local] [-Gravar]
param([switch]$Gravar, [switch]$Local)
$ErrorActionPreference = 'Stop'
$deploy = $PSScriptRoot
$workspace = (Resolve-Path (Join-Path $deploy '..\..')).Path
$tests = Join-Path $workspace 'ccp_rest-api-tests_jobsnow'
$java = 'C:\Program Files\Java\jdk-17\bin\java.exe'
$dumper = Join-Path $workspace 'documentation\roteiros-de-teste\automacao\DumpBotConfigurationSeeds.java'
$seeds = Join-Path $deploy '208-sementes-cabecalho-curto-das-vagas.jsonl'
$applier = Join-Path $deploy '208-cabecalho-curto-das-vagas.py'
$children = Join-Path $deploy '208-filhos-do-whatsapp-com-cabecalho-curto.py'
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
	if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
	& python -I $children 'http://127.0.0.1:9200' @applyArguments
	exit $LASTEXITCODE
}
$state = @{ exitCode = 9 }
& (Join-Path $deploy 'com-tunel-de-producao.ps1') -Bloco { & python -I $applier @applyArguments; $state.exitCode = $LASTEXITCODE; if ($state.exitCode -eq 0) { & python -I $children @applyArguments; $state.exitCode = $LASTEXITCODE } }
"saiu com $($state.exitCode)"
exit $state.exitCode
