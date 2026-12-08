# Cadastra a habilidade AZURE AI (servicos de IA da Microsoft: AI Foundry, antigo AI Studio, Cognitive Services e Azure OpenAI): pais AZURE e GENERATIVEAI (como a certificacao AI102).
# Pedido do usuario em 2026-12-08, pelos motores de /salvarHabilidade e /alterarHierarquiaDeHabilidades (executor do 163).
# Sem -Gravar so mostra o plano. Idempotente.
# Uso: powershell -NoProfile -ExecutionPolicy Bypass -File 173-habilidade-azure-ai.ps1 [-Local] [-Gravar]
param([switch]$Gravar, [switch]$Local)
$script = Join-Path $PSScriptRoot '163-certificacoes-como-habilidades.ps1'
$seeds = Join-Path $PSScriptRoot '173-sementes-azure-ai.tsv'
& $script -Sementes $seeds -Gravar:$Gravar -Local:$Local
exit $LASTEXITCODE
