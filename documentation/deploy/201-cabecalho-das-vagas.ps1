# Cabecalho e rodape das vagas do /salvarVaga e do /salvarVagaJr (pedido do usuario em 2026-12-17), nos grupos do
# Telegram e nos filhos do vis_virtual_job_posting_ddd_hour (texto do WhatsApp): o cabecalho passa a ser o texto novo aos
# candidatos (item novo VisJobPostingPublishingTexts.opening: "Muita vaga para olhar nesse grupo? veja so as que tem a
# ver com o seu cv ... enviamos seu cv para 2 mil rhs todos os dias, cadastre"), e os links dos outros grupos (item
# header, que fica com o nome por ser a chave dos registros) vao para o fim do rodape. No WhatsApp, cabecalho e rodape
# entre asteriscos (negrito). O codigo vai pelos consumidores e pela vis; este script leva os 2 registros novos do
# jn_system_message (opening, portugues e ingles), gerados do codigo pelo DumpBotConfigurationSeeds.java
# (201-sementes-cabecalho-das-vagas.jsonl, so os textos de VisJobPostingPublishingTexts); o .py grava so o que difere.
# Ordem: este script com -Gravar ANTES do deploy dos consumidores e da vis (o codigo novo le o opening; sem ele a
# publicacao falha), depois `/ccp-deploy consumidores vis` e reiniciar o PM2. Sem -Gravar so mostra o que mudaria.
# Idempotente.
# Uso: powershell -NoProfile -ExecutionPolicy Bypass -File 201-cabecalho-das-vagas.ps1 [-Local] [-Gravar]
param([switch]$Gravar, [switch]$Local)
$ErrorActionPreference = 'Stop'
$deploy = $PSScriptRoot
$workspace = (Resolve-Path (Join-Path $deploy '..\..')).Path
$tests = Join-Path $workspace 'ccp_rest-api-tests_jobsnow'
$java = 'C:\Program Files\Java\jdk-17\bin\java.exe'
$dumper = Join-Path $workspace 'documentation\roteiros-de-teste\automacao\DumpBotConfigurationSeeds.java'
$seeds = Join-Path $deploy '201-sementes-cabecalho-das-vagas.jsonl'
$applier = Join-Path $deploy '201-cabecalho-das-vagas.py'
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
