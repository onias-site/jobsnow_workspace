# Cadastra a habilidade SPRING AI (framework do Spring para LLM, RAG e bancos vetoriais): sinonimos SPRINGAI e SPRING-AI, pais SPRING e LLM (como SPRING KAFKA sob SPRING e KAFKA).
# Pedido do usuario em 2026-12-08, pelos motores de /salvarHabilidade e /alterarHierarquiaDeHabilidades (executor do 163).
# Sem -Gravar so mostra o plano. Idempotente.
# Uso: powershell -NoProfile -ExecutionPolicy Bypass -File 169-habilidade-spring-ai.ps1 [-Local] [-Gravar]
param([switch]$Gravar, [switch]$Local)
$script = Join-Path $PSScriptRoot '163-certificacoes-como-habilidades.ps1'
$seeds = Join-Path $PSScriptRoot '169-sementes-spring-ai.tsv'
& $script -Sementes $seeds -Gravar:$Gravar -Local:$Local
exit $LASTEXITCODE
