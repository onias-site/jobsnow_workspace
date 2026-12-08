# Cadastra a habilidade MENDIX (plataforma low-code da Siemens para aplicacoes corporativas web e mobile) no vis_skill,
# pedido do usuario em 2026-12-08, pelos motores de /salvarHabilidade e /alterarHierarquiaDeHabilidades (executor do
# 163): sinonimos MENDIX STUDIO PRO e MENDIX STUDIO, pai LOWCODE (como APPIAN e SERVICENOW).
# Sem -Gravar so mostra o plano. Idempotente.
# Uso: powershell -NoProfile -ExecutionPolicy Bypass -File 165-habilidade-mendix.ps1 [-Local] [-Gravar]
param([switch]$Gravar, [switch]$Local)
$script = Join-Path $PSScriptRoot '163-certificacoes-como-habilidades.ps1'
$seeds = Join-Path $PSScriptRoot '165-sementes-mendix.tsv'
& $script -Sementes $seeds -Gravar:$Gravar -Local:$Local
exit $LASTEXITCODE
