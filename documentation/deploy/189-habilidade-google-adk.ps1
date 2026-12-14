# Cadastra a habilidade GOOGLE ADK (Agent Development Kit, framework do Google para agentes de IA) no vis_skill, pedido
# do usuario em 2026-12-14, pelos motores de /salvarHabilidade e /alterarHierarquiaDeHabilidades (executor do 163):
# sinonimos AGENT DEVELOPMENT KIT, GOOGLE AGENT DEVELOPMENT KIT (ADK sozinho fica de fora: Android ADK, Windows ADK),
# pai LLM (como LANGGRAPH e AUTOGEN).
# Sem -Gravar so mostra o plano. Idempotente.
# Uso: powershell -NoProfile -ExecutionPolicy Bypass -File 189-habilidade-google-adk.ps1 [-Local] [-Gravar]
param([switch]$Gravar, [switch]$Local)
$script = Join-Path $PSScriptRoot '163-certificacoes-como-habilidades.ps1'
$seeds = Join-Path $PSScriptRoot '189-sementes-google-adk.tsv'
& $script -Sementes $seeds -Gravar:$Gravar -Local:$Local
exit $LASTEXITCODE
