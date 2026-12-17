# Vagas home office ja gravadas no ddd 10 (2026-12-17, pedido do usuario): poe ddd = [10] nos registros do arquivo de ids
# e cada uma no grupo do ddd 10 da hora em que foi salva, com o texto pronto para o WhatsApp (cabecalho e rodape).
# Rodar depois do 199-ddd-das-vagas.py --gravar (mapeamento) e do deploy dos consumidores. As vagas saem do endpoint 24
# horas depois de salvas, como as outras. Idempotente. Sem -Gravar so mostra o plano.
# Uso: powershell -NoProfile -ExecutionPolicy Bypass -File 199-vagas-home-office.ps1 -Ids <ids.txt> [-Local] [-Gravar]
param([Parameter(Mandatory = $true)][string]$Ids, [switch]$Gravar, [switch]$Local)
$ErrorActionPreference = 'Stop'
$deploy = $PSScriptRoot
$workspace = (Resolve-Path (Join-Path $deploy '..\..')).Path
$tests = Join-Path $workspace 'ccp_rest-api-tests_jobsnow'
$java = 'C:\Program Files\Java\jdk-17\bin\java.exe'
$executor = Join-Path $workspace 'documentation\roteiros-de-teste\automacao\LoadHomeOfficeJobPostings.java'
$marker = Join-Path $deploy '199-vagas-home-office.py'
$idsFile = (Resolve-Path $Ids).Path
$records = [IO.Path]::ChangeExtension($idsFile, '.jsonl')
$localProperties = $env:application_properties
$state = @{ exitCode = 9 }
$flag = @()
if ($Gravar) { $flag += '--gravar' }
$env:PYTHONIOENCODING = 'utf-8'
Push-Location $tests
try {
	$ErrorActionPreference = 'Continue'
	& cmd /c "mvn -o -q test-compile dependency:build-classpath -Dmdep.outputFile=target\create-entities-cp.txt -Dmdep.includeScope=test"
	if ($LASTEXITCODE -ne 0) { throw 'falha na compilacao do Maven' }
	$ErrorActionPreference = 'Stop'
	$classpath = (Get-Content -Raw 'target\create-entities-cp.txt').Trim() -replace '\\', '/'
	Set-Content -Encoding ascii 'target\create-entities-args.txt' ('-cp "target/test-classes;target/classes;' + $classpath + '"')

	$load = {
		$ErrorActionPreference = 'Continue'
		& python -I $marker $target $idsFile $records @flag
		$state.exitCode = $LASTEXITCODE
		if ($state.exitCode -ne 0) { return }
		$env:application_properties = $targetProperties
		& $java -Xmx1g '-Dfile.encoding=UTF-8' '@target\create-entities-args.txt' $executor $records @flag 2>&1 | Where-Object { "$_" -notmatch 'Commons Logging' } | ForEach-Object { "$_" }
		$state.exitCode = $LASTEXITCODE
		$env:application_properties = $localProperties
	}
	if ($Local) {
		$target = 'http://127.0.0.1:9200'
		$targetProperties = $localProperties
		& $load
	} else {
		$target = 'http://127.0.0.1:9210'
		$properties = $localProperties | ConvertFrom-Json
		$production = Get-Content 'C:\segredos\producao.json' -Raw | ConvertFrom-Json
		$secret = $production.'elasticsearch.secret'
		if (-not $secret) { $secret = $production.elasticsearch.secret }
		if (-not $secret) { throw 'C:\segredos\producao.json nao tem elasticsearch.secret' }
		$properties | Add-Member -NotePropertyName 'elasticsearch.address' -NotePropertyValue 'http://localhost:9210' -Force
		$properties | Add-Member -NotePropertyName 'elasticsearch.secret' -NotePropertyValue $secret -Force
		$targetProperties = $properties | ConvertTo-Json -Depth 20 -Compress
		& (Join-Path $deploy 'com-tunel-de-producao.ps1') -Bloco $load
	}
} finally {
	$env:application_properties = $localProperties
	Pop-Location
}
"saiu com $($state.exitCode)"
exit $state.exitCode
