# Citação e atribuição

O autor e titular dos direitos do Gene-In é **Alexsander Groth** ([ORCID 0009-0000-3766-6293](https://orcid.org/0009-0000-3766-6293)). Quando houver trabalho acadêmico associado, cite-o junto com o software.

## Referência do software

Para esta distribuição, use:

> Groth, Alexsander. *Gene-In: recovery and review of candidate viral sequences from sequencing reads*. Versão 2.2.0. 2026. Repositório: https://github.com/AlexgrothViro/Gene-In.

Acrescente o commit exato e a data de acesso usados na análise. Em um checkout Git, o commit é `git rev-parse HEAD`. Em um pacote sem a pasta `.git`, o mesmo valor está na primeira linha de `SOURCE_COMMIT` e em `genein --version`. O arquivo [CITATION.cff](../CITATION.cff) contém os metadados estruturados.

A versão de software desta distribuição é `2.2.0`. Para uma release arquivada, cite o DOI da versão efetivamente usada. O arquivo `VERSION` continua `2.0.0-alpha.2` porque identifica o contrato Evidence, não o programa; esse conteúdo está congelado no contrato científico. `candidate_version` `2.0.0rc1` em `RELEASE.json` nomeia a candidata histórica. O commit em que essa candidata foi preparada ficou na cópia local do autor e não está neste repositório público. O fechamento da fonte 2.0.0 publicado no GitHub está em `closure_commit` (`42a2c135666337b025b9cd1cdde5b8ae208831f6`). Cite a versão realmente usada: análises feitas na rc1 continuam identificadas como `2.0.0rc1`, e as feitas no pacote fechado de 20/10/2026 como `2.0.0`. Análises feitas na 2.0.1 continuam identificadas como `2.0.1`. Análises feitas na 2.0.2 continuam identificadas como `2.0.2`; a 2.1.0 mudou as regras de decisão (revisão científica `scientific_review_20261202_v1`). A versão 2.2.0 mantém essa revisão científica e registra os insumos do controle euleriano. O commit da memória está na main (PR #2, `572a827`); cite o commit realmente usado (`git rev-parse HEAD` ou a primeira linha de `SOURCE_COMMIT` no ZIP).

Ainda não há DOI nem referência bibliográfica acadêmica; o DOI será acrescentado quando a release for arquivada no Zenodo. Se o autor fornecer um trabalho associado, cite-o além do software e confira a referência na fonte original.

## O que registrar no método

| Item | Registro necessário |
|---|---|
| Software | Gene-In `2.2.0`, commit exato e origem da fonte/pacote |
| Contrato de resultado | Evidence `2.0.0-alpha.2` |
| Políticas | `fragment_recovery_20_100_v1` e `scientific_review_20261005_v1` |
| Ambiente | Plataforma, locks e versões das ferramentas efetivamente usadas |
| Entradas | Identificadores, tipo da biblioteca, comprimento dos reads e hashes dos arquivos |
| Pré-processamento | QC, adaptadores, filtro do hospedeiro, referência/accession e índice |
| Montagem e busca | Montador ou MULTI, parâmetros e perfis resolvidos, threads e controles |
| Bancos | Fonte, consulta, accessions/versões, data, composição, hashes, manifestos e labels de competição |
| Resultados | Identificador da execução, estado técnico, artefatos e critérios de revisão humana |

Cite separadamente as ferramentas e os dados de terceiros conforme suas próprias recomendações. O inventário de [componentes e licenças](../THIRD_PARTY_NOTICES.md) ajuda a identificar o ambiente, mas não substitui as referências bibliográficas originais de cada ferramenta.

## Texto de método a adaptar

> As sequências candidatas foram recuperadas e organizadas para triagem humana com Gene-In 2.2.0 (Groth, 2026), usando o commit e os parâmetros registrados na proveniência da execução. `provenance.json` e `execution.json` trazem `software_version` e `source_commit`. O campo `pipeline_version` continua sendo o contrato Evidence `2.0.0-alpha.2`, não a versão do programa. O fluxo empregou o contrato Evidence 2.0.0-alpha.2, a política fragment_recovery_20_100_v1 e a revisão scientific_review_20261202_v1. Bancos, controles, pré-processamento e montadores foram documentados por execução. Similaridade, disponibilidade de candidatos e bases alinhadas foram interpretadas separadamente de confirmação de origem viral e atribuição definitiva de espécie.

Complete esse texto com os dados reais do experimento. Não declare etapas que não foram executadas, como filtro de hospedeiro, suporte por reads ou competição. A [validação científica](validacao.md) explica os limites das afirmações sustentadas pela entrega.

## Licença

O Gene-In é distribuído sob a **GNU General Public License v3.0 ou posterior** (GPL-3.0-or-later). Ela permite usar, estudar, modificar e redistribuir o programa, inclusive versões modificadas, desde que estas continuem sob a mesma licença e com o código-fonte disponível. Veja [LICENSE](../LICENSE). Versões anteriores à mudança de licença foram distribuídas sob a Gene-In Limited Public Use License v1.0, registrada no histórico do Git.
