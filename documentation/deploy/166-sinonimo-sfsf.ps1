# Acrescenta SFSF (sigla de SAP SuccessFactors, comum nas vagas de consultoria SAP) como sinonimo da habilidade
# SUCCESSFACTORS, que ja existe, pedido do usuario em 2026-12-08, pelo motor de /salvarHabilidade (executor do 163:
# habilidade existente so ganha os sinonimos que nao tinha; os pais ficam como estao).
# Sem -Gravar so mostra o plano. Idempotente.
# Uso: powershell -NoProfile -ExecutionPolicy Bypass -File 166-sinonimo-sfsf.ps1 [-Local] [-Gravar]
param([switch]$Gravar, [switch]$Local)
$script = Join-Path $PSScriptRoot '163-certificacoes-como-habilidades.ps1'
$seeds = Join-Path $PSScriptRoot '166-sementes-sinonimo-sfsf.tsv'
& $script -Sementes $seeds -Gravar:$Gravar -Local:$Local
exit $LASTEXITCODE
