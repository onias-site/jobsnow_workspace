# Cadastra a habilidade PROMPT ENGINEERING (escrita e avaliacao de prompts para LLMs): sinonimos ENGENHARIA DE PROMPTS, ENGENHARIA DE PROMPT e PROMPT ENGINEER, pai LLM (como COPILOT e LANGCHAIN).
# Pedido do usuario em 2026-12-08, pelos motores de /salvarHabilidade e /alterarHierarquiaDeHabilidades (executor do 163).
# Sem -Gravar so mostra o plano. Idempotente.
# Uso: powershell -NoProfile -ExecutionPolicy Bypass -File 171-habilidade-prompt-engineering.ps1 [-Local] [-Gravar]
param([switch]$Gravar, [switch]$Local)
$script = Join-Path $PSScriptRoot '163-certificacoes-como-habilidades.ps1'
$seeds = Join-Path $PSScriptRoot '171-sementes-prompt-engineering.tsv'
& $script -Sementes $seeds -Gravar:$Gravar -Local:$Local
exit $LASTEXITCODE
