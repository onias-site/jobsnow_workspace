# /salvarVaga, totais, senioridade e grupos (pedido do usuario em 2026-12-15). O codigo (jn, jb e vis) vai pelos consumidores,
# pelo cron e pela API vis; este script leva o resto, na ordem:
#   1. gera do codigo (DumpBotConfigurationSeeds.java) as sementes de configuracao de VisEntityJobPosting
#      (193-sementes-salvar-vaga.jsonl) e roda o .py: mapeamento (jn_bot_command.exitBusiness, vis_job_posting.seniority) e
#      as sementes que diferem (o comando saveJobPosting com o exitBusiness dos totais e os 2 textos dos totais);
#   2. carga inicial dos totais (GTE) de vis_job_posting e vis_job_posting_email_recipient no jn_grouper
#      (LoadRecordsTotals.java, com a contagem de cada indice lida logo antes);
#   3. grupos das vagas (vis_position_instant_message_group, SavePositionInstantMessageGroups.java): o grupo
#      -1001303593538 (era "JN Vagas de nivel universitario, tecnico ou profissionalizante", agora "Essa e a danca do
#      desempregado") passa a receber as areas 2, 3 e 4, toda senioridade e todo ddd (nao a 1, T.I); com -NovoGrupoChatId, o
#      grupo novo "Vagas de estagio, JR e Trainee em T.I" recebe a area 1 so nas senioridades estag e junior, todo ddd;
#   4. nome e link dos grupos (vis_instant_message_group, SaveInstantMessageGroups.java): o nome novo do grupo renomeado
#      (193-grupos-de-mensagem.tsv) e, com -NovoGrupoChatId e -NovoGrupoLink, o grupo novo.
# O bot user tem de estar no grupo novo antes (senao a publicacao falha nele). Ordem: DEPOIS do deploy dos consumidores, do
# cron e da API vis (a carga dos totais conta o que o codigo novo ainda nao contou; o mapeamento antes do jar novo tambem
# serve). O motor do bot le os comandos ao iniciar: reiniciar os consumidores do PM2 depois. Os grupos ficam 1 hora no cache.
# Sem -Gravar so mostra o que mudaria. Idempotente. Nenhum segredo e impresso.
# Uso: powershell -NoProfile -ExecutionPolicy Bypass -File 193-salvar-vaga-totais-senioridade-e-grupos.ps1
#        [-NovoGrupoChatId <chatId> -NovoGrupoLink <https://t.me/...>] [-Local] [-Gravar]
param([string]$NovoGrupoChatId = '', [string]$NovoGrupoLink = '', [switch]$Gravar, [switch]$Local)
$ErrorActionPreference = 'Stop'
$deploy = $PSScriptRoot
$workspace = (Resolve-Path (Join-Path $deploy '..\..')).Path
$tests = Join-Path $workspace 'ccp_rest-api-tests_jobsnow'
$java = 'C:\Program Files\Java\jdk-17\bin\java.exe'
$automation = Join-Path $workspace 'documentation\roteiros-de-teste\automacao'
$dumper = Join-Path $automation 'DumpBotConfigurationSeeds.java'
$totalsLoader = Join-Path $automation 'LoadRecordsTotals.java'
$positionGroups = Join-Path $automation 'SavePositionInstantMessageGroups.java'
$groupNames = Join-Path $automation 'SaveInstantMessageGroups.java'
$seeds = Join-Path $deploy '193-sementes-salvar-vaga.jsonl'
$applier = Join-Path $deploy '193-salvar-vaga-totais-senioridade-e-grupos.py'
$renamedGroups = Join-Path $deploy '193-grupos-de-mensagem.tsv'
$localProperties = $env:application_properties
$state = @{ exitCode = 9 }

$chuva = '-1001150558288'
$rh = '-1001301874026'
$danca = '-1001303593538'
$semEscolaridade = '-1001125512571'
$groupArguments = @("1=$chuva", "2=$chuva", "2=$rh", "2=$danca", "3=$danca", "4=$semEscolaridade", "4=$danca")
if ($NovoGrupoChatId) {
	if (-not $NovoGrupoLink) { throw 'com -NovoGrupoChatId, passe tambem -NovoGrupoLink' }
	$groupArguments += "1:estag+junior=$NovoGrupoChatId"
}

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
	$ErrorActionPreference = 'Stop'

	# a lista dos nomes: o grupo renomeado e, quando dado, o grupo novo (UTF-8 sem BOM, que o executor leria no chatId)
	$groupsFile = Join-Path $tests 'target\193-grupos-de-mensagem.tsv'
	$groupLines = (Get-Content -Raw -Encoding UTF8 $renamedGroups).TrimEnd()
	if ($NovoGrupoChatId) { $groupLines += "`n$NovoGrupoChatId`tVagas de est" + [char]0x00E1 + "gio, JR e Trainee em T.I`t$NovoGrupoLink" }
	[IO.File]::WriteAllText($groupsFile, $groupLines + "`n", (New-Object System.Text.UTF8Encoding($false)))

	$writeArgument = @()
	if ($Gravar) { $writeArgument += '--gravar' }
	$target = @()
	if ($Local) { $target += 'http://127.0.0.1:9200' }
	$javaProperties = $localProperties
	if (-not $Local) {
		$properties = $localProperties | ConvertFrom-Json
		$production = Get-Content 'C:\segredos\producao.json' -Raw | ConvertFrom-Json
		$productionSecret = $production.'elasticsearch.secret'
		if (-not $productionSecret) { $productionSecret = $production.elasticsearch.secret }
		if (-not $productionSecret) { throw 'C:\segredos\producao.json nao tem elasticsearch.secret' }
		$properties | Add-Member -NotePropertyName 'elasticsearch.address' -NotePropertyValue 'http://localhost:9210' -Force
		$properties | Add-Member -NotePropertyName 'elasticsearch.secret' -NotePropertyValue $productionSecret -Force
		$javaProperties = $properties | ConvertTo-Json -Depth 20 -Compress
	}
	$env:PYTHONIOENCODING = 'utf-8'
	$steps = {
		$ErrorActionPreference = 'Continue'
		'--- 1. mapeamento e sementes'
		& python -I $applier @target @writeArgument
		if ($LASTEXITCODE -ne 0) { $state.exitCode = 1; return }
		'--- 2. totais'
		$counts = @(& python -I $applier @target '--contagens')
		$env:application_properties = $javaProperties
		& $java -Xmx1g '-Dfile.encoding=UTF-8' '@target\create-entities-args.txt' $totalsLoader @counts @writeArgument 2>&1 | Where-Object { "$_" -notmatch 'Commons Logging' } | ForEach-Object { "$_" }
		if ($LASTEXITCODE -ne 0) { $state.exitCode = 2; $env:application_properties = $localProperties; return }
		'--- 3. grupos das vagas'
		& $java -Xmx1g '-Dfile.encoding=UTF-8' '@target\create-entities-args.txt' $positionGroups @groupArguments @writeArgument 2>&1 | Where-Object { "$_" -notmatch 'Commons Logging' } | ForEach-Object { "$_" }
		if ($LASTEXITCODE -ne 0) { $state.exitCode = 3; $env:application_properties = $localProperties; return }
		'--- 4. nome e link dos grupos'
		& $java -Xmx1g '-Dfile.encoding=UTF-8' '@target\create-entities-args.txt' $groupNames $groupsFile @writeArgument 2>&1 | Where-Object { "$_" -notmatch 'Commons Logging' } | ForEach-Object { "$_" }
		$state.exitCode = $LASTEXITCODE
		$env:application_properties = $localProperties
	}
	if ($Local) {
		& $steps
	} else {
		& (Join-Path $deploy 'com-tunel-de-producao.ps1') -Bloco $steps
	}
} finally {
	$env:application_properties = $localProperties
	Pop-Location
}
"saiu com $($state.exitCode)"
exit $state.exitCode
