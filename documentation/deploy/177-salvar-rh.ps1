# Aplica o /salvarRh (/saveRecruiter) do bot de suporte a uma lista de e-mails em producao (pedido do usuario em
# 2026-12-08: um recrutador de borgestalent.com.br). O SaveRecruitersThroughSupportCommand.java roda o mesmo primeiro passo do
# comando (VisSupportSaveRecruiter): o e-mail que nao esta em nenhum lado vira recrutador ativo com a origem support,
# pela entidade, com os decorators (contadores e grupos do jn_grouper, historico do versionavel); um ja ativo ou inativo
# nao muda (o comando so perguntaria ao operador). A lista vai para a pasta temporaria (fora do repositorio).
# Sem -Gravar so mostra onde cada e-mail esta. Idempotente. Depois: o cache (Memorystore) guarda o que foi lido por ate 1 h.
# Uso: powershell -NoProfile -ExecutionPolicy Bypass -File 177-salvar-rh.ps1 -Emails a@b.com,c@d.com [-Gravar]
param([Parameter(Mandatory = $true)][string[]]$Emails, [switch]$Gravar)
$ErrorActionPreference = 'Stop'
$deploy = $PSScriptRoot
$workspace = (Resolve-Path (Join-Path $deploy '..\..')).Path
$tests = Join-Path $workspace 'ccp_rest-api-tests_jobsnow'
$java = 'C:\Program Files\Java\jdk-17\bin\java.exe'
$executor = Join-Path $workspace 'documentation\roteiros-de-teste\automacao\SaveRecruitersThroughSupportCommand.java'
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

	$emailsFile = Join-Path $env:TEMP 'salvar-rh.txt'
	$executorArguments = @($emailsFile)
	if ($Gravar) { $executorArguments += '--gravar' }
	$applyInProduction = {
		$ErrorActionPreference = 'Continue'
		$emails = @($Emails | ForEach-Object { $_ -split ',' } | ForEach-Object { $_.Trim().Normalize([Text.NormalizationForm]::FormKC).ToLower() } | Where-Object { $_ })
		"e-mails: $($emails.Count)"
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
