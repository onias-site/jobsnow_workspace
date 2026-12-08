# Cadastra a habilidade BEDROCK (Amazon Bedrock, o servico gerenciado de IA generativa da AWS: modelos por API, RAG,
# agentes e guardrails) no vis_skill, pedido do usuario em 2026-12-08, pelos motores de /salvarHabilidade e
# /alterarHierarquiaDeHabilidades (executor do 163): sinonimos AMAZON BEDROCK e AWS BEDROCK, pais GENERATIVEAI e AWS
# (como SAGEMAKER sob AWS e LLM sob GENERATIVEAI; os ancestrais MACHINELEARNING e CLOUD vem junto).
# Sem -Gravar so mostra o plano. Idempotente.
# Uso: powershell -NoProfile -ExecutionPolicy Bypass -File 168-habilidade-bedrock.ps1 [-Local] [-Gravar]
param([switch]$Gravar, [switch]$Local)
$script = Join-Path $PSScriptRoot '163-certificacoes-como-habilidades.ps1'
$seeds = Join-Path $PSScriptRoot '168-sementes-bedrock.tsv'
& $script -Sementes $seeds -Gravar:$Gravar -Local:$Local
exit $LASTEXITCODE
