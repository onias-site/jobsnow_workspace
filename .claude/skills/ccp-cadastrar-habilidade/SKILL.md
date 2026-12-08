---
name: ccp-cadastrar-habilidade
description: Cadastra um termo como habilidade (vis_skill) em produção e no local, pelos motores de /salvarHabilidade e /alterarHierarquiaDeHabilidades do bot de suporte - confere se já existe, explica o termo, escolhe sinônimos e o pai pelos precedentes de produção, cria o script de deploy numerado, simula, grava, reconfere e faz o commit. Uso - /ccp-cadastrar-habilidade <termo>. Use também sem o comando, quando o usuário pedir para cadastrar, criar, adicionar, incluir ou salvar um termo como habilidade ou skill (ex. "cadastre a habilidade Mendix", "cria a skill Sophis", "adiciona Coupa nas habilidades", "pode cadastrar", "sim, cadastre" depois de uma oferta). Não use só porque o usuário perguntou o que é um termo ou se ele existe como skill - nesse caso responda e ofereça o cadastro.
---

# Cadastrar um termo como habilidade

Repete o processo feito com o COUPA em 2026-12-08 (script 164). Parâmetro único: o **termo**, tudo o que vier depois
do comando (pode ter espaços, ex. `SAP ARIBA`). Sem termo, mostre o uso em uma linha e não rode nada.

Pedir a skill, ou pedir o cadastro com outras palavras (ela é contextual desde 2026-12-08), já é a autorização para
gravar em produção: não pergunte de novo. Só pare antes de gravar nos casos de parada descritos abaixo. Nunca cadastre
por iniciativa própria: uma pergunta ("o que é X?", "temos X como skill?") pede resposta e oferta, não cadastro.

Vários termos no mesmo pedido: um script por termo, cada um com o seu número, na ordem do pedido.

Pedido de sinônimo para uma habilidade que já existe (ex. "acrescente SFSF como sinônimo"): mesmo processo, com o
script `<N>-sinonimo-<slug>.ps1`, o `.tsv` com a habilidade existente, só o sinônimo novo e a coluna de pais vazia
(modelo: script 166). O passo 1 então confirma que a habilidade existe e que o sinônimo ainda não é conhecido.

Scripts PowerShell: timeout de 600000 ms. Arquivos com acento: crie com a ferramenta Write, nunca pelo Bash.

## Passos

1. **Já existe?** Rode:
   ```powershell
   powershell -NoProfile -ExecutionPolicy Bypass -File C:\eclipse-workspaces\ccp\.claude\skills\ccp-cadastrar-habilidade\scripts\buscar-em-producao.ps1 -Etapa termo -Termo "<termo>"
   ```
   O script procura o termo, como parte do texto, em todos os índices `vis_skill*`.
   - **Parada:** o termo já é a `skill` ou um `synonym` de um registro do `vis_skill`. Mostre o registro numa grade
     (skill, sinônimos, pais) e não grave nada.
   - **Parada:** ele está pendente em `vis_skill_pending` ou `vis_skill_fix_hierarchy_*`. Isso é sugestão de um
     usuário: avise e não grave.
   - Os achados em que o termo só aparece como parte de outra habilidade (ex. `SAP ARIBA CERTIFICATION` para `ARIBA`)
     não impedem o cadastro. Eles entram na escolha do pai, no passo 3.
2. **O que é.** Explique o termo em poucas linhas: o que faz, os concorrentes e em que vagas aparece. Se não tiver
   certeza, faça uma busca na web (modo standard).
   - **Parada:** o termo é ambíguo ou não é uma tecnologia, ferramenta ou certificação (ex. uma palavra comum do
     português, que casaria com qualquer texto de vaga). Explique e não grave.
3. **Pai.** Monte uma lista de palavras com os concorrentes e produtos parecidos, as categorias prováveis (ERP, CRM,
   CLOUD, ITSM, LOWCODE...) e as palavras do domínio, em inglês e em português. Rode:
   ```powershell
   powershell -NoProfile -ExecutionPolicy Bypass -File C:\eclipse-workspaces\ccp\.claude\skills\ccp-cadastrar-habilidade\scripts\buscar-em-producao.ps1 -Etapa pais -Palavras "<p1>,<p2>,..."
   ```
   - **Precedente:** escolha o pai direto que os parecidos já usam. Exemplo: COUPA ficou sob ERP, como TOTVS e
     ORACLEERP. O ARIBA fica sob SAP, que não serve ao COUPA.
   - **Só pais que existem:** o pai precisa existir no `vis_skill`, senão o executor recusa a linha. Não crie pais
     novos.
   - **Ancestrais:** escreva só o pai direto. O executor grava junto os ancestrais dele.
   - **Sem pai:** se nenhum serve, deixe a coluna de pais vazia e diga isso na resposta.
4. **Sinônimos.** Seja conservador:
   - **O que entra:** os nomes alternativos do mesmo produto (nome da empresa + produto, nome antigo, sigla oficial).
   - **O que fica de fora:** palavras genéricas do domínio (PROCUREMENT, P2P, CRM...), que fariam currículos sem a
     ferramenta serem reconhecidos como se a tivessem.
   - **Formato:** de 2 a 50 caracteres, sem `+` nem pontuação que o stripAccents apague.
   - **Nenhum:** se não houver sinônimo bom, deixe a coluna vazia.
5. **Script de deploy.**
   - **Número:** N = o maior prefixo numérico em `documentation/deploy` + 1. Slug = o termo em minúsculas, com cada
     sequência de caracteres fora de `a-z0-9` trocada por `-`.
   - **Sementes:** com a ferramenta Write, crie `documentation/deploy/<N>-sementes-<slug>.tsv` com duas linhas,
     separadas por TAB:
     ```
     skill	synonyms	parents
     <TERMO EM MAIÚSCULAS>	<SINÔNIMO 1>, <SINÔNIMO 2>	<PAI>
     ```
   - **Script:** crie `documentation/deploy/<N>-habilidade-<slug>.ps1`, **só ASCII** (o PowerShell 5 lê sem BOM como
     ANSI), no molde do `164-habilidade-coupa.ps1`:
     ```powershell
     # Cadastra a habilidade <TERMO> (<o que e, em uma linha>) no vis_skill, pedido do usuario em <aaaa-mm-dd>, pelos
     # motores de /salvarHabilidade e /alterarHierarquiaDeHabilidades (executor do 163): sinonimos <...>, pai <PAI>
     # (como <precedentes>).
     # Sem -Gravar so mostra o plano. Idempotente.
     # Uso: powershell -NoProfile -ExecutionPolicy Bypass -File <N>-habilidade-<slug>.ps1 [-Local] [-Gravar]
     param([switch]$Gravar, [switch]$Local)
     $script = Join-Path $PSScriptRoot '163-certificacoes-como-habilidades.ps1'
     $seeds = Join-Path $PSScriptRoot '<N>-sementes-<slug>.tsv'
     & $script -Sementes $seeds -Gravar:$Gravar -Local:$Local
     exit $LASTEXITCODE
     ```
6. **Simular em produção.** Rode o script sem parâmetros. Espere a linha `FALTA: <TERMO> (nova) sinonimos+[...] pais+[...]`
   e `linhas recusadas 0`.
   - **Sinônimo recusado:** tire-o do `.tsv` e simule de novo.
   - **Linha recusada** (já é sinônimo de outra habilidade, ou pai sem registro): pare e explique.
7. **Gravar.** Rode com `-Gravar` (produção) e depois com `-Local -Gravar` (ES local, porta 9200). A saída deve ter
   `gravada:` e `falhas 0`. Se o local estiver fora do ar, siga em frente e diga isso na resposta: a restauração das
   05:30 traz o registro de produção.
8. **Reconferir.** Rode o script sem parâmetros de novo: produção tem de responder `ja aplicada: <TERMO>`.
9. **Commit** no repositório raiz, só com os dois arquivos novos. A mensagem, em português, segue o modelo:
   `script <N> cadastra a habilidade <TERMO> (sinonimos ..., pai ...) pelos motores do /salvarHabilidade e do /alterarHierarquiaDeHabilidades`,
   com a linha de co-autoria. O push fica com o usuário.

## Resposta

1. O que é o termo, em 2 a 4 linhas.
2. Uma grade (skill `ccp-exibir-em-tabela`) com #, Habilidade, Sinônimos, Pai e Onde (produção e local).
3. Por que esse pai: os precedentes, numa grade com # e "Pais em produção".
4. O script, o commit e o aviso de que o cache das APIs guarda as habilidades por até 1 hora.
