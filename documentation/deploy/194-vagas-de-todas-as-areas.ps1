# Vagas de todas as areas (pedido do usuario em 2026-12-16). O codigo (vis) vai pelos consumidores, pelo cron e pela API vis:
# o motor do /salvarVaga classifica a vaga (VisBusinessClassifyTheAreaOfTheJobPosting): de tecnologia quando o texto tem
# mais de uma skill do vis_skill; a de outra area e gravada sem a busca de curriculos e publicada so nos grupos comuns a
# todas as areas fora de T.I. Este script leva o resto, na ordem:
#   1. mapeamento: vis_job_posting.technology (boolean) (194-vagas-de-todas-as-areas.py);
#   2. grupos das vagas (vis_position_instant_message_group, SavePositionInstantMessageGroups.java), toda senioridade e
#      todo ddd salvo onde dito:
#        area 1 (T.I.): "Chuva de Vagas T.I + RH / R&S"; e, so estag e junior, "Vagas de estagio, JR e Trainee em T.I";
#        area 2 (RH): "Vagas RH / Melhorias JobsNow" e "Essa e a danca do desempregado" (o Chuva deixa de receber RH);
#        area 3 (universitario/tecnico): "Essa e a danca do desempregado";
#        area 4 (sem escolaridade): "JN Vagas sem escolaridade ou diploma" e "Essa e a danca do desempregado".
#      A vaga de outra area do /salvarVaga vai ao grupo comum as areas 2, 3 e 4: so o "Essa e a danca do desempregado".
# Ordem: DEPOIS do deploy dos consumidores, do cron e da API vis (o mapeamento antes do jar novo tambem serve). Os grupos
# ficam 1 hora no cache: reiniciar os consumidores do PM2 depois. Sem -Gravar so mostra o que mudaria. Idempotente.
# Nenhum segredo e impresso.
# Uso: powershell -NoProfile -ExecutionPolicy Bypass -File 194-vagas-de-todas-as-areas.ps1 [-Local] [-Gravar]
param([switch]$Gravar, [switch]$Local)
$ErrorActionPreference = 'Stop'
$deploy = $PSScriptRoot
$workspace = (Resolve-Path (Join-Path $deploy '..\..')).Path
$tests = Join-Path $workspace 'ccp_rest-api-tests_jobsnow'
$java = 'C:\Program Files\Java\jdk-17\bin\java.exe'
$positionGroups = Join-Path $workspace 'documentation\roteiros-de-teste\automacao\SavePositionInstantMessageGroups.java'
$applier = Join-Path $deploy '194-vagas-de-todas-as-areas.py'
$localProperties = $env:application_properties
$state = @{ exitCode = 9 }

$chuva = '-1001150558288'
$rh = '-1001301874026'
$danca = '-1001303593538'
$semEscolaridade = '-1001125512571'
$estagioEJunior = '-1006068821202'
$groupArguments = @("1=$chuva", "1:estag+junior=$estagioEJunior", "2=$rh", "2=$danca", "3=$danca", "4=$semEscolaridade", "4=$danca")

Push-Location $tests
try {
	$ErrorActionPreference = 'Continue'
	& cmd /c "mvn -o -q test-compile dependency:build-classpath -Dmdep.outputFile=target\create-entities-cp.txt -Dmdep.includeScope=test"
	if ($LASTEXITCODE -ne 0) { throw 'falha na compilacao do Maven' }
	$ErrorActionPreference = 'Stop'
	$classpath = (Get-Content -Raw 'target\create-entities-cp.txt').Trim() -replace '\\', '/'
	Set-Content -Encoding ascii 'target\create-entities-args.txt' ('-cp "target/test-classes;target/classes;' + $classpath + '"')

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
		'--- 1. mapeamento'
		& python -I $applier @target @writeArgument
		if ($LASTEXITCODE -ne 0) { $state.exitCode = 1; return }
		'--- 2. grupos das vagas'
		$env:application_properties = $javaProperties
		& $java -Xmx1g '-Dfile.encoding=UTF-8' '@target\create-entities-args.txt' $positionGroups @groupArguments @writeArgument 2>&1 | Where-Object { "$_" -notmatch 'Commons Logging' } | ForEach-Object { "$_" }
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
