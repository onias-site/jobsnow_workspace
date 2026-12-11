# E-mail mensal das vagas aos candidatos (pedido de 2026-12-11), so contra producao. Roda pela tarefa do Windows
# "JobsNow - vagas do mes aos candidatos" (agendar-vagas-do-mes-aos-candidatos.ps1), dia 1 de cada mes as 00:00:
#   1. liga o Elasticsearch 7.4 do legado (C:\elasticsearch-7.4.0, porta 9201) se estiver parado, le os candidatos de
#      profissionais2 (ler-candidatos-do-legado.py) e o desliga no fim se foi este script que o ligou;
#   2. acumula os e-mails legiveis do SendGrid e dos logs do Cloud Run (coletar-emails-legiveis.py): a producao guarda so
#      o SHA-1 do e-mail dos donos de curriculo;
#   3. compila o ccp_rest-api-tests_jobsnow e roda SendJobPostingsOfTheMonthToCandidates.java com o tunel de producao, a
#      application_properties do ambiente trocando, so neste processo, o Elasticsearch pelo do tunel e
#      tokenEmailKey/urlEmailKey pelos de C:\segredos\producao.json. Nenhum valor e impresso.
# Cada e-mail aceito grava o SHA-1 do destinatario no arquivo de controle do mes: rodar de novo continua de onde parou.
# Saida em c:\logs\vagas-do-mes\execucao-<AAAAMM>.log quando chamado pela tarefa.
# Uso: powershell -NoProfile -ExecutionPolicy Bypass -File enviar-vagas-do-mes-aos-candidatos.ps1 [-Modo contar|previa|enviar] [-Quantidade N] [-SemColeta]
#      contar: so conta; previa: grava o HTML dos N primeiros em c:\logs\vagas-do-mes\previa (nada e enviado nem gravado).
param(
	[ValidateSet('contar', 'previa', 'enviar')]
	[string]$Modo = 'enviar',
	[int]$Quantidade = -1,
	[string]$Front = 'https://onias.site',
	[string]$Pasta = 'c:\logs\vagas-do-mes',
	# usa so os e-mails ja acumulados (a coleta leva uns 15 min pelo limite do SendGrid)
	[switch]$SemColeta
)
$ErrorActionPreference = 'Stop'
$automation = $PSScriptRoot
$workspace = (Resolve-Path (Join-Path $automation '..\..\..')).Path
$tests = Join-Path $workspace 'ccp_rest-api-tests_jobsnow'
$data = Join-Path $env:TEMP ("candidatos-do-legado-" + [guid]::NewGuid().ToString('N') + ".json")
$known = Join-Path $Pasta 'emails-conhecidos.txt'
$control = Join-Path $Pasta ("enviados-" + (Get-Date -Format 'yyyyMM') + ".txt")
$java = 'C:\Program Files\Java\jdk-17\bin\java.exe'
$executor = Join-Path $automation 'SendJobPostingsOfTheMonthToCandidates.java'
$legacyHome = 'C:\elasticsearch-7.4.0'
$localProperties = $env:application_properties
$state = @{ exitCode = 9 }
$legacyStartedHere = $null
New-Item -ItemType Directory -Force $Pasta | Out-Null

function Test-Legacy {
	# o Windows PowerShell 5.1 nao tem -NoProxy no Invoke-RestMethod: WebRequest sem proxy
	try {
		# pronto = o indice do legado com os shards recuperados (logo depois de ligar, o ES responde 503 a busca)
		$request = [System.Net.WebRequest]::Create('http://127.0.0.1:9201/_cluster/health/profissionais2?wait_for_status=yellow&timeout=4s')
		$request.Proxy = $null
		$request.Timeout = 10000
		$response = $request.GetResponse()
		$response.Close()
		return $true
	} catch { return $false }
}

Push-Location $tests
try {
	if (-not (Test-Legacy)) {
		Write-Host '== ligando o Elasticsearch 7.4 do legado'
		$legacyStartedHere = Start-Process -FilePath (Join-Path $legacyHome 'bin\elasticsearch.bat') -WorkingDirectory $legacyHome -WindowStyle Hidden -PassThru
		for ($attempt = 0; $attempt -lt 60 -and -not (Test-Legacy); $attempt++) { Start-Sleep -Seconds 5 }
		if (-not (Test-Legacy)) { throw 'o Elasticsearch do legado nao subiu' }
	}
	$env:PYTHONIOENCODING = 'utf-8'
	& python -I (Join-Path $automation 'ler-candidatos-do-legado.py') $data
	if ($LASTEXITCODE -ne 0 -or -not (Test-Path $data)) { throw 'a leitura do legado falhou' }

	if ($SemColeta) {
		Write-Host '== sem coleta: so os e-mails ja acumulados'
	} else {
		Write-Host '== e-mails legiveis (SendGrid e logs do Cloud Run)'
		& python -I (Join-Path $automation 'coletar-emails-legiveis.py') $known
	}
	if (-not $SemColeta -and $LASTEXITCODE -ne 0) {
		# sem a coleta nova vale o que ja foi acumulado
		if (-not (Test-Path $known)) { throw 'a coleta dos e-mails falhou e nao ha arquivo acumulado' }
		Write-Host 'AVISO: a coleta falhou; seguindo com os e-mails ja acumulados'
	}

	$ErrorActionPreference = 'Continue'
	& cmd /c "mvn -o -q test-compile dependency:build-classpath -Dmdep.outputFile=target\create-entities-cp.txt -Dmdep.includeScope=test"
	if ($LASTEXITCODE -ne 0) { throw 'falha na compilacao do Maven' }
	$ErrorActionPreference = 'Stop'
	$classpath = (Get-Content -Raw 'target\create-entities-cp.txt').Trim() -replace '\\', '/'
	Set-Content -Encoding ascii 'target\create-entities-args.txt' ('-cp "target/test-classes;target/classes;' + $classpath + '"')

	$properties = $localProperties | ConvertFrom-Json
	$production = Get-Content 'C:\segredos\producao.json' -Raw | ConvertFrom-Json
	foreach ($key in 'tokenEmailKey', 'urlEmailKey') {
		if (-not $production.$key) { throw "C:\segredos\producao.json nao tem $key" }
		$properties | Add-Member -NotePropertyName $key -NotePropertyValue $production.$key -Force
	}
	$productionSecret = $production.'elasticsearch.secret'
	if (-not $productionSecret) { $productionSecret = $production.elasticsearch.secret }
	if (-not $productionSecret) { throw 'C:\segredos\producao.json nao tem elasticsearch.secret' }
	$properties | Add-Member -NotePropertyName 'elasticsearch.address' -NotePropertyValue 'http://localhost:9210' -Force
	$properties | Add-Member -NotePropertyName 'elasticsearch.secret' -NotePropertyValue $productionSecret -Force
	$productionProperties = $properties | ConvertTo-Json -Depth 20 -Compress

	$quantityArgument = if ($Quantidade -ge 0) { "$Quantidade" } else { "$([int]::MaxValue)" }
	$previewFolder = Join-Path $Pasta 'previa'
	$runInProduction = {
		$env:application_properties = $productionProperties
		$ErrorActionPreference = 'Continue'
		& $java -Xmx2g '-Dfile.encoding=UTF-8' '@target\create-entities-args.txt' $executor $data $known $Front $control $Modo $quantityArgument $previewFolder 2>&1 | Where-Object { "$_" -notmatch 'Commons Logging' } | ForEach-Object { "$_" }
		$state.exitCode = $LASTEXITCODE
		$env:application_properties = $localProperties
	}
	& (Join-Path $workspace 'documentation\deploy\com-tunel-de-producao.ps1') -Bloco $runInProduction
} finally {
	$env:application_properties = $localProperties
	Pop-Location
	Remove-Item $data -ErrorAction SilentlyContinue
	if ($legacyStartedHere) {
		# o elasticsearch.bat abre um java filho: derruba a arvore do processo que este script ligou
		& taskkill /PID $legacyStartedHere.Id /T /F | Out-Null
	}
}
exit $state.exitCode
