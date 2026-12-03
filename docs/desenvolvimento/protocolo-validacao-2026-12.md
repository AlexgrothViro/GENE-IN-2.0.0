<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
# Protocolo de validação do Gene-In — dezembro de 2026

Protocolo novo, escrito do zero. Substitui, para fins de decisão de liberação, qualquer
protocolo anterior (`projeto-validacao-decoy-remap.md` e registros de `historico/`). Define o que
precisa ser medido para **atestar cientificamente** o Gene-In, em que ordem, com quais critérios
escritos antes de rodar, e o que cada camada autoriza afirmar.

Autor das decisões: **Alexsander e orientador(a)**. Executor: quem rodar cada camada.

## O que "atestar cientificamente" exige e o que este protocolo NÃO faz

Atestado científico de desempenho (sensibilidade, especificidade, taxa de falso candidato) exige
**dado real com verdade conhecida**, critérios fixados antes da execução e um conjunto selado usado
uma só vez. Nada disso é substituível por dado sintético.

Portanto:

- As camadas **T0 e T1** (software e in silico) rodam no contêiner de desenvolvimento e **não**
  atestam desempenho biológico. Elas atestam que o programa é determinístico, que o contrato é
  respeitado e que a **lógica de decisão** se comporta como especificado sobre verdade sintética.
- As camadas **T2 e T3** (dado real e teste confirmatório selado) são as que atestam desempenho.
  Elas dependem de amostras que não existem nesta sessão e **da sua autorização** (AGENTS.md: pedir
  antes de usar o conjunto selado). Enquanto não forem executadas, nenhuma afirmação de
  sensibilidade/especificidade em amostra real pode ser feita, e a release permanece **software de
  pesquisa para triagem de candidatos para revisão humana**.

Este documento entrega T0 e T1 executados agora; T2 e T3 ficam especificados e pendentes da sua
decisão.

## Objeto e versões

| Componente | Versão | Commit base |
|---|---|---|
| Motor | 2.1.0 | `main` (`c4da44a`) |
| Builder | 1.0.2 | `fd3436f` / `d1c61b8` |
| Desktop | 0.2.0 | motor `2.1.0+desktop.0.2.0` |

Contrato Evidence `2.0.0-alpha.2`; revisão científica `scientific_review_20261202_v1`; perfil
`open-analysis` 3.1 (2 templates). Afirmação sob teste: *o Gene-In recupera sequências virais
candidatas e as organiza para revisão humana; não atribui origem, espécie nem diagnóstico.*

## Camada T0 — verificação de software (determinismo e contrato)

**Pergunta:** o programa produz a mesma saída dos mesmos insumos, respeita o contrato Evidence e
falha de forma segura?

**Procedimento:** `make test` (motor), `make e2e` (inclui `run_dirty_sample_regression.py` e
`run_assembler_fallback_regression.py`), `test_pipeline_e2e_canonical.sh` com ferramentas reais,
ShellCheck; no Desktop `make test`, `npm test` e `verify-pipeline.py`; no Builder `pytest` com
minimap2 2.28 e MEGAHIT 1.2.9.

**Critérios (fixados antes):** todas as suítes verdes; produtos idênticos entre duas execuções da
mesma entrada; entrada inválida e disco cheio param antes de criar saída, rotulados `INPUT_INVALID`
/ `DISK_FULL`.

**O que T0 autoriza afirmar:** o software é determinístico e o contrato se mantém. Nada sobre
biologia.

## Camada T1 — benchmark in silico da lógica de decisão

**Pergunta:** com verdade conhecida mas **sintética**, a decisão do motor acerta o alvo presente e
rejeita o alvo ausente, variando divergência e comprimento do fragmento?

**Desenho:** `scripts/tests/benchmark_decisao_sintetico.py`. Banco competitivo com quatro
referências rotuladas — alvo (`TARGET_VIRUS`), hospedeiro (`HOST`), contaminante
(`KNOWN_CONTAMINANT`) e um vírus próximo não-alvo (`NEAR_NON_TARGET_VIRUS`, ~20 % divergente do
alvo). Amostras avulsas (sem controle de lote), entregues como contigs, pela rota Evidence real
(BLAST real + `classify_sample`).

Grade de **positivas** (alvo presente): divergência d ∈ {0 %, 3 %, 8 %, 15 %} × comprimento
L ∈ {120, 300, 800} pb, cada uma com fundo de hospedeiro e contaminante. Grade de **negativas
difíceis** (alvo ausente): fundo de hospedeiro + contaminante + fragmentos do vírus próximo, em
quatro sementes.

**Rótulos de verdade:** positiva = alvo presente; negativa = alvo ausente. Como são amostras
avulsas, o nível máximo possível é `REVIEW`; "sinalizado" = `CANDIDATES_FOR_REVIEW`; "não
sinalizado" = `NO_SIGNAL`.

**Critérios de aceitação (fixados antes de rodar, 03/12/2026):**

1. **Especificidade = 100 %** nas negativas difíceis: nenhuma amostra sem alvo pode sair
   `CANDIDATES_FOR_REVIEW`; todo hit no alvo nelas deve ser exploratório, cobertura principal 0 pb.
2. **Atribuição conservadora:** o vírus próximo não-alvo nunca é classificado `TARGET_SPECIFIC`.
3. **Sensibilidade em regime favorável = 100 %:** positivas com L ≥ 300 pb e d ≤ 8 % saem
   `CANDIDATES_FOR_REVIEW` com ≥ 1 locus `TARGET_SPECIFIC` e cobertura principal > 0.
4. **Regime difícil é registrado, não reprovado:** L = 120 pb e/ou d = 15 % podem não sinalizar; o
   resultado é medido e reportado, sem ser falha — é o limite de detecção in silico da lógica.

Violar 1, 2 ou 3 reprova a camada (saída ≠ 0). A matriz de confusão e o resultado por célula ficam
em `docs/desenvolvimento/historico/validacao-2026-12/t1-decisao.json`.

**O que T1 autoriza afirmar:** a lógica de decisão (competição, loci, veredito) separa alvo de
não-alvo em dado sintético, nos regimes definidos. **Não** mede recuperação pelo montador a partir
de reads reais, nem sensibilidade/especificidade biológica.

## Camada T2 — dado real com verdade conhecida (PENDENTE, exige autorização)

**Pergunta:** em amostras reais ou realistas com verdade conhecida, quais são sensibilidade,
especificidade e taxa de falso candidato, por comprimento de fragmento, carga, divergência, erro de
sequenciamento e fundo do hospedeiro?

**Insumos necessários (não disponíveis nesta sessão):** amostras reais com presença/ausência do
alvo estabelecida por método ortogonal (PCR/sequenciamento dirigido); ou mistura realista (reads
reais de hospedeiro + spike-in viral titulado). Fezes e swab reais com índice mascarado.

**Procedimento:** pipeline completo a partir de FASTQ (QC → filtro de hospedeiro → montagem →
fragmentos/resgate → BLAST → Evidence), em lote com controle negativo validado, para exercitar
`DETECTED`. Medir por estrato da grade acima.

**Critérios:** a definir e registrar **antes** de rodar, junto com você e o orientador. Métrica
primária sugerida: sensibilidade por estrato e taxa de falso candidato por amostra; carga de
revisão humana (candidatos espúrios por amostra).

**Gate:** sem T2, a release não pode afirmar desempenho em amostra real.

## Camada T3 — teste confirmatório selado (PENDENTE, exige autorização)

Conjunto selado (ADR 0057/0059), critérios aceitos por escrito antes, usado **uma única vez**,
entradas passando pelo portão. Inclui refazer a avaliação que reprovou no **G0.8** com a
configuração atual, ou definir um desenho novo antes de rodar. Comparar com ferramentas de
referência (Kraken2/Bracken, DIAMOND, FALCON2) no mesmo conjunto; no preparo, com Hostile e CZ ID.

**Gate:** só T3, aprovado por você e pelo orientador, sustenta uma afirmação de validação para o
artigo.

## Registro e rastreabilidade

Cada camada grava insumos, hashes, configuração resolvida e resultado em
`docs/desenvolvimento/historico/validacao-2026-12/`. Semente fixa em T1. Nenhum limiar científico
muda sem decisão sua (AGENTS.md).

## Veredito de liberação por camada

| Camada | Estado | Libera o quê |
|---|---|---|
| T0 | executada | software determinístico e em contrato |
| T1 | executada | lógica de decisão correta em dado sintético, nos regimes definidos |
| T2 | pendente (autorização) | desempenho em amostra real |
| T3 | pendente (autorização) | afirmação de validação para publicação científica |

**Conclusão operacional:** com T0 e T1, o Gene-In 2.1.0 pode ser liberado como **software de
pesquisa para triagem de candidatos para revisão humana**, com os limites acima declarados. Um
atestado científico de desempenho depende de T2 e T3, que dependem da sua autorização e de dado que
esta sessão não possui.
