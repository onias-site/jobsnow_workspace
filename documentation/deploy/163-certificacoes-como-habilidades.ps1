# Cadastra as certificacoes como habilidades no vis_skill (2026-12-07, pedido do usuario: "use os motores dos comandos
# /salvarHabilidade e /alterarHierarquiaDeHabilidades para criar novas skills e em seguida associar hierarquias; a
# descricao dos acronimos como sinonimos", ex. SCJP na hierarquia do JAVA, sinonimo SUN CERTIFIED JAVA PROGRAMMER).
# As linhas estao em 163-sementes-certificacoes.tsv (skill, sinonimos e pais separados por virgula). O executor
# SaveCertificationSkills.java roda os mesmos motores e as mesmas recusas dos dois comandos do operador
# (VisBusinessSkillSuggestionApply e VisBusinessSkillFixHierarchyItem, gravando pela entidade VisEntitySkill: o save
# atualiza os grupos de iniciais do jn_grouper e o vis_skill_dictionary). Cada certificacao recebe o pai direto e os
# ancestrais gravados dele (o parent do vis_skill e achatado). Idempotente (regra merge do vis_skill).
# Sem -Gravar so mostra o plano. -Local roda contra o ES local (9200) em vez da producao pelo tunel.
# Depois: o cache (Memorystore) das APIs guarda as skills lidas por ate 1 hora.
# -Sementes troca o arquivo das linhas (desde 2026-12-08, usado pelo 164 para o COUPA).
# Uso: powershell -NoProfile -ExecutionPolicy Bypass -File 163-certificacoes-como-habilidades.ps1 [-Local] [-Gravar] [-Sementes <arquivo.tsv>]
param([switch]$Gravar, [switch]$Local, [string]$Sementes = '')
$ErrorActionPreference = 'Stop'
$deploy = $PSScriptRoot
$workspace = (Resolve-Path (Join-Path $deploy '..\..')).Path
$tests = Join-Path $workspace 'ccp_rest-api-tests_jobsnow'
$java = 'C:\Program Files\Java\jdk-17\bin\java.exe'
$executor = Join-Path $workspace 'documentation\roteiros-de-teste\automacao\SaveCertificationSkills.java'
$seeds = if ($Sementes) { (Resolve-Path $Sementes).Path } else { Join-Path $deploy '163-sementes-certificacoes.tsv' }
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

	$executorArguments = @($seeds)
	if ($Gravar) { $executorArguments += '--gravar' }

	if ($Local) {
		$ErrorActionPreference = 'Continue'
		& $java -Xmx1g '-Dfile.encoding=UTF-8' '@target\create-entities-args.txt' $executor @executorArguments 2>&1 | Where-Object { "$_" -notmatch 'Commons Logging' } | ForEach-Object { "$_" }
		$state.exitCode = $LASTEXITCODE
		return
	}

	$properties = $localProperties | ConvertFrom-Json
	$production = Get-Content 'C:\segredos\producao.json' -Raw | ConvertFrom-Json
	$productionSecret = $production.'elasticsearch.secret'
	if (-not $productionSecret) { $productionSecret = $production.elasticsearch.secret }
	if (-not $productionSecret) { throw 'C:\segredos\producao.json nao tem elasticsearch.secret' }
	$properties | Add-Member -NotePropertyName 'elasticsearch.address' -NotePropertyValue 'http://localhost:9210' -Force
	$properties | Add-Member -NotePropertyName 'elasticsearch.secret' -NotePropertyValue $productionSecret -Force
	$productionProperties = $properties | ConvertTo-Json -Depth 20 -Compress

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
