# Evidências de Validação — Gene-In 2.2.0

Registro dos ensaios controlados executados no commit de referência [`70d1add`](https://github.com/AlexgrothViro/GENE-IN-2.0.0/commit/70d1add4141b2130cede41d0b45edc4cf8e9c5f0) (branch `feat/eulerian-decoy-2.2.0`) para subsidiar a revisão do PR de lançamento da versão `2.2.0` como ferramenta de **triagem exploratória**.

## Arquivos incluídos

| Artefato | Conteúdo | Parâmetros e contexto do ensaio |
|---|---|---|
| [`bench_b1_results_v2.json`](./bench_b1_results_v2.json) | Calibração empírica do portão de `HOST` (`1`, `5`, `10`, `25`, `50` e `100 Mb`) | WSL2, 16 núcleos lógicos, 21,5 GiB RAM, `bowtie2-build --threads 2`, `makeblastdb -parse_seqids`, Markov dinucleotídico baseado em `NC_000845.1` + `NC_003985.1`. Ponto operacional padrão de `50 Mb`: `33,14 s`, `215,3 MiB` RSS de pico, `136,11 MiB` finais e `193,12 MiB` de pico temporário em disco. |
| [`bench_b2_results_v2.json`](./bench_b2_results_v2.json) | Benchmark do decoy euleriano (`R = 1, 3, 5`, `seed = 20261202`, `threads = 4`) | Painel de 5 genomas RefSeq (`37.141 pb`), `750` queries principais (`500` virais 0–15% div + `250` negativas) e `150` queries de isolados reais (`LC898750.1`, `LC900404.1`) contra `NC_003985.1`, sob `coverage_scope = "original_hit_queries_unambiguous_clusters"`. |
| [`bench_b3_results_v2.json`](./bench_b3_results_v2.json) | Experimento fatorial desacoplado (`00`, `10`, `01`, `11` sem decoy e `11_decoy` com `R=3`) | Painel `painel_suino_benchmark_v1` (`13` sequências, `77.538 pb`, 5 categorias), `.tar.gz` offline de `0,46 MiB`, montador `velvet`, `--threads 2`, `--evidence-v2`, 4 cenários (`S1` positivo divergente; `S2` vírus próximos; `S3` PhiX/quimera TruSeq; `S4` controle negativo puro). |
| [`s4_forensic_summary.json`](./s4_forensic_summary.json) | Rastreio forense quantitativo do controle negativo `S4` nos modos `00`, `01` e `10` | `280` pares (`560` reads de `100 pb`). Confirma que `41.445` micro-HSPs (`mediana = 7 pb`, `máx = 31 pb`, `0` HSPs >= `50 pb`) somaram `query_spans >= 50 pb` em `build_loci.py` formando dois loci `ELIGIBLE` (`7.108` e `7.109 pb`), com `0` templates únicos e `0%` `breadth_1x` no remapeamento (`01`) e `1.120/1.120` `NON_TARGET_BEST` com painel competitivo (`10`). |
| [`verify_220_e2e_results.json`](./verify_220_e2e_results.json) | Verificação ponta a ponta dos fluxos da 2.2.0 | Importação offline de `.tar.gz` com remapeamento (`120` templates únicos, `breadth_1x = 1.0`), bloqueio de pareamento incompatível (`validate_managed_panel_pair`) e reavaliação (*replay*) `R=1 → R=3` usando `eulerian_decoy_input.fa` / `candidate_sequences.fa` e `eulerian_decoy_reference.fa` preservados após alteração do FASTA original no disco. |

## Escopo e ressalvas científicas

- Resultados obtidos em coortes controladas e genomas de referência; não substituem validação clínica independente em amostras reais de campo ou laboratório úmido.
- O decoy euleriano atua estritamente como alerta analítico auxiliar paralelo (`verdict_modified = false`).
- Razão de cobertura `10×` no cenário `S1` e observações como `bitscore < 30` são puramente descritivas/exploratórias deste ensaio e não constituem critérios validados.
- A correção na origem em `scripts/evidence/build_loci.py` (arquivo `PINNED`) para não agregar micro-HSPs desconexos permanece para mudança versionada posterior, com `S4` como controle negativo e casos positivos como regressão.
