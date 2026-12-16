# Chave de API do endpoint POST /resume/{email}/job-postings da API vis (pedido do usuario em 2026-12-16): um robo que
# salva vagas manda a chave no cabecalho apiKey, sem login (sem sessionToken, User-Agent ou IP); a chave so vale nesse
# endpoint, so para o e-mail a que foi emitida (o do caminho) e por 1 ano. Indice novo vis_job_posting_api_key.
# Sem -Gravar: so confere/simula o indice. Com -Gravar: cria o indice e, com -Email, emite uma chave nova
# (IssueJobPostingApiKey.java): a chave em texto puro vai SO para C:\segredos\chave-api-vagas[-local].txt; no banco fica
# o SHA-256. Emitir de novo cria outra chave (a anterior continua valendo ate vencer; apagar o registro a revoga).
# Ordem: este script com -Gravar ANTES do deploy da API vis (a API le o indice).
# Uso: powershell -NoProfile -ExecutionPolicy Bypass -File 198-chave-de-api-das-vagas.ps1 [-Local] [-Gravar] [-Email <e-mail>]
param([switch]$Gravar, [switch]$Local, [string]$Email = '')
$ErrorActionPreference = 'Stop'
$deploy = $PSScriptRoot
$workspace = (Resolve-Path (Join-Path $deploy '..\..')).Path
$tests = Join-Path $workspace 'ccp_rest-api-tests_jobsnow'
$java = 'C:\Program Files\Java\jdk-17\bin\java.exe'
$issuer = Join-Path $workspace 'documentation\roteiros-de-teste\automacao\IssueJobPostingApiKey.java'
$records = Join-Path $deploy '198-registro-da-chave.jsonl'
$applier = Join-Path $deploy '198-chave-de-api-das-vagas.py'
$keyFile = if ($Local) { 'C:\segredos\chave-api-vagas-local.txt' } else { 'C:\segredos\chave-api-vagas.txt' }
if ($Gravar -and $Email) {
	Push-Location $tests
	try {
		$ErrorActionPreference = 'Continue'
		& cmd /c "mvn -o -q test-compile dependency:build-classpath -Dmdep.outputFile=target\create-entities-cp.txt -Dmdep.includeScope=test"
		if ($LASTEXITCODE -ne 0) { throw 'falha na compilacao do Maven' }
		$ErrorActionPreference = 'Stop'
		$classpath = (Get-Content -Raw 'target\create-entities-cp.txt').Trim() -replace '\\', '/'
		Set-Content -Encoding ascii 'target\create-entities-args.txt' ('-cp "target/test-classes;target/classes;' + $classpath + '"')
		$ErrorActionPreference = 'Continue'
		& $java '-Dfile.encoding=UTF-8' '@target\create-entities-args.txt' $issuer $records $keyFile $Email 2>&1 | Where-Object { "$_" -notmatch 'Commons Logging' } | ForEach-Object { "$_" }
		if ($LASTEXITCODE -ne 0) { throw 'falha ao emitir a chave' }
	} finally {
		Pop-Location
	}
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
