# Gene-In

[![Engineering tests](https://github.com/AlexgrothViro/GENE-IN-2.0.0/actions/workflows/engineering-tests.yml/badge.svg)](https://github.com/AlexgrothViro/GENE-IN-2.0.0/actions/workflows/engineering-tests.yml)
[![License: GPL v3](https://img.shields.io/badge/License-GPLv3-blue.svg)](LICENSE)
![Platform](https://img.shields.io/badge/platform-Linux%20%7C%20WSL2-lightgrey)
![Version](https://img.shields.io/badge/version-2.0.2-informational)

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
4. **Fragmentos curtos e resgate de leituras.** Os pedaços de montagem com 20–100 pb são reunidos e buscados com `blastn-short`. As leituras pós-QC são buscadas diretamente ("resgate") em três casos: quando há leituras de 20–100 pb após o QC, quando a montagem falha ou quando o maior contig tem menos de 200 pb. A opção `--rescue-mode` força o resgate. Assim o sinal não se perde quando a montagem rende pouco.
5. **Busca por similaridade.** Contigs, fragmentos e leituras resgatadas formam um único conjunto de queries. Cada query guarda sua origem e seu hash. O conjunto é buscado com `blastn` e `blastn-short` contra um banco preparado com `makeblastdb` e com um manifesto de hashes.
6. **Evidence.** Os HSPs são agrupados em loci por referência. A cobertura é a união das posições alinhadas. Duas verificações são opcionais: o suporte por leituras (remapeamento com Bowtie2/samtools) e a competição com referências alternativas (painel "decoy"). A amostra recebe o rótulo `CANDIDATOS_PARA_REVISAO` ou `SEM_CANDIDATOS_PARA_REVISAO`.
7. **Exportação.** Saem um FASTA, a tabela completa de hits, um resumo com uma linha por candidato, a proveniência, os logs e um relatório em Markdown/JSON.

O painel e a linha de comando chamam os mesmos scripts. A organização dos diretórios está em [docs/arquitetura.md](docs/arquitetura.md).

## Instalação

Plataformas suportadas: **Linux x86_64** ou **Windows x86_64 com WSL2/Ubuntu**. macOS e ARM não são suportados. A primeira instalação precisa de internet. Ela cria um ambiente conda fixado, por padrão em `~/.gene-in-bundle` (para mudar, defina `GENEIN_BUNDLE_DIR`). Depois de instalar, não mova a pasta da fonte.

```bash
git clone https://github.com/AlexgrothViro/GENE-IN-2.0.0.git
cd GENE-IN-2.0.0
bash bundle/install_wsl.sh       # instala fastp, BLAST+, Bowtie2, SPAdes, Velvet, ...
bash bundle/run.sh test-env      # confere o ambiente
```

No Windows: extraia o pacote numa pasta permanente, execute `INSTALAR_GENEIN.bat` e depois `ABRIR_GENEIN.bat`. Pré-requisitos, pastas de dados separadas e solução de problemas estão em [docs/installation-reproducibility.md](docs/installation-reproducibility.md).

## Demonstração rápida

Nem a fonte nem o pacote trazem banco de referência ou leituras de exemplo. A demonstração baixa do NCBI uma referência pequena de teschovírus suíno (PTV) e simula 2.000 pares de leituras a partir dela:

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

`bash bundle/run.sh db-list` lista os perfis NCBI incluídos. Cada banco ganha um `.db-manifest.json` com os hashes e as versões das ferramentas usadas para criá-lo. O `genein run` recusa um banco sem esse arquivo. Guarde o FASTA, a consulta e a data de cada banco usado. Detalhes em [docs/uso-e-bancos.md](docs/uso-e-bancos.md).

## Executar uma análise

**Painel.** Rode `bash run_linux.sh` (ou `ABRIR_GENEIN.bat`) e abra o endereço `127.0.0.1` que aparecer no terminal. Depois:

1. Em **Nova análise → Banco**, selecione ou prepare um banco.
2. Escolha as leituras de uma amostra e o montador (ou MULTI).
3. Opcional: informe adaptadores, um índice de hospedeiro, um painel decoy ou o remapeamento.
4. Leia o estado, os avisos e o suporte, e então exporte os candidatos.

O painel atende só em 127.0.0.1. Para encerrar, use Ctrl+C. As ferramentas do painel estão descritas em [docs/painel-e-opcoes.md](docs/painel-e-opcoes.md).

**Linha de comando.** Toda análise passa por `bash bundle/run.sh genein run`:

| Opção | Para que serve |
|---|---|
| `--sample` com `--r1/--r2`, `--single` ou `--contigs` | Uma amostra: leituras pareadas, leituras single-end ou contigs já montados |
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

Comprimento da leitura, do candidato e do HSP são medidas diferentes. Sequências idênticas repetidas não são moléculas independentes. A cobertura é contada por referência; não some referências diferentes como se fossem um só genoma. Como ler cada campo e cada estado: [docs/uso-e-bancos.md#resultados-e-interpretação](docs/uso-e-bancos.md#resultados-e-interpretação).

## Limitações e estado da validação

- O pipeline foi testado em **dados sintéticos**: referências exatas, semente fixa e nenhum erro de sequenciamento. Esses testes mostram que o código funciona. **A sensibilidade, a especificidade e a taxa de falsos candidatos em amostras reais ainda não foram medidas.**
- Uma configuração anterior foi testada em 27 bibliotecas sintéticas e reprovou no critério de aceite G0.8. Esse resultado continua registrado e não foi refeito com esta versão.
- Um hit de similaridade depende do que está no banco. Um banco só de vírus não descarta sequências do hospedeiro, contaminantes ou vírus próximos que não são o alvo. Use painel de competição e controles quando isso importar.
- Candidatos espúrios são possíveis. Não encontrar candidatos não prova que o vírus esteja ausente.
- RAM, disco e tempo dependem da biblioteca, do banco e do montador. O diagnóstico do ambiente avisa quando há menos de 45 GB livres; esse número vem de uma amostra de 300.000 pares que gerou cerca de 30 milhões de HSPs.

Detalhes em [docs/validacao.md](docs/validacao.md).

## Citação

> Groth, A. *Gene-In: recovery and review of candidate viral sequences from sequencing reads.* Versão 2.0.2, 2026. https://github.com/AlexgrothViro/GENE-IN-2.0.0

Registre o commit exato usado (`bash bundle/run.sh genein --version`), os bancos e os parâmetros. Os metadados estruturados estão em [CITATION.cff](CITATION.cff), e há um texto de métodos sugerido em [docs/citacao.md](docs/citacao.md). Cite também as ferramentas de terceiros (fastp, SPAdes, Velvet, BLAST+, Bowtie2, samtools).

## Problemas

Relate problemas e dúvidas em [GitHub Issues](https://github.com/AlexgrothViro/GENE-IN-2.0.0/issues). Inclua a saída de `bash bundle/run.sh test-env` e o arquivo `execution.json` da execução.

## Licença

Copyright © 2026 Alexsander Groth. O Gene-In é software livre sob a [GNU General Public License v3.0 ou posterior](LICENSE). Componentes de terceiros mantêm suas próprias licenças; veja [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
