# Cadastra a habilidade MODEL CONTEXT PROTOCOL (protocolo aberto da Anthropic que liga LLMs e agentes a ferramentas e
# dados) no vis_skill, pedido do usuario em 2026-12-14, pelos motores de /salvarHabilidade e
# /alterarHierarquiaDeHabilidades (executor do 163): sinonimos MCP SERVER, MCP SERVERS, MCP PROTOCOL (MCP sozinho fica
# de fora: e tambem a sigla do Microsoft Certified Professional), pai LLM (como LANGGRAPH, AUTOGEN e RAG).
# Sem -Gravar so mostra o plano. Idempotente.
# Uso: powershell -NoProfile -ExecutionPolicy Bypass -File 188-habilidade-model-context-protocol.ps1 [-Local] [-Gravar]
param([switch]$Gravar, [switch]$Local)
$script = Join-Path $PSScriptRoot '163-certificacoes-como-habilidades.ps1'
$seeds = Join-Path $PSScriptRoot '188-sementes-model-context-protocol.tsv'
& $script -Sementes $seeds -Gravar:$Gravar -Local:$Local
exit $LASTEXITCODE
