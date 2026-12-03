<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
# Execução do protocolo de validação — T0 e T1 (03/12/2026)

Contêiner Linux de desenvolvimento, minimap2 2.28, MEGAHIT 1.2.9, BLAST+ 2.12.0, SPAdes 3.15.5,
fastp. Motor `main` (2.1.0), Builder `main` (1.0.2), Desktop `main` (0.2.0). Protocolo:
`protocolo-validacao-2026-12.md`.

## T0 — software e contrato

| Repositório | Verificação | Resultado |
|---|---|---|
| Motor | `make test` | verde |
| Motor | `make e2e` (software E2E 4/4, amostra suja, fallback) | verde |
| Motor | `test_pipeline_e2e_canonical.sh` | 9/9 PASS |
| Motor | ShellCheck `--severity=warning` | limpo |
| Builder | `pytest` (minimap2 2.28, MEGAHIT 1.2.9) | 179 passed, 2 skipped |
| Desktop | `make test` | verde |
| Desktop | `npm test` | 48 passed, 0 fail |
| Desktop | ShellCheck `--severity=warning` | limpo |
| Desktop | `verify-pipeline.py` | positiva `CANDIDATES_FOR_REVIEW`, negativa `NO_EVIDENCE_RECOVERED` |
| Desktop | `make e2e` (software E2E, amostra suja, fallback) | verde |

## T1 — benchmark in silico da lógica de decisão

`scripts/tests/benchmark_decisao_sintetico.py`, semente 20261203. Detalhe por célula em
`t1-decisao.json`.

| Métrica | Valor |
|---|---|
| Matriz (nível de amostra) | TP=12, FN=0, TN=4, FP=0 |
| Sensibilidade, regime favorável (L ≥ 300 pb, d ≤ 8 %) | 1,0 |
| Sensibilidade, todas as positivas (inclui regime difícil) | 1,0 |
| Especificidade, negativas difíceis | 1,0 |
| Vírus próximo não-alvo classificado `TARGET_SPECIFIC` | nunca |
| Critérios C1, C2, C3 | satisfeitos |

**Leitura:** a sensibilidade 1,0 até em L = 120 pb e d = 15 % confirma que `REVIEW` é um piso
**permissivo** por desenho. Isto é comportamento correto da lógica sobre verdade sintética — não é
medida de especificidade biológica. A taxa de falso candidato com fundo real (hospedeiro,
microbioma) só é medida em T2.

## T2 e T3 — não executadas

Dependem de dado real com verdade conhecida e da autorização de Alexsander e orientador(a)
(AGENTS.md). Não há amostra real nesta sessão. Enquanto T2/T3 não rodarem, nenhuma afirmação de
sensibilidade/especificidade em amostra real é sustentada.

## Veredito

T0 e T1 aprovados. O Gene-In 2.1.0 (com Builder 1.0.2 e Desktop 0.2.0) está apto à liberação como
**software de pesquisa para triagem de candidatos para revisão humana**, com os limites declarados.
Atestado de desempenho científico permanece pendente de T2 e T3.
