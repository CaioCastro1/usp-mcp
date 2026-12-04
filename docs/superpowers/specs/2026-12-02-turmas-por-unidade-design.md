# `turmas` por curso em qualquer unidade da USP — design (etapa A)

> Pequena mudança, em cima da PR da `turmas` (branch `claude/jupiter-grade-assembly-5533be`).
> O `SPEC1.md` continua sendo a autoridade; esta nota só registra o que foi decidido.

## Intenção

Hoje `turmas(curso="elétrica telecom", semestres=[7, 8])` só entende cursos da Poli:
a lista de cursos que a resolução lê tem o código da unidade fixo em 3
(`CODCG_POLI`). Quem estuda em outra unidade (IME, ICMC, FFLCH, EACH…) tem de
descobrir e digitar as siglas do ano à mão. A busca **por sigla** já funciona em
qualquer unidade, e `disciplina` e `requisitos` também; só o atalho por curso fica
preso à Poli. A etapa A tira essa prisão e diz, na própria ferramenta, quais
unidades existem.

## Objetivos

- `turmas(curso=…, semestres=…, unidade=…)` resolve o curso na unidade pedida.
- Sem `unidade`, tudo se comporta como hoje (Poli). Nenhuma chamada existente muda.
- A pessoa descobre o universo de unidades pela própria ferramenta, sem conhecer
  códigos de antemão.
- Erro legível quando a unidade ou o curso não casam, com a lista do que existe
  (Invariante 6).

## Não objetivos

- **Busca de curso sem dizer a unidade, em toda a USP** (etapa B). Exigiria olhar 47
  unidades × 2 listas, ~94 requisições na primeira pergunta; fica para depois de
  ver a A funcionando.
- **Módulos fora da Poli.** Só a Poli tem módulo (varredura de 26/10, §9); a
  `modulos` continua Poli-only e diz isso.
- Modo "liste os currículos desta unidade". O erro de curso que não casou já traz
  os da unidade (até 20, "… e mais N"); um modo próprio é decisão de depois.

## Anti-objetivos

- Adivinhar a unidade. Ambiguidade vira lista de candidatos, nunca escolha.
- Ler as 47 unidades numa chamada só (Invariante 5).
- Uma consulta DWR nova: a allowlist não cresce.

## Restrições

- A lista de unidades vem de `pubListarColegiado`, **já na allowlist** (47 unidades:
  `codclg` e nome com a sigla entre parênteses). `cliente.listar_colegiados()` já a
  lê e tem cache.
- O código da unidade entra na URL de `jupCursoLista`. Só entra se estiver na lista
  de unidades: um valor livre ali é parâmetro de URL arbitrário. A chave do cache
  passa a incluir a unidade.
- Orçamento de tokens do `tools/list`: a descrição de `turmas` não pode crescer
  além do teto dos testes de custo.
- A saída continua sem dado pessoal; as páginas lidas são públicas.

## Abordagens consideradas

- **A. Parâmetro `unidade`, padrão Poli** (escolhida). Sem requisição nova no caso
  atual; uma lista de cursos (2 páginas) por unidade consultada, com cache.
- **B. Índice de todas as unidades**, busca por nome em toda a USP. Agnóstico de
  verdade, mas ~94 requisições na primeira pergunta.
- **C. A e B juntos**: `unidade` lê só ela; sem `unidade`, procura no índice.
  Recomendada pelo desenho completo; decidido entregar A primeiro e ver.

## Como funciona

- `unidade` (texto, opcional) aceita a sigla (`IME`), o código (`45`) ou um pedaço
  do nome (`matemática`). Usa a mesma normalização do `casa` (sem acento nem caixa).
  Uma unidade casa → segue. Várias → erro com as candidatas. Nenhuma → erro com a
  lista de todas.
- `unidade="listar"` devolve o universo: uma linha por unidade, sigla, código e
  nome. É assim que a pessoa descobre os valores possíveis.
- `unidade` junto com `siglas` é erro claro ("a unidade só vale com curso"), como
  hoje `semestres` sem `curso`. Pela sigla, a unidade não importa.
- A lista de cursos passa a ser pedida por `(unidade, tipo)`; `modulos` e o índice
  continuam pedindo a Poli explicitamente.
- As mensagens deixam de dizer "da Poli" e dizem a sigla da unidade lida.

## Verificações feitas antes de escrever código (03/12/2026)

1. **O `codclg` do colegiado é o `codcg` da página de cursos:** confere para EP (3),
   IME (45) e ICMC (55). O colegiado tem 47 unidades.
2. **A lista de cursos de outra unidade não era lida sem mudança.** A lista de ingresso
   do IME tem linhas de duas células, e o leitor exigia três: zero cursos, sem erro.
   O mínimo passou a duas; a lista da Poli segue igual.
3. **A grade do IME tem o mesmo formato** (`coddis`, `numsemidl`, `tipobg` O/L/C).
   Achado novo, fora do que esta nota previa: o 7º semestre do 45052/0 tem 42
   disciplinas, quase todas optativas eletivas com semestre ideal, e o teto de 30 do
   modo curso recusa. A etapa A entrega assim, com o erro dizendo o número; o que fazer
   com o teto fica para depois de ver a A em uso (ver o §9 de 03/12).

## Testes

- Contrato, offline: resolver por unidade com a fixture de outra unidade (IME, página
  pública); padrão continua Poli; unidade desconhecida lista o universo;
  `listar`; `unidade` com `siglas`; código fora da lista é negado antes da URL.
- Teto de tokens do `tools/list` e do texto da descrição.
- `live` atrás de `USP_MCP_LIVE=1`: um curso do IME de ponta a ponta.

## Fora desta nota

README, entrada no §9 do `SPEC1.md` e a versão do pacote entram junto com a
implementação, não aqui.
