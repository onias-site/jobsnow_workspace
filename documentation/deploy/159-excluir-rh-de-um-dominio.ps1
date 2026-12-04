# Aplica o /excluirRh (/deleteRecruiter) do bot de suporte a todo recrutador de producao cujo dominio contem um texto
# (pedido do usuario em 2026-12-04: "recrutasimples", 12 recrutadores ativos em sp., vsp. e cvsp.recrutasimples.com).
# O DeleteRecruitersThroughSupportCommand.java roda o mesmo passo do comando (VisSupportDeleteRecruiter): grava o e-mail
# em vis_recruiter_unsubscribed e o apaga de vis_recruiter e da gemea pelo deleteAnyWhere da entidade, com os decorators
# (contadores do jn_grouper, historico do versionavel). A lista dos e-mails vai para a pasta temporaria (fora do
# repositorio: tem e-mails); nada de e-mail e impresso.
# Sem -Gravar so mostra onde cada e-mail esta. Idempotente. Depois: o cache (Memorystore) guarda o que foi lido por ate 1 h.
# Uso: powershell -NoProfile -ExecutionPolicy Bypass -File 159-excluir-rh-de-um-dominio.ps1 -Dominio recrutasimples [-Gravar]
param([Parameter(Mandatory = $true)][string]$Dominio, [switch]$Gravar)
$ErrorActionPreference = 'Stop'
$deploy = $PSScriptRoot
$workspace = (Resolve-Path (Join-Path $deploy '..\..')).Path
$tests = Join-Path $workspace 'ccp_rest-api-tests_jobsnow'
$java = 'C:\Program Files\Java\jdk-17\bin\java.exe'
$executor = Join-Path $workspace 'documentation\roteiros-de-teste\automacao\DeleteRecruitersThroughSupportCommand.java'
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

	$emailsFile = Join-Path $env:TEMP 'excluir-rh-de-um-dominio.txt'
	$executorArguments = @($emailsFile)
	if ($Gravar) { $executorArguments += '--gravar' }
	$query = @{ size = 10000; _source = @('email'); query = @{ wildcard = @{ domain = @{ value = "*$($Dominio.ToLower())*" } } } } | ConvertTo-Json -Depth 10 -Compress
	$applyInProduction = {
		$ErrorActionPreference = 'Continue'
		$found = Invoke-RestMethod -Method Post -Uri 'http://127.0.0.1:9210/vis_recruiter,vis_inactive_recruiter/_search' -ContentType 'application/json' -Headers @{ Authorization = $env:ES_DESTINO_AUTH } -Body $query
		$emails = @($found.hits.hits | ForEach-Object { $_._source.email } | Sort-Object -Unique)
		"recrutadores com o dominio *$Dominio*: $($emails.Count)"
		Set-Content -Encoding ascii $emailsFile $emails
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
