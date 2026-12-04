# Histórico de entregas

## Em desenvolvimento (2.2.0 — Marcos 2 e 3: Decoy Euleriano, Painéis Competitivos e Remapeamento 1-clique)

- **Reprodutibilidade e validação de entradas:** reavaliações usam os FASTA preservados, os hashes e os parâmetros do controle integrado. A cobertura compara a mesma coorte de consultas com hit original elegível e exclui empates entre posições. Painéis gerenciados precisam coincidir na competição e no remapeamento antes da busca.

- **Endurecimento e calibração empírica (revisão independente e ensaios B1–B3):**
  - `build_competitive_panel.py` usa códigos curtos de 2 letras nos IDs `GI2_*` (máximo 48 caracteres, evitando o limite de 50 caracteres do `makeblastdb -parse_seqids` inclusive nos oligos longos de `config/panel_recipes.json`), converte `U → T` no RNA antes do Bowtie2 e rejeita gaps (`-`), sequências vazias e leituras `.fa.gz` acima dos limites.
  - `competitive_panel_manager.py` e `finalize_panel.py` usam caminhos POSIX no manifesto, verificação inversa contra arquivos não declarados no painel/pacote (ex.: índices `.bt2l` injetados), cotas contra bombas `.tar.gz`/`.fa.gz` e entradas duplicadas, limpeza segura de `.staging` sob `SIGTERM` e substituição atômica compatível com Windows. O padrão `GENEIN_PANEL_HOST_MAX_BASES = 50 Mb` foi validado empiricamente em `36,0 s`, pico de `215,2 MiB` RAM e `136,1 MiB` em disco.
  - `eulerian_decoy.py` e `scripts/evidence/run.sh` agrupam HSPs por cluster com corte padrão `>= 20 pb` (eliminando ruído sub-20 pb de `blastn-short -evalue 1000`), limpam temporários a cada réplica, normalizam RNA `U → T` em consultas e embaralhamento, alinham a execução integrada ao conjunto `candidate_sequences.fa` e extraem apenas `TARGET_VIRUS` ao embaralhar a partir de painel competitivo.
  - Painel web e APIs: proteção contra *path traversal* em consultas de banco, descarga direta de artefatos eulerianos, precedência de avaliações *post-hoc* em **Resultados**, atualização imediata da lista de painéis prontos em **Nova análise**, aviso com sincronização de 1 clique ao selecionar remapeamento por painel sem competição e correções de estilo/acessibilidade.

- **Marco 3 — Painéis Competitivos sem TSV e Remapeamento 1-clique:**
  - Novo gerenciador `scripts/evidence/competitive_panel_manager.py`, catálogo declarativo `config/panel_recipes.json` e suporte a `.fa.gz` em `build_competitive_panel.py` + `--allow-category-subset` e `blast/panel.db-manifest.json` em `finalize_panel.py`.
  - Assistente no painel (**Ferramentas → Painéis competitivos**, `#/panels`): "um painel, um nome" gera FASTA, `labels.tsv`, BLAST DB e Bowtie2 atomicamente e só marca o painel como **Pronto** quando ambos os índices concluem.
  - Portão real pré-indexação somando bases descomprimidas da categoria `HOST` (impedindo contorno por divisão em vários arquivos) e espaço em disco do painel inteiro; ao exceder `HOST`, oferece **Revisar sequências HOST** ou **Abrir Builder para depleção**.
  - Exportação e importação offline de pacotes `.tar.gz` com conferência de manifesto, hashes `SHA-256`, proteção contra *path traversal* e aviso de versão dos indexadores.
  - Na etapa **Configuração** de **Nova análise**: atalho de 1 clique para selecionar painel competitivo pronto e **3 modos de remapeamento** (banco viral da análise em 1 clique, painel competitivo pronto em 1 clique ou **Avançado** recolhido).
- **Marco 2 — Decoy Euleriano local:**
  - Novo módulo `scripts/evidence/eulerian_decoy.py`: gera controle nulo local a partir de qualquer FASTA de referência por embaralhamento euleriano preservando dinucleotídeos (**Altschul–Erickson, 1985**), mantendo blocos `N`/IUPAC em suas posições originais, com padrão de `1` réplica (configurável até `20`) e semente determinística.
- Buscas pareadas separadas usando exatamente o mesmo roteamento e parâmetros de `scripts/evidence/blast_router.py` e critério idêntico de cobertura nos dois lados, registrando hashes `SHA-256`, método, semente base e sementes de réplicas.
- Controle analítico paralelo (veredito principal da amostra `DETECTED` / `REVIEW` / `NO_SIGNAL` e contrato científico da `2.1.0` permanecem inalterados): compara contra o **maior escore observado no decoy**, emite alerta por fragmento (*"Em X de N réplicas, o decoy igualou ou superou o escore original."*), tabela estratificada por faixa de comprimento com denominador visível e filtro **"Mostrar apenas candidatos com alerta"**.
- Integração no pipeline (`--eulerian-decoy`, `--eulerian-replicates`, `--eulerian-seed`, `--eulerian-reference` em `scripts/evidence/run.sh`, `sample_steps.sh`, `export_evidence.py`, `validate_run_artifacts.py`) e nos três pontos do painel (`Nova análise`, `Resultados` pós-execução sem mutar execuções seladas, e `Ferramentas → Decoy euleriano` em `#/eulerian`).

## 2026-12-02 — 2.1.0: regras de decisão corrigidas depois da revisão pré-lançamento

Motivo: a revisão pré-lançamento de 02/12/2026 (amostra sintética suja com hospedeiro, bactéria e vírus divergente em 5%, e controle negativo sujo) mostrou o controle negativo como `DETECTED`, com bases "cobertas" por hits acidentais de 12–20 pb, e contigs virais limpos como `NON_TARGET_BEST`/`AMBIGUOUS`. Revisão científica `scientific_review_20261202_v1`; perfil `open-analysis` 3.0 → 3.1. Execuções anteriores mantêm a revisão e o perfil com que foram feitas.

| Regra | Antes (2.0.2) | Agora (2.1.0) |
|---|---|---|
| Cobertura na competição | Recusa se `|qcov alvo − qcov competidor|` > 5 pp, inclusive quando o alvo cobre mais | Recusa só se o competidor cobre mais de 5 pp além do alvo (`qcov_difference_abs_pp` fica como informação) |
| Bitscore e cobertura em conflito | `AMBIGUOUS` | `NOT_EVALUATED` com a flag `SCORE_COVERAGE_CRITERIA_NOT_MET`, como já fazia o Desktop. Não promove em nenhum dos dois casos |
| Não-alvo só um pouco à frente | `NON_TARGET_BEST` | `AMBIGUOUS` quando a diferença de bitscore é menor que a margem e a de cobertura fica na tolerância (regra do Desktop): um empate não tira o locus do veredito |
| Alvo sem competidor | Sempre `NOT_EVALUATED` | `TARGET_SPECIFIC` com a flag informativa `NO_COMPETITOR_HIT_WITH_BACKGROUND` se o banco tem `HOST`, `KNOWN_CONTAMINANT`, `NEAR_NON_TARGET_VIRUS` ou `VECTOR_ADAPTER` e a busca foi completa; senão `NOT_EVALUATED` |
| Ordem do Evidence | Loci antes da competição | Competição antes dos loci (`competitive_hits.py` só lê `fragment_evidence.tsv`) |
| Loci | Agrupados só por referência, segmento, fita e tarefa | Também por classe da query naquela referência: elegível, melhor hit não-alvo, ou alinhamento < `minimum_candidate_bp` (50 pb). Nova coluna `locus_class`; loci antigos sem ela continuam válidos |
| Status do locus | Um `NON_TARGET_BEST` em qualquer query rebaixava o locus inteiro | Segue a query que cobre mais do locus |
| Candidatos e cobertura principal | Todos os loci de alvo, inclusive hits de 12 pb e de melhor hit não-alvo | Loci a partir de 20 pb cujo melhor hit é um alvo; os demais vão para `exploratory_candidates` e `exploratory_reference_coverage` |
| Veredito | `DETECTED` sempre que havia candidato, com qualquer controle | `NO_SIGNAL` sem candidatos; `REVIEW` (`CANDIDATES_FOR_REVIEW`) quando a amostra não qualifica, sem controle validado ou só com leituras sem suporte; `DETECTED` só com amostra qualificada e controle validado |
| Qualificação da amostra | Não avaliada (`multi_locus_*` validados mas sem uso) | Um locus `TARGET_SPECIFIC` com ≥ `multi_locus_total_bp` (150 pb) ou `breadth_1x` ≥ 0,2; ou ≥ `multi_locus_minimum` (2) loci na mesma referência somando ≥ 150 pb |
| Controle validado | `CONTROL_BELOW_SAMPLE`, `CONTROL_NOT_DETECTED` e `CONTROL_NOT_APPLICABLE` | Sem `CONTROL_NOT_APPLICABLE`; `controls.uncontrolled_maximum` passa a `REVIEW` e é conferido |
| Leitura isolada | Uma leitura não montada ou resgatada podia levar a `DETECTED` | Só com ≥ `minimum_unique_templates` e ≥ `minimum_distinct_starts_shotgun` no remapeamento; senão `REVIEW` (trava de `8698c92`, agora ligada também no lote) |
| `support.minimum_unique_templates` | 3, sem uso | 2, usado na trava acima (o mesmo número do Desktop) |
| Cobertura principal sem referência elegível | 0 pb, `reference_coverage_status` `NOT_EVALUATED` | 0 pb, `NO_ELIGIBLE_REFERENCE` (igual no Desktop) |
| Cobertura com coordenadas ausentes | 0 pb, um zero que não foi medido | `null` (não medido) em `total_nonredundant_reference_bp` e em `aligned_reference_bp`, como no Desktop; o relatório mostra "não avaliado". Documentos 2.0.x com 0 continuam legíveis |

- Também: a mensagem de categoria inválida em `subject_labels` lista as categorias aceitas; o relatório mostra a qualificação da amostra e quantos loci ficaram exploratórios; o painel e as métricas de validação conhecem `REVIEW`.
- Os IDs das rodadas de validação 2–4 (`config/experimental/validation/pipeline_round*_parameter_sets.json`) mudam, porque o perfil de base agora tem 2 templates; o mapeamento é um para um.
- Novo teste com ferramentas reais, `scripts/tests/run_dirty_sample_regression.py` (em `make e2e`): na 2.0.2 a negativa saía `DETECTED` (86 pb); na 2.1.0 sai `NO_SIGNAL` (0 pb) e a positiva sai `REVIEW` com o contig viral `TARGET_SPECIFIC`. É teste de software com sequências sintéticas; não mede sensibilidade nem especificidade.
- A 2.0.2 não terá DOI; a primeira release arquivada é a 2.1.0.
- Montador efetivo: quando o roteador troca de montador (por exemplo, SPAdes falha e o Velvet monta), a tabela BLAST leva o nome do que montou (`<amostra>_k<k>_vs_db.tsv`, não mais `_spades_vs_db.tsv`) e o resumo final diz `Montador: velvet (fallback de spades)`. O Evidence já recebia o montador efetivo. Teste real: `scripts/tests/run_assembler_fallback_regression.py` (em `make e2e`).
- Avisos no topo: o resumo e o `evidence_report.md` abrem com "uso para pesquisa e triagem, não diagnóstico"; o resumo destaca `UNASSEMBLED_READS_ABOVE_LIMIT` quando o Builder tem leituras não montadas demais; o `sample_evidence.json` ganha `alerts`, com `COMPETITION_NOT_TESTED` quando nenhum candidato teve a especificidade testada (sem painel competitivo ou banco sem fundo rotulado).
- `--builder-dir` aceita também o Builder 1.0.2 (portão de memória no `indice`; produtos iguais aos da 1.0.1).
- Painel: arquivo acima de 500 MB é recusado já no navegador, com a indicação de usar "Importar por caminho", que lê o FASTQ do disco; as mensagens do servidor dizem o mesmo.

## 2026-12-02 — entrada do Builder, parâmetros experimentais e organização da fonte

- `genein run --builder-dir` importa a pasta de saída do Gene-In Builder 1.0.0 ou 1.0.1: confere os produtos e os hashes declarados e leva contigs, fragmentos e leituras não montadas à coleta; os fragmentos restritos (< 50 pb) são contados, não buscados (PR #19). As leituras não montadas entram inteiras a partir de 20 pb, como no Gene-In Desktop (antes, só as de 20–100 pb, e as de 150 pb ficavam de fora); acima de 250.000 nenhuma é coletada e o relatório mostra `UNASSEMBLED_READS_ABOVE_LIMIT` (ajuste com `UNASSEMBLED_MAX_READS`). Elas entram no mesmo nível (`read_level`) das leituras do resgate. As leituras da amostra (`--fastq`) continuam limitadas a 20–100 pb.
- Modo experimental e de validação: limiares podem ser sobrescritos explicitamente (`--allow-modified-params` ou `GENEIN_ALLOW_TEST_PARAMS=1`), e a execução recebe o rótulo `EXPERIMENTAL_UNFROZEN_TEST`. O padrão público não muda (PR #20).
- Organização: removidos arquivos e funções sem uso (`descarte/`, `LEIA_PRIMEIRO.md`, cujo conteúdo foi para os READMEs, scripts antigos de alinhamento e árvore PTV, `build_viral_db.sh`, `validate_host_index.sh`, `freeze_validation_snapshot.py`, `route_queries.py`, dois roteiros de teste avulsos, ícones e imports mortos). Lançadores Windows com nomes sem espaço (`ATUALIZAR_GENEIN.bat`, `REMOVER_GENEIN.bat`); `config.env.example` em `config/`; configuração do pytest no `pyproject.toml`; documentos renomeados (`hospedeiro.md`, `memoria-e-disco.md`) e registros antigos em `docs/desenvolvimento/historico/`. O guia de instalação dizia que o `-m` do metaSPAdes não era ajustado; agora descreve o ajuste da 2.0.2.

## 2026-12-01 — correções da revisão de QA antes da release

- Segurança do painel: importar um FASTQ com `$(...)` ou crases no nome não executa mais comandos (o painel chama o script de staging sem `make`, e o Makefile trata os caminhos como texto literal). O painel exige uma chave de sessão por início, confere `Host`, `Origin` e `Sec-Fetch-Site`, aceita só JSON nos POST e envia CSP, `nosniff` e `X-Frame-Options`. Do Desktop vieram as conferências do prefixo `-db` do BLAST e dos caminhos do painel competitivo.
- Recursos: SPAdes e metaSPAdes sempre recebem `-m` de acordo com a memória livre (menos 1 GiB); abaixo de 2 GiB a montagem é recusada. `TMPDIR` fica dentro da saída. O remapeamento não grava mais um SAM de todas as leituras e confere o espaço antes; a saída é idêntica à anterior. O diagnóstico mede memória utilizável e o disco dos lugares certos. Instalação do ambiente, download de banco e genoma do hospedeiro conferem espaço; consulta NCBI acima de 20.000 sequências pede `DB_RETMAX` ou `DB_ALLOW_LARGE=1`.
- Robustez: entradas inválidas (R1 igual a R2, FASTQ, contigs ou lote malformados) são recusadas antes de criar a saída; falhas de entrada e de disco cheio ganham rótulos próprios; disco cheio na montagem não aciona outros montadores; o resumo de uma execução que falhou diz que é parcial; fechar o terminal ou matar o wrapper cancela a análise; um banco não é trocado durante uma análise; `db` interrompido não deixa resto nem banco misto; cancelamento no início do Evidence fecha o estado.
- Textos: validação de 20–100 pb descrita igual nos dois repositórios; caminho real do menu "Preparar banco viral"; demonstração escolhe um genoma completo; README com requisitos de memória e disco, chave de sessão, códigos JSON, Desktop e Builder; nome do repositório `Gene-In`; ORCID; SPDX nos fontes; `CONTRIBUTING.md`, `CODE_OF_CONDUCT.md` e `SECURITY.md`; `install_linux.sh` preserva o commit. CI fixado por SHA.
- Ficaram registrados, sem mudança: alertas de dependências (Pillow, pip, setuptools) do ambiente congelado e locks conda com MD5; ver `docs/desenvolvimento/PUBLICACAO.md`.

## 2026-12-01 — documentação para publicação e licença GPL-3.0

- Licença alterada de Gene-In Limited Public Use License v1.0 para **GNU GPL v3.0 ou posterior**. As versões anteriores continuam com a licença em que foram distribuídas.
- README reescrito em inglês (`README.md`), com espelho em português (`README.pt-BR.md`): o que o programa faz, como funciona etapa por etapa, instalação, demonstração, banco, execução, saídas e limitações. O histórico de integrações saiu do README e fica neste arquivo.
- `CITATION.cff` com licença, data e resumo em inglês; `LEIA_PRIMEIRO.md` reduzido. Código, parâmetros, perfis e contrato Evidence não mudam.

## 2026-11-03 — fechamento de engenharia e identidade dos pacotes

- PR #10 incorporado à main: herança das opções do painel, recusa de configurações incompatíveis, conferência de IDs, cobertura restaurada e evidências de instalação/E2E de software. Resultados científicos não são reclassificados.
- Integração selecionada de melhorias de distribuição das candidatas: `git archive` preenche `SOURCE_COMMIT`; o empacotador inclui o mesmo commit em `RELEASE.json` e preserva a fonte original.
- Identificação rejeita marcadores não expandidos e tokens inválidos; metadados JSON não objetos conservam o fallback para a versão em `pyproject.toml`, sem exceção inesperada.
- Índice de repositórios e READMEs atualizados. Software 2.0.2 e contrato Evidence preservados; Builder continua separado.

## 2026-11-02 — painel, opções por execução e caminhos com espaços

- Comparação competitiva/decoy e remapeamento ficam disponíveis como opções independentes, inicialmente desligadas, na análise individual. O painel confere os arquivos e registra as escolhas; o [manual](docs/decoy-e-remapeamento.md) descreve campos e limites.
- Ferramentas do painel reunidas por função, inspeção pendente atualizada automaticamente e comparação distinguindo cobertura não medida de zero medido. Montagem individual preserva formato de entrada e relatório próprio.
- Preparo de índices aceita espaços também no nome do prefixo BLAST, conservando o nome interno dos componentes e um alias para o caminho escolhido. Cache compartilhado permite verificar cada indexador sem reconstrução desnecessária.
- Integração selecionada diretamente da main, sem Builder. Algoritmos, limiares, versão de software 2.0.2 e contrato Evidence permanecem preservados. Os novos testes reais verificam somente criação, inspeção e integridade de índices artificiais; não demonstram validação biológica integral.

## 2026-10-27 — correções de primeira execução (QA)

- O diagnóstico de ambiente não anuncia sucesso quando `blastdbcmd` falha, aborta ou o manifesto JSON é inválido/corrompido; encerra com mensagem PT/EN e código diferente de zero.
- Ctrl+C / SIGINT no wrapper e na CLI encerra a árvore de processos, imprime cancelamento e não trata a execução como concluída. O wrapper conserva o stdin do chamador no filho em background e espera o PID (até 120 s) escrever o recibo `cancelled` antes de um SIGKILL de último recurso.
- FASTQ gzip ou binário ilegível deixa de expor `utf-8 codec can't decode`; a mensagem pede reimportar o arquivo original.
- Documentação alinhada à main (PR #2 memória, PR #3 instalador). O ZIP não inclui banco BLAST nem FASTQ. `SOURCE_COMMIT` continua sendo gravado pelo empacotador para `genein --version` sem `.git`.

## 2026-10-22 — 2.0.2, integração de memória

- Integra o processamento em disco do resgate à distribuição 2.0.1, mantendo suas saídas, identidade, configuração e leitura de metadados de referência.
- Deduplica o BLAST do resgate em SQLite, sem fallback para carregar a tabela inteira em memória. Preserva o filtro em duas passagens e os hashes em fluxo já presentes na 2.0.1; melhora o tratamento de falhas, mantendo ledger/proveniência e o contrato da entrada: raw ausente encerra com erro; arquivo existente vazio produz somente cabeçalhos.
- Exporta a tabela completa e `candidate_summary.tsv` em fluxo; mantém um melhor hit por candidato, ordem/desempate, catálogo FASTA/BLAST, descrições, táxon e validação correspondente do resumo.
- Preserva byte a byte os quatro módulos de disco da b3: `aggregate_hsps.py`, `build_loci.py`, `build_hsp_evidence.py` e `competitive_hits.py`.
- Retira atribuições de configuração sem uso e documenta os globais consumidos pelos helpers, sem mudar a resolução da configuração.
- Mantém autoria/licença, VERSION/contrato Evidence `2.0.0-alpha.2`, parâmetros, perfis, locks e resultados históricos. Builder continua separado.
- A identificação 2.0.2 distingue o pacote da 2.0.1; não anuncia teto universal de RAM, solução geral de disco ou nova avaliação biológica. A integração de memória está na main (PR #2). Verificações e limites em [integração de memória](docs/memoria-e-disco.md).

## 2026-10-20 — 2.0.1, correção de distribuição

- A versão de software passa a 2.0.1. O arquivo `VERSION` e o contrato Evidence permanecem `2.0.0-alpha.2`. Parâmetros, perfis e locks científicos não mudam.
- O gerenciador de banco aceita um FASTA local com nome escolhido, e os padrões podem ir para `GENEIN_WORK_ROOT`.
- O relatório e o painel mostram `CANDIDATOS_PARA_REVISAO`. Os JSON conservam os códigos do contrato.
- Há `candidate_summary.tsv`, com um melhor hit por candidato, além da tabela completa.
- O pacote grava `SOURCE_COMMIT` para leitura sem a pasta `.git`.
- O micromamba do instalador fica em 2.9.0, com hash do tar.bz2.
- Registros internos de reteste ficam em `docs/desenvolvimento/` e fora do pacote.
- O texto de preparação de 20/10 fica em `descarte/` e não entra no pacote.
- Make, os scripts e o painel leem `picornavirus.env` e o banco BLAST na mesma ordem: `GENEIN_CONFIG_FILE`, o diretório de trabalho, `~/.gene-in` e a fonte. Na 2.0.0 essa leitura ficava só na fonte. Um perfil nomeado ignora `DB_QUERY`; só `custom` grava a consulta no manifesto.

## 2026-10-20 — 2.0.0, distribuição final de pesquisa

- Fecha a versão de software 2.0.0 para recuperação de sequências candidatas e triagem humana, preservando integralmente a rc1, seus pacotes, evidências e histórico Git.
- Atualiza os guias em português/inglês, apresentação, exemplos de instalação e citação para a versão 2.0.0. Originais documentais da rc1 preservados com SHA-256 antes das alterações.
- Mantém autoria, licença, contrato Evidence `2.0.0-alpha.2`, recuperação `fragment_recovery_20_100_v1`, revisão `scientific_review_20261005_v1`, parâmetros e conclusões científicas anteriores.
- Distingue as verificações aprovadas da rc1 dos recibos que identificarão os novos pacotes 2.0.0; não anuncia nova validação biológica ou reprodução independente.
- Registros e alcance neste histórico. A entrega é local, sem publicação remota de tag ou release nesta preparação.

## 2026-10-20 — 2.0.0rc1, candidata ao lançamento

- Consolida a base b3 para preparação de uma entrega de pesquisa e triagem humana; Gene-In Builder permanece desenvolvimento separado e fora do pacote desta candidata.
- Reorganiza README em português/inglês, entrada rápida, guias de instalação e uso, índice da documentação e acesso aos registros históricos.
- Documenta utilidades, entradas paired/single/contigs, MULTI, bancos e manifestos, controles, lotes, filtro de hospedeiro, servidor local e interpretação de arquivos/estados.
- Acrescenta `CITATION.cff` e guia de citação com autoria identificada na licença, sem inventar DOI, ORCID ou referência acadêmica.
- Corrige a ajuda do Makefile e a seleção explícita do ambiente nas trilhas de verificação; conserva os padrões científicos do processamento.
- Corrige o estado das trilhas para que falhas realmente executadas permaneçam `FAIL` também em `all-safe`; código 77 identifica teste não executado. Ajusta a leitura de versões BLAST e rejeita texto de ajuda como versão em cache/proveniência.
- Acrescenta preparação de ZIP/tar.gz a partir da fonte rastreada, com recusa de sobrescrita, manifesto de arquivos, hashes dos pacotes e conferência de membros; preserva o wrapper de empacotamento anterior.
- Organiza nomes internos de verificação e retira orientações e registros de desenvolvimento da distribuição; originais preservados separadamente. Parâmetros experimentais preservados, com identificadores de metadados atualizados.
- Preserva contrato Evidence `2.0.0-alpha.2`, recuperação `fragment_recovery_20_100_v1`, revisão `scientific_review_20261005_v1`, parâmetros científicos e resultados anteriores.
- Estado das verificações e do fechamento do pacote neste histórico. A preparação local não implica publicação remota ou nova validação biológica.

## 2026-10-09 — 2.0.0b3, reteste de engenharia

- BLAST curto em blocos com equivalência byte a byte; validação antecipada de controles e banco composto.
- Falhas de memória/sinais, limpeza de temporários, arquivos FASTQ simples, progresso de upload e revalidação de artefatos.
- Parâmetros científicos preservados. Relatório e limites da b3: `docs/desenvolvimento/` no repositório Git, fora do pacote distribuído.

## 2026-10-08 — 2.0.0b2, usabilidade

- Correções individuais de instalação, memória e interface registradas em `docs/desenvolvimento/` no repositório Git, fora do pacote distribuído.

## 2026-10-08 — 2.0.0b1, beta de pesquisa

- Guia de instalação, aplicações, primeira execução, limites, citação e retorno para pesquisadores convidados.
- Inventário das licenças do ambiente e avisos OFL das fontes locais; licença própria preservada.
- Diagnóstico respeita o ambiente explicitamente selecionado, sem usar silenciosamente outra instalação.
- Instalador rejeita plataformas incompatíveis antes de baixar ferramentas e prepara permissões dos scripts extraídos de ZIP.
- Apresentação editorial revisada e comando público `make test-tracks` para as trilhas de testes.
- Contratos e parâmetros científicos preservados. A beta identifica a distribuição; a validação científica adicional permanece pendente.
- Evidências e limites da verificação: `docs/desenvolvimento/` no repositório Git, fora do pacote distribuído.

## 2026-10-06 — entrega funcional organizada

- Integra a recuperação `fragment_recovery_20_100_v1` e as correções `scientific_review_20261005_v1`. O nome de repositório daquela etapa era `gene-in-estabilizado`; esta fonte está em `AlexgrothViro/GENE-IN-2.0.0`.
- Organiza documentação de instalação, bancos, arquitetura, desenvolvimento, resultados e limites científicos, com índice e README em português/inglês.
- Corrige a preparação da suíte para verificar a instalação da árvore atual e evitar downloads de build desnecessários.
- Acrescenta instalação explícita e testes de interface à integração contínua.
- Confere pré-requisitos da instalação nativa e trata falhas HTTP no download do micromamba.
- Retira identificação 1.1 dos lançadores de instalação atuais e documenta fontes dinâmicas para ShellCheck.
- Mantém o contrato Evidence `2.0.0-alpha.2`, parâmetros científicos, sequências históricas e resultados congelados.

## 2026-10-05 — correções científicas implementadas

Disponibilidade de candidatos separada de qualificação; união de bases alinhadas por referência/segmento; competição por query/referência/perfil; atribuição taxonômica com ambiguidade e alcance explícitos. O registro está em `docs/desenvolvimento/` no repositório Git, fora do pacote distribuído.

## 2026-10-02 a 2026-10-03 — recuperação integrada de 20–100 pb

Queries unificadas de contigs, fragmentos montados e reads; preservação de curtos na presença de longos; busca e proveniência; exportação de sequências; integração de MULTI/adaptadores na interface; verificações funcionais com ferramentas reais. O registro histórico está em `docs/desenvolvimento/` no repositório Git, fora do pacote distribuído.

O desenvolvimento anterior permanece no histórico Git e na branch de preservação da versão anterior. Resultados de campanhas anteriores não foram recalculados para esta publicação.
