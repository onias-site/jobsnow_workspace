# Vagas postadas pelos usuarios e denuncia de vaga falsa (pedido do usuario em 2026-12-10). O codigo (vis, vis_rest) vai
# pelos consumidores, pela API vis e pelo front; este script prepara o destino:
#   1. cria os indices vis_job_posting_locked (VisEntityJobPostingLocked: quem fica um mes sem postar ou sem denunciar,
#      descartavel mensal) e vis_job_posting_report (VisEntityJobPostingReport: as denuncias, assincrona, abre o chamado);
#   2. acrescenta ao mapeamento de vis_job_posting o campo posterEmail (o SHA-1 de quem postou a vaga pela tela);
#   3. grava as sementes de VisEntityJobPostingReport que diferem do destino: o template e os parametros do chamado ao
#      operador e o comando /verificarDenunciaDeVagaFalsa (/verifyFakeJobPostingReport) com seus passos e textos.
# O DumpBotConfigurationSeeds.java gera do codigo as sementes (185-sementes-denuncia-de-vaga.jsonl); o .py faz o resto.
# Ordem: ANTES do deploy dos consumidores, da API vis e do front (a fila nova vem do 03-criar-filas.ps1, com a linha de
# VisEntityJobPostingReport no topicos.tsv). O motor do bot le os passos ao iniciar: reiniciar os consumidores do PM2
# depois. Sem -Gravar so mostra o que mudaria. Idempotente.
# Uso: powershell -NoProfile -ExecutionPolicy Bypass -File 185-denuncia-de-vaga-falsa.ps1 [-Local] [-Gravar]
param([switch]$Gravar, [switch]$Local)
$ErrorActionPreference = 'Stop'
$deploy = $PSScriptRoot
$workspace = (Resolve-Path (Join-Path $deploy '..\..')).Path
$tests = Join-Path $workspace 'ccp_rest-api-tests_jobsnow'
$java = 'C:\Program Files\Java\jdk-17\bin\java.exe'
$dumper = Join-Path $workspace 'documentation\roteiros-de-teste\automacao\DumpBotConfigurationSeeds.java'
$seeds = Join-Path $deploy '185-sementes-denuncia-de-vaga.jsonl'
$applier = Join-Path $deploy '185-denuncia-de-vaga-falsa.py'
Push-Location $tests
try {
	$ErrorActionPreference = 'Continue'
	& cmd /c "mvn -o -q test-compile dependency:build-classpath -Dmdep.outputFile=target\create-entities-cp.txt -Dmdep.includeScope=test"
	if ($LASTEXITCODE -ne 0) { throw 'falha na compilacao do Maven' }
	$ErrorActionPreference = 'Stop'
	$classpath = (Get-Content -Raw 'target\create-entities-cp.txt').Trim() -replace '\\', '/'
	Set-Content -Encoding ascii 'target\create-entities-args.txt' ('-cp "target/test-classes;target/classes;' + $classpath + '"')
	$ErrorActionPreference = 'Continue'
	& $java '-Dfile.encoding=UTF-8' '@target\create-entities-args.txt' $dumper $seeds 'com.vis.entities.VisEntityJobPostingReport' 2>&1 | Where-Object { "$_" -notmatch 'Commons Logging' } | ForEach-Object { "$_" }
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
