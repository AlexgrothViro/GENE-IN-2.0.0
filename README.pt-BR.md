# Gene-In

[![Engineering tests](https://github.com/AlexgrothViro/Gene-In/actions/workflows/engineering-tests.yml/badge.svg)](https://github.com/AlexgrothViro/Gene-In/actions/workflows/engineering-tests.yml)
[![License: GPL-3.0-or-later](https://img.shields.io/badge/License-GPL--3.0--or--later-blue.svg)](LICENSE)
![Platform](https://img.shields.io/badge/platform-Linux%20%7C%20WSL2-lightgrey)
![Version](https://img.shields.io/badge/version-2.1.0-informational)

[English](README.md) · [Documentação](docs/README.md) · [Citação](#citação)

## O que é o Gene-In?

O Gene-In é um pipeline com painel web local. Ele recupera **sequências virais candidatas** a partir de leituras de sequenciamento e as organiza para **revisão humana**. Faz controle de qualidade, filtro opcional do hospedeiro, montagem e BLAST contra um banco de referência escolhido por você. Depois informa cada sequência que alinhou, com a evidência por trás dela e o registro de onde ela veio.

Foi pensado para dados fragmentados, como amostras degradadas ou de baixa cobertura. Além dos contigs montados, preserva pedaços curtos de **20–100 pb** e consegue buscar diretamente as leituras pós-QC quando a montagem rende pouco. O Gene-In não decide origem, espécie nem diagnóstico. Um hit é um candidato a conferir, não uma confirmação. Hospedeiro e banco são escolha de quem analisa: suíno e picornavírus são apenas o caso-modelo usado nos testes.

## Sumário

- [Como funciona](#como-funciona)
- [Instalação](#instalação)
- [Demonstração rápida](#demonstração-rápida)
- [Preparar um banco de referência](#preparar-um-banco-de-referência)
- [Executar uma análise](#executar-uma-análise)
- [Saídas](#saídas)
- [Limitações e estado da validação](#limitações-e-estado-da-validação)
- [Programas relacionados](#programas-relacionados)
- [Citação](#citação) · [Problemas](#problemas) · [Licença](#licença)

## Como funciona

```mermaid
flowchart LR
    F[Leituras FASTQ<br/>ou contigs] --> Q[QC<br/>fastp]
    Q --> H[Filtro do hospedeiro<br/>Bowtie2, opcional]
    H --> A[Montagem<br/>Velvet / SPAdes / metaSPAdes]
    H --> S[Resgate de leituras<br/>pós-QC]
    A --> X[Fragmentos curtos<br/>20–100 pb]
    A --> U[Queries candidatas<br/>com proveniência]
    X --> U
    S --> U
    U --> B[BLAST<br/>blastn / blastn-short]
    B --> E[Evidence<br/>loci, suporte, competição]
    E --> R[Relatório e exportação<br/>para revisão humana]
```

1. **Controle de qualidade.** O fastp apara e filtra as leituras. Quando conhecer os adaptadores reais da biblioteca, informe-os: a detecção automática pode falhar com moléculas menores que a leitura.
2. **Filtro do hospedeiro (opcional).** O Bowtie2 remove as leituras que mapeiam num índice do hospedeiro fornecido por você. Fica desligado até você ligar.
3. **Montagem.** Dá para usar Velvet, SPAdes ou metaSPAdes. O perfil `assembly-consensus` (**MULTI**) roda os três e mantém todos os contigs, registrando qual montador produziu cada um. É a união das saídas, não um consenso de bases.
4. **Fragmentos curtos e resgate de leituras.** Os pedaços de montagem com 20–100 pb são reunidos e buscados com `blastn-short`. As leituras pós-QC são buscadas diretamente ("resgate") em três casos: quando há leituras de 20–100 pb após o QC, quando a montagem falha ou quando o maior contig tem menos de 200 pb. A opção `--rescue-mode` força o resgate. O objetivo é manter buscável a evidência curta quando a montagem rende pouco; quanto isso recupera em amostras reais não foi medido.
5. **Busca por similaridade.** Contigs, fragmentos e leituras resgatadas formam um único conjunto de queries. Cada query guarda sua origem e seu hash. O conjunto é buscado com `blastn` e `blastn-short` contra um banco preparado com `makeblastdb` e com um manifesto de hashes.
6. **Evidence.** Cada query é primeiro comparada em todo o banco (competição com hospedeiro, contaminantes e referências próximas, quando o banco os tem). Depois os HSPs são agrupados em loci por referência, sem misturar com os demais os hits cujo melhor alinhamento é de um não-alvo ou que têm menos de 20 pb; esses vão para uma lista exploratória à parte. A cobertura é a união das posições alinhadas dos loci restantes. O suporte por leituras (remapeamento com Bowtie2/samtools) é opcional. A amostra recebe um de três níveis, descritos abaixo.
7. **Exportação.** Saem um FASTA, a tabela completa de hits, um resumo com uma linha por candidato, a proveniência, os logs e um relatório em Markdown/JSON.

O painel e a linha de comando chamam os mesmos scripts. A organização dos diretórios está em [docs/arquitetura.md](docs/arquitetura.md).

## Instalação

Plataformas suportadas: **Linux x86_64** ou **Windows x86_64 com WSL2/Ubuntu**. macOS e ARM não são suportados. A primeira instalação precisa de internet. Ela cria um ambiente conda fixado, por padrão em `~/.gene-in-bundle` (para mudar, defina `GENEIN_BUNDLE_DIR`). Depois de instalar, não mova a pasta da fonte.

O que é preciso:

- **Disco:** cerca de 6 GB livres para o ambiente, mais espaço para bancos e resultados. Para uma amostra do porte de 300.000 pares de leituras, o diagnóstico do ambiente pede 45 GB livres.
- **Memória:** a montagem precisa de pelo menos 2 GiB livres. SPAdes e metaSPAdes recebem um limite de memória (`-m`) igual à memória livre menos 1 GiB; sugerimos 8 GB de RAM ou mais. No WSL2, a máquina Linux recebe por padrão metade da RAM do Windows; para mudar, use `memory=` no `.wslconfig`.

O `bundle/install_wsl.sh` funciona em qualquer Linux x86_64; o nome é histórico.

```bash
git clone https://github.com/AlexgrothViro/Gene-In.git
cd Gene-In
bash bundle/install_wsl.sh       # instala fastp, BLAST+, Bowtie2, SPAdes, Velvet, ...
bash bundle/run.sh test-env      # confere o ambiente
```

No Windows, com WSL2: baixe o ZIP da versão mais recente em [Releases](https://github.com/AlexgrothViro/Gene-In/releases), ou clone o repositório, numa pasta permanente; depois execute `INSTALAR_GENEIN.bat` e `ABRIR_GENEIN.bat` a partir dela. Há também um aplicativo com instalador, o [Gene-In Desktop](#programas-relacionados). Pré-requisitos, pastas de dados separadas e solução de problemas estão em [docs/installation-reproducibility.md](docs/installation-reproducibility.md).

## Demonstração rápida

Nem a fonte nem o pacote trazem banco de referência ou leituras de exemplo. A demonstração baixa do NCBI as sequências de teschovírus suíno (PTV) e simula 2.000 pares de leituras a partir de uma delas: a primeira cujo título diz "complete genome" (o comando mostra qual). A ordem do NCBI pode mudar, então a sequência escolhida pode variar entre instalações:

```bash
bash bundle/run.sh db DB=ptv                 # baixa a referência PTV e cria os índices BLAST e Bowtie2
bash bundle/run.sh demo DB=ptv               # grava data/raw/DEMO_R1.fastq.gz e DEMO_R2.fastq.gz
bash bundle/run.sh genein run \
  --sample DEMO --r1 "$PWD/data/raw/DEMO_R1.fastq.gz" --r2 "$PWD/data/raw/DEMO_R2.fastq.gz" \
  --blast-db "$PWD/blastdb/ptv" --output-root "$HOME/genein-demo" \
  --analysis-profile assembly-consensus --evidence-v2 --threads 2
```

As leituras da demonstração são simuladas a partir da mesma referência que está no banco. Recuperá-las mostra que a instalação funciona; não diz nada sobre sensibilidade. A pasta de `--output-root` ainda não pode existir e precisa ficar fora da fonte.

## Preparar um banco de referência

Escolha o banco de acordo com a pergunta da análise. Para montá-lo a partir de um FASTA seu (os índices podem ficar fora da fonte):

```bash
bash bundle/run.sh db DB=meu_banco REF_FASTA=/dados/referencia.fa \
  BLAST_DB=/dados/blastdb/meu_banco BOWTIE2_INDEX=/dados/bowtie2/meu_banco
```

`bash bundle/run.sh db-list` lista os perfis NCBI incluídos. Uma consulta com mais de 20.000 sequências para e pede `DB_RETMAX=<n>` ou `DB_ALLOW_LARGE=1`. Cada banco ganha um `.db-manifest.json` com os hashes e as versões das ferramentas usadas para criá-lo. O `genein run` recusa um banco sem esse arquivo. Guarde o FASTA, a consulta e a data de cada banco usado. Detalhes em [docs/uso-e-bancos.md](docs/uso-e-bancos.md).

## Executar uma análise

**Painel.** Rode `bash run_linux.sh` (ou `ABRIR_GENEIN.bat`) e abra o endereço completo que aparecer no terminal (`http://127.0.0.1:8000/?t=...`). A parte `t=` é uma chave de sessão que muda a cada início: outros sites abertos no mesmo navegador não conseguem usar o painel. Depois:

1. Em **Nova análise → Banco**, selecione ou prepare um banco.
2. Escolha as leituras de uma amostra e o montador (ou MULTI).
3. Opcional: informe adaptadores, um índice de hospedeiro, um painel decoy ou o remapeamento.
4. Leia o estado, os avisos e o suporte, e então exporte os candidatos.

O painel atende só em 127.0.0.1. Para encerrar, use Ctrl+C; fechar o terminal também interrompe uma análise em andamento. As ferramentas do painel estão descritas em [docs/painel-e-opcoes.md](docs/painel-e-opcoes.md).

**Linha de comando.** Toda análise passa por `bash bundle/run.sh genein run`:

| Opção | Para que serve |
|---|---|
| `--sample` com `--r1/--r2`, `--single`, `--contigs` ou `--builder-dir` | Uma amostra: leituras pareadas, single-end, contigs ou pasta de saída do Gene-In Builder (`1.0.0`–`1.0.2`) |
| `--batch-manifest lote.tsv` | Várias amostras com seus controles (positivo/negativo), a partir de um TSV |
| `--blast-db PREFIXO` | Banco preparado (precisa de `PREFIXO.db-manifest.json`) |
| `--output-root DIR` | Pasta de saída nova, fora da fonte |
| `--analysis-profile assembly-consensus` | MULTI (Velvet + SPAdes + metaSPAdes) |
| `--analysis-profile default --assembler spades` | Um montador só: `velvet`, `spades` ou `metaspades` |
| `--host-index PREFIXO --host-name NOME` | Liga o filtro do hospedeiro com um índice Bowtie2 |
| `--composite-db`, `--subject-labels` | Competição com um painel rotulado de alvos e não alvos |
| `--threads N`, `--evidence-v2` | Threads; exporta também os artefatos Evidence de uma amostra (sempre ligado em lote) |

`bash bundle/run.sh genein run --help` lista todas as opções. Exemplos para cada tipo de entrada estão em [docs/uso-e-bancos.md](docs/uso-e-bancos.md).

## Saídas

| Arquivo | Conteúdo |
|---|---|
| `candidate_sequences.fa` | Sequências que alinharam ao banco |
| `candidate_sequences.tsv` | Tabela completa: uma linha por alinhamento (query, referência, tarefa BLAST) |
| `candidate_summary.tsv` | Uma linha por candidato: melhor hit (maior bitscore), menor e-value, táxon e descrição da referência |
| `candidate_queries.json` | Todas as queries buscadas, com origem e hash, inclusive as que não tiveram hit |
| `evidence_report.md`, `sample_evidence.json` | Estado, loci, cobertura, suporte, competição e avisos |
| `execution.json` | Registro técnico da execução: versão, commit, parâmetros e estado final |

Comprimento da leitura, do candidato e do HSP são medidas diferentes. Sequências idênticas repetidas não são moléculas independentes. A cobertura é contada por referência; não some referências diferentes como se fossem um só genoma.

| Nível (`evidence_level`) | Quando |
|---|---|
| `NO_SIGNAL` | Nenhum locus de pelo menos 20 pb cujo melhor alinhamento seja de um alvo. Hits curtos ou de não-alvo, se houver, ficam em `exploratory_candidates` |
| `REVIEW` | Há candidatos para revisão, mas a amostra não qualifica (um locus específico do alvo com pelo menos 150 pb, ou dois loci na mesma referência somando 150 pb), ou nenhum controle negativo do lote passou na comparação computacional, ou a única evidência são leituras não montadas/resgatadas sem 2 templates independentes |
| `DETECTED` | Código do contrato, não detecção de vírus. A amostra cumpre a regra de qualificação e um controle negativo do mesmo lote passou na comparação computacional (`CONTROL_BELOW_SAMPLE` ou `CONTROL_NOT_DETECTED`). Os candidatos continuam para revisão humana e pedem ensaio molecular independente |

O `evidence_report.md` e o painel mostram `CANDIDATOS_PARA_REVISAO` para `REVIEW` e `DETECTED` e `SEM_CANDIDATOS_PARA_REVISAO` para `NO_SIGNAL`. Uma amostra rodada sozinha nunca passa de `REVIEW`. Como ler cada campo e cada estado: [docs/uso-e-bancos.md#resultados-e-interpretação](docs/uso-e-bancos.md#resultados-e-interpretação).

## Limitações e estado da validação

- O pipeline foi testado em **dados sintéticos**: referências exatas, semente fixa e nenhum erro de sequenciamento. Esses testes mostram que o código funciona. **A sensibilidade, a especificidade e a taxa de falsos candidatos em amostras reais ainda não foram medidas.**
- Uma configuração anterior foi testada em 27 bibliotecas sintéticas e reprovou no critério de aceite G0.8. Esse resultado continua registrado e não foi refeito com esta versão.
- Um hit de similaridade depende do que está no banco. Um banco só de vírus não descarta sequências do hospedeiro, contaminantes ou vírus próximos que não são o alvo. Use painel de competição e controles quando isso importar.
- Candidatos espúrios são possíveis. Não encontrar candidatos não prova que o vírus esteja ausente.
- RAM, disco e tempo dependem da biblioteca, do banco e do montador. O diagnóstico do ambiente (`bash bundle/run.sh test-env`) mostra a memória utilizável e o espaço livre onde ficam os dados, os temporários e o ambiente, e avisa abaixo de 45 GB livres para dados (o caso medido: 300.000 pares, cerca de 30 milhões de HSPs).

Detalhes em [docs/validacao.md](docs/validacao.md).

## Programas relacionados

- **Gene-In Desktop** (instalador para Windows, em preparação): roda este pipeline numa distribuição WSL2 administrada pelo aplicativo. O motor dele é um build próprio (`2.0.2+desktop`), com funções extras (evidência graduada, montador Builder); ao usá-lo, cite a versão e o commit do Desktop.
- **Gene-In Builder** (MIT): filtro de hospedeiro e de contaminantes e montagem com MEGAHIT, cuja saída pode ser passada ao Gene-In. No Desktop é um montador opcional integrado; com este repositório, passe a pasta de saída com `genein run --builder-dir`. Contigs, fragmentos e leituras não montadas (inteiras, a partir de 20 pb) são buscados; os fragmentos restritos (< 50 pb) são só contados.

## Citação

> Groth, A. *Gene-In: recovery and review of candidate viral sequences from sequencing reads.* Versão 2.1.0, 2026. https://github.com/AlexgrothViro/Gene-In

Registre o commit exato usado (`bash bundle/run.sh genein --version`), os bancos e os parâmetros. No ZIP, sem a pasta `.git`, o commit fica na primeira linha de `SOURCE_COMMIT`, gravada por `scripts/ops/build_release.py`. A versão do programa é 2.1.0 (`pyproject.toml`, `RELEASE.json`); o arquivo `VERSION` (`2.0.0-alpha.2`) identifica o contrato de resultados Evidence, não o programa. Os metadados estruturados estão em [CITATION.cff](CITATION.cff), e há um texto de métodos sugerido em [docs/citacao.md](docs/citacao.md). Cite também as ferramentas de terceiros (fastp, SPAdes, Velvet, BLAST+, Bowtie2, samtools).

## Problemas

Relate problemas e dúvidas em [GitHub Issues](https://github.com/AlexgrothViro/Gene-In/issues). Inclua a saída de `bash bundle/run.sh test-env` e o arquivo `execution.json` da execução. Problemas de segurança: veja [SECURITY.md](SECURITY.md). Contribuições: [CONTRIBUTING.md](CONTRIBUTING.md) e [Código de Conduta](CODE_OF_CONDUCT.md).

## Licença

Copyright © 2026 Alexsander Groth. O Gene-In é software livre sob a [GNU General Public License v3.0 ou posterior](LICENSE). Componentes de terceiros mantêm suas próprias licenças; veja [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
