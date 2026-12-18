# Cabecalho do texto do WhatsApp das vagas (filhos do vis_virtual_job_posting_ddd_hour, GET .../job-postings/ddd/{ddd}),
# pedido do usuario em 2026-12-18: so a primeira linha em negrito (entre asteriscos), a segunda sem negrito e sem o ponto
# final, com um espaco antes do parentese que fecha o link do curriculo (o WhatsApp o tomava como parte do endereco). O
# Telegram fica como estava (item opening). Item novo VisJobPostingPublishingTexts.whatsAppOpening; este script leva os
# seus 2 registros do jn_system_message (portugues e ingles), gerados do codigo pelo DumpBotConfigurationSeeds.java
# (204-sementes-cabecalho-whatsapp-das-vagas.jsonl); o .py grava so o que difere.
# Ordem: 1) este script com -Gravar ANTES do deploy (o codigo novo le o whatsAppOpening; sem ele a gravacao da vaga com
# ddd falha); 2) `/ccp-deploy consumidores vis` e reiniciar o PM2; 3) 204-filhos-do-whatsapp-com-cabecalho-novo.py --gravar,
# que troca o cabecalho dos filhos ja gravados. Sem -Gravar so mostra o que mudaria. Idempotente.
# Uso: powershell -NoProfile -ExecutionPolicy Bypass -File 204-cabecalho-whatsapp-das-vagas.ps1 [-Local] [-Gravar]
param([switch]$Gravar, [switch]$Local)
$ErrorActionPreference = 'Stop'
$deploy = $PSScriptRoot
$workspace = (Resolve-Path (Join-Path $deploy '..\..')).Path
$tests = Join-Path $workspace 'ccp_rest-api-tests_jobsnow'
$java = 'C:\Program Files\Java\jdk-17\bin\java.exe'
$dumper = Join-Path $workspace 'documentation\roteiros-de-teste\automacao\DumpBotConfigurationSeeds.java'
$seeds = Join-Path $deploy '204-sementes-cabecalho-whatsapp-das-vagas.jsonl'
$applier = Join-Path $deploy '204-cabecalho-whatsapp-das-vagas.py'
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
