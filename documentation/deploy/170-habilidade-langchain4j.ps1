# Cadastra a habilidade LANGCHAIN4J (versao Java do LangChain, biblioteca propria): sinonimos LANGCHAIN 4J e LANGCHAIN FOR JAVA, pais LLM e JAVA (como LLMPYTHON sob LLM e PYTHON).
# Pedido do usuario em 2026-12-08, pelos motores de /salvarHabilidade e /alterarHierarquiaDeHabilidades (executor do 163).
# Sem -Gravar so mostra o plano. Idempotente.
# Uso: powershell -NoProfile -ExecutionPolicy Bypass -File 170-habilidade-langchain4j.ps1 [-Local] [-Gravar]
param([switch]$Gravar, [switch]$Local)
$script = Join-Path $PSScriptRoot '163-certificacoes-como-habilidades.ps1'
$seeds = Join-Path $PSScriptRoot '170-sementes-langchain4j.tsv'
& $script -Sementes $seeds -Gravar:$Gravar -Local:$Local
exit $LASTEXITCODE
