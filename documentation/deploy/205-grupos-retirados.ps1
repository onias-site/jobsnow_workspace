# Retira os grupos de vagas "Vagas RH / Melhorias JobsNow" (-1001301874026) e "JN Vagas sem escolaridade ou diploma"
# (-1001125512571), que deixaram de existir (pedido do usuario em 2026-12-21). Na ordem:
#   1. grupos das vagas (vis_position_instant_message_group, SavePositionInstantMessageGroups.java, pelo save da
#      entidade, sobrescrevendo), toda senioridade e todo ddd:
#        area 1 (T.I.): "Chuva de Vagas T.I + RH / R&S"; e, so estag e junior, "Vagas de estagio, JR e Trainee em T.I";
#        areas 2, 3 e 4: so "Essa e a danca do desempregado";
#   2. apaga os 2 grupos de vis_instant_message_group (205-grupos-retirados.py).
# Sem codigo novo: nao depende de deploy. Os grupos ficam 1 hora no cache: depois, nova revisao da API vis e reinicio dos
# consumidores do PM2 (ou esperar a hora). Sem -Gravar so mostra o que mudaria. Idempotente. Nenhum segredo e impresso.
# Uso: powershell -NoProfile -ExecutionPolicy Bypass -File 205-grupos-retirados.ps1 [-Local] [-Gravar]
param([switch]$Gravar, [switch]$Local)
$ErrorActionPreference = 'Stop'
$deploy = $PSScriptRoot
$workspace = (Resolve-Path (Join-Path $deploy '..\..')).Path
$tests = Join-Path $workspace 'ccp_rest-api-tests_jobsnow'
$java = 'C:\Program Files\Java\jdk-17\bin\java.exe'
$positionGroups = Join-Path $workspace 'documentation\roteiros-de-teste\automacao\SavePositionInstantMessageGroups.java'
$remover = Join-Path $deploy '205-grupos-retirados.py'
$localProperties = $env:application_properties
$state = @{ exitCode = 9 }

$chuva = '-1001150558288'
$danca = '-1001303593538'
$estagioEJunior = '-1006068821202'
$groupArguments = @("1=$chuva", "1:estag+junior=$estagioEJunior", "2=$danca", "3=$danca", "4=$danca")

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
		'--- 1. grupos das vagas'
		$env:application_properties = $javaProperties
		& $java -Xmx1g '-Dfile.encoding=UTF-8' '@target\create-entities-args.txt' $positionGroups @groupArguments @writeArgument 2>&1 | Where-Object { "$_" -notmatch 'Commons Logging' } | ForEach-Object { "$_" }
		$state.exitCode = $LASTEXITCODE
		$env:application_properties = $localProperties
		if ($state.exitCode -ne 0) { return }
		'--- 2. grupos retirados'
		& python -I $remover @target @writeArgument
		$state.exitCode = $LASTEXITCODE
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
