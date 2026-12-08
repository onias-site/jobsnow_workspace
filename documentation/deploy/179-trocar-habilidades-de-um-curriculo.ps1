# Troca habilidades da lista principal de um curriculo ativo em producao, a pedido do dono (2026-12-08: o usuario pediu
# tirar WINDOWS e UX e acrescentar BFF, GITLAB e PYTHON no proprio curriculo; SO e QA ficaram, por decisao dele, porque
# sao pais de LINUX, MACOS, JMETER e POSTMAN). O ChangeResumeSkills.java le o curriculo pela entidade, troca as
# habilidades (as novas com os pais do vis_skill), recalcula as implicitas como a aba Habilidades e grava pela entidade,
# com os decorators (grupos e contadores do jn_grouper, historico do versionavel), sem gastar a cota diaria do dono.
# Sem -Gravar so mostra o que mudaria. Depois: o cache (Memorystore) guarda o que foi lido por ate 1 h.
# Uso: powershell -NoProfile -ExecutionPolicy Bypass -File 179-trocar-habilidades-de-um-curriculo.ps1 -Email a@b.com -Tirar X,Y -Acrescentar Z [-Gravar]
param([Parameter(Mandatory = $true)][string]$Email, [string[]]$Tirar = @(), [string[]]$Acrescentar = @(), [switch]$Gravar)
$ErrorActionPreference = 'Stop'
$deploy = $PSScriptRoot
$workspace = (Resolve-Path (Join-Path $deploy '..\..')).Path
$tests = Join-Path $workspace 'ccp_rest-api-tests_jobsnow'
$java = 'C:\Program Files\Java\jdk-17\bin\java.exe'
$executor = Join-Path $workspace 'documentation\roteiros-de-teste\automacao\ChangeResumeSkills.java'
$localProperties = $env:application_properties
$state = @{ exitCode = 9 }
Push-Location $tests
try {
	$ErrorActionPreference = 'Continue'
	& cmd /c "mvn -o -q test-compile dependency:build-classpath -Dmdep.outputFile=target\create-entities-cp.txt -Dmdep.includeScope=test"
	if ($LASTEXITCODE -ne 0) { throw 'falha na compilacao do Maven' }
	$ErrorActionPreference = 'Stop'
	$classpath = (Get-Content -Raw 'target\create-entities-cp.txt').Trim() -replace '\\', '/'
	Set-Content -Encoding ascii 'target\create-entities-args.txt' ('-cp "target/test-classes;target/classes;' + $classpath + '"')

	$properties = $localProperties | ConvertFrom-Json
	$production = Get-Content 'C:\segredos\producao.json' -Raw | ConvertFrom-Json
	$productionSecret = $production.'elasticsearch.secret'
	if (-not $productionSecret) { $productionSecret = $production.elasticsearch.secret }
	if (-not $productionSecret) { throw 'C:\segredos\producao.json nao tem elasticsearch.secret' }
	$properties | Add-Member -NotePropertyName 'elasticsearch.address' -NotePropertyValue 'http://localhost:9210' -Force
	$properties | Add-Member -NotePropertyName 'elasticsearch.secret' -NotePropertyValue $productionSecret -Force
	$productionProperties = $properties | ConvertTo-Json -Depth 20 -Compress

	$executorArguments = @($Email.Trim().ToLower(), (($Tirar -join ',') + ','), (($Acrescentar -join ',') + ','))
	if ($Gravar) { $executorArguments += '--gravar' }
	$applyInProduction = {
		$ErrorActionPreference = 'Continue'
		$env:application_properties = $productionProperties
		& $java -Xmx1g '-Dfile.encoding=UTF-8' '@target\create-entities-args.txt' $executor @executorArguments 2>&1 | Where-Object { "$_" -notmatch 'Commons Logging' } | ForEach-Object { "$_" }
		$state.exitCode = $LASTEXITCODE
		$env:application_properties = $localProperties
	}
	& (Join-Path $deploy 'com-tunel-de-producao.ps1') -Bloco $applyInProduction
} finally {
	$env:application_properties = $localProperties
	Pop-Location
}
"saiu com $($state.exitCode)"
exit $state.exitCode
