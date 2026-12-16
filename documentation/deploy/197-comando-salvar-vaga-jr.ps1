# Comando /salvarVagaJr (saveJuniorJobPosting) do bot de suporte (pedido do usuario em 2026-12-16): o loop do /salvarVaga
# cujas vagas sao gravadas com seniority [estag, junior]; o /salvarVaga passa a gravar [pleno, senior, especialista] (a
# explicacao dele muda). O codigo vai pelos consumidores; este script leva as sementes do bot de VisEntityJobPosting que
# mudaram: o comando saveJuniorJobPosting, o nome salvarVagaJr, os 4 passos (saveJuniorJobPosting, saveJuniorJobPostingText
# e as 2 copias das confirmacoes do /salvarRh), as mensagens de fim e as explicacoes, e a explicacao nova do /salvarVaga.
# O DumpBotConfigurationSeeds.java gera do codigo as sementes de configuracao de VisEntityJobPosting
# (197-sementes-salvar-vaga-jr.jsonl); o .py compara cada uma com o destino e grava so o que difere.
# Ordem: 03-criar-filas.ps1 (fila nova JbBusinessRunBotCommand~support~saveJuniorJobPosting), deploy dos consumidores,
# este script com -Gravar, reiniciar o PM2 (o motor do bot le os passos ao iniciar). Sem -Gravar so mostra o que mudaria.
# Idempotente.
# Uso: powershell -NoProfile -ExecutionPolicy Bypass -File 197-comando-salvar-vaga-jr.ps1 [-Local] [-Gravar]
param([switch]$Gravar, [switch]$Local)
$ErrorActionPreference = 'Stop'
$deploy = $PSScriptRoot
$workspace = (Resolve-Path (Join-Path $deploy '..\..')).Path
$tests = Join-Path $workspace 'ccp_rest-api-tests_jobsnow'
$java = 'C:\Program Files\Java\jdk-17\bin\java.exe'
$dumper = Join-Path $workspace 'documentation\roteiros-de-teste\automacao\DumpBotConfigurationSeeds.java'
$seeds = Join-Path $deploy '197-sementes-salvar-vaga-jr.jsonl'
$applier = Join-Path $deploy '197-comando-salvar-vaga-jr.py'
Push-Location $tests
try {
	$ErrorActionPreference = 'Continue'
	& cmd /c "mvn -o -q test-compile dependency:build-classpath -Dmdep.outputFile=target\create-entities-cp.txt -Dmdep.includeScope=test"
	if ($LASTEXITCODE -ne 0) { throw 'falha na compilacao do Maven' }
	$ErrorActionPreference = 'Stop'
	$classpath = (Get-Content -Raw 'target\create-entities-cp.txt').Trim() -replace '\\', '/'
	Set-Content -Encoding ascii 'target\create-entities-args.txt' ('-cp "target/test-classes;target/classes;' + $classpath + '"')
	$ErrorActionPreference = 'Continue'
	& $java '-Dfile.encoding=UTF-8' '@target\create-entities-args.txt' $dumper $seeds 'com.vis.entities.VisEntityJobPosting' 2>&1 | Where-Object { "$_" -notmatch 'Commons Logging' } | ForEach-Object { "$_" }
	if ($LASTEXITCODE -ne 0) { throw 'falha ao gerar as sementes' }
} finally {
	Pop-Location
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
