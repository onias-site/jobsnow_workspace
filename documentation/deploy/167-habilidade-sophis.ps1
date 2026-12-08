# Cadastra a habilidade SOPHIS (sistema de front a back office e risco de mercado de capitais da Finastra, hoje Fusion
# Invest) no vis_skill, pedido do usuario em 2026-12-08, pelos motores de /salvarHabilidade e
# /alterarHierarquiaDeHabilidades (executor do 163): sinonimos SOPHIS RISQUE, SOPHIS VALUE, MISYS SOPHIS, FUSION SOPHIS,
# FUSION INVEST e FINASTRA FUSION INVEST, sem pai (producao nao tem habilidade de mercado de capitais, trading ou risco).
# Sem -Gravar so mostra o plano. Idempotente.
# Uso: powershell -NoProfile -ExecutionPolicy Bypass -File 167-habilidade-sophis.ps1 [-Local] [-Gravar]
param([switch]$Gravar, [switch]$Local)
$script = Join-Path $PSScriptRoot '163-certificacoes-como-habilidades.ps1'
$seeds = Join-Path $PSScriptRoot '167-sementes-sophis.tsv'
& $script -Sementes $seeds -Gravar:$Gravar -Local:$Local
exit $LASTEXITCODE
