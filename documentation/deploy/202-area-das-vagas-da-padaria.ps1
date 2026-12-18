# Troca a area (resumeType) de vagas ativas de um recrutador em producao (2026-12-17, pedido do usuario): as vagas
# "Chapeiro para Padaria" e "Profissional modelo (Excelencia no atendimento)" de rh@padariacarillo.com.br foram gravadas
# como tecnologia (resumeType 1) sem nenhuma habilidade na descricao e passam a 4. O ChangePositionResumeType.java le
# cada vaga pelo id, confere que a chave com o e-mail da o mesmo id e grava pela entidade, com os decorators (grupos e
# contadores do jn_grouper, dia de publicacao). Desde o mesmo dia a tela recusa a area 1 com 3 habilidades ou menos
# (VisJsonValidatorPositionTechnologyNeedsSkills). Sem -Gravar so mostra o que mudaria. Idempotente. Depois: o cache
# (Memorystore) guarda o que foi lido por ate 1 h.
# Uso: powershell -NoProfile -ExecutionPolicy Bypass -File 202-area-das-vagas-da-padaria.ps1 [-Email a@b.com] [-ResumeType 4] [-Ids id1,id2] [-Gravar]
param([string]$Email = 'rh@padariacarillo.com.br', [int]$ResumeType = 4,
	[string[]]$Ids = @('13b25342093e0be5c2e446d7397fd69daeb3a376', '-122c7b5cd97e50e15c20573ddeac530949f5af42'), [switch]$Gravar)
$ErrorActionPreference = 'Stop'
$deploy = $PSScriptRoot
$workspace = (Resolve-Path (Join-Path $deploy '..\..')).Path
$tests = Join-Path $workspace 'ccp_rest-api-tests_jobsnow'
$java = 'C:\Program Files\Java\jdk-17\bin\java.exe'
$executor = Join-Path $workspace 'documentation\roteiros-de-teste\automacao\ChangePositionResumeType.java'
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

	$executorArguments = @($Email.Trim().ToLower(), "$ResumeType", (($Ids -join ',') + ','))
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
