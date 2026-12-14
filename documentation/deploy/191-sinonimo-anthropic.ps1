# Acrescenta ANTHROPIC (a empresa do Claude, nome das vagas que pedem a API da Anthropic) como sinonimo da habilidade
# CLAUDE, que ja existe, pedido do usuario em 2026-12-14, pelo motor de /salvarHabilidade (executor do 163:
# habilidade existente so ganha os sinonimos que nao tinha; os pais ficam como estao).
# Sem -Gravar so mostra o plano. Idempotente.
# Uso: powershell -NoProfile -ExecutionPolicy Bypass -File 191-sinonimo-anthropic.ps1 [-Local] [-Gravar]
param([switch]$Gravar, [switch]$Local)
$script = Join-Path $PSScriptRoot '163-certificacoes-como-habilidades.ps1'
$seeds = Join-Path $PSScriptRoot '191-sementes-sinonimo-anthropic.tsv'
& $script -Sementes $seeds -Gravar:$Gravar -Local:$Local
exit $LASTEXITCODE
