# Cadastra a habilidade COUPA (plataforma de gestao de gastos: compras, contas a pagar, fornecedores; concorrente do
# SAP Ariba) no vis_skill, pedido do usuario em 2026-12-08, pelos motores de /salvarHabilidade e
# /alterarHierarquiaDeHabilidades (executor do 163): sinonimos COUPA SOFTWARE e COUPA BSM, pai ERP (como TOTVS e ORACLEERP).
# Sem -Gravar so mostra o plano. Idempotente.
# Uso: powershell -NoProfile -ExecutionPolicy Bypass -File 164-habilidade-coupa.ps1 [-Local] [-Gravar]
param([switch]$Gravar, [switch]$Local)
$script = Join-Path $PSScriptRoot '163-certificacoes-como-habilidades.ps1'
$seeds = Join-Path $PSScriptRoot '164-sementes-coupa.tsv'
& $script -Sementes $seeds -Gravar:$Gravar -Local:$Local
exit $LASTEXITCODE
