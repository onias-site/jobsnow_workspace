# Cadastra a habilidade EMBEDDINGS (vetores de texto para busca semantica e RAG): sinonimos EMBEDDING e VECTOR EMBEDDINGS, pai NLP (ancestral MACHINELEARNING); nao fica sob VETORIALDB nem LLM, que nao sao pre-requisito.
# Pedido do usuario em 2026-12-08, pelos motores de /salvarHabilidade e /alterarHierarquiaDeHabilidades (executor do 163).
# Sem -Gravar so mostra o plano. Idempotente.
# Uso: powershell -NoProfile -ExecutionPolicy Bypass -File 172-habilidade-embeddings.ps1 [-Local] [-Gravar]
param([switch]$Gravar, [switch]$Local)
$script = Join-Path $PSScriptRoot '163-certificacoes-como-habilidades.ps1'
$seeds = Join-Path $PSScriptRoot '172-sementes-embeddings.tsv'
& $script -Sementes $seeds -Gravar:$Gravar -Local:$Local
exit $LASTEXITCODE
