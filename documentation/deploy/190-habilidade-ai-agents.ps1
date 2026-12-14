# Cadastra a habilidade AI AGENTS (construcao de agentes de IA sobre LLMs) no vis_skill, pedido do usuario em
# 2026-12-14, pelos motores de /salvarHabilidade e /alterarHierarquiaDeHabilidades (executor do 163): sinonimos
# AI AGENT, AGENTIC AI, AGENTES DE IA, AGENTE DE IA, IA AGENTICA (AGENTES AUTONOMOS fica de fora: agente autonomo de
# investimentos), pai LLM (como RAG e PROMPT ENGINEERING).
# Sem -Gravar so mostra o plano. Idempotente.
# Uso: powershell -NoProfile -ExecutionPolicy Bypass -File 190-habilidade-ai-agents.ps1 [-Local] [-Gravar]
param([switch]$Gravar, [switch]$Local)
$script = Join-Path $PSScriptRoot '163-certificacoes-como-habilidades.ps1'
$seeds = Join-Path $PSScriptRoot '190-sementes-ai-agents.tsv'
& $script -Sementes $seeds -Gravar:$Gravar -Local:$Local
exit $LASTEXITCODE
