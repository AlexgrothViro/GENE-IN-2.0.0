# Gene-In

> A partir da [v2.1.0](https://github.com/AlexgrothViro/Gene-In/releases/tag/v2.1.0), o repositório oficial é [AlexgrothViro/Gene-In](https://github.com/AlexgrothViro/Gene-In).

[![Engineering tests](https://github.com/AlexgrothViro/Gene-In/actions/workflows/engineering-tests.yml/badge.svg)](https://github.com/AlexgrothViro/Gene-In/actions/workflows/engineering-tests.yml)
[![License: GPL-3.0-or-later](https://img.shields.io/badge/License-GPL--3.0--or--later-blue.svg)](LICENSE)
![Platform](https://img.shields.io/badge/platform-Linux%20%7C%20WSL2-lightgrey)
![Version](https://img.shields.io/badge/version-2.1.0-informational)

[Português](README.pt-BR.md) · [Documentation (PT)](docs/README.md) · [Citation](#citation)

## What is Gene-In?

Gene-In is a pipeline with a local web dashboard. It recovers **candidate viral sequences** from sequencing reads and organizes them for **human review**. It runs quality control, optional host filtering, assembly and BLAST against a reference database that you choose. It then reports every sequence that aligned, with the evidence behind it and a record of where it came from.

Gene-In is built for fragmented data, as in degraded or low-coverage samples. Besides assembled contigs, it keeps short pieces of **20–100 bp** and can search post-QC reads directly when assembly gives little. Gene-In does not decide origin, species or diagnosis. A hit is a candidate to be checked, not a confirmation. The host and the database are your choice: swine and picornaviruses are only the model case used in testing.

## Contents

- [How it works](#how-it-works)
- [Installation](#installation)
- [Quickstart demo](#quickstart-demo)
- [Building a reference database](#building-a-reference-database)
- [Running an analysis](#running-an-analysis)
- [Outputs](#outputs)
- [Limitations and validation status](#limitations-and-validation-status)
- [Related software](#related-software)
- [Citation](#citation) · [Issues](#issues) · [License](#license)

## How it works

```mermaid
flowchart LR
    F[FASTQ reads<br/>or contigs] --> Q[QC<br/>fastp]
    Q --> H[Host filter<br/>Bowtie2, optional]
    H --> A[Assembly<br/>Velvet / SPAdes / metaSPAdes]
    H --> S[Read rescue<br/>post-QC reads]
    A --> X[Short fragments<br/>20–100 bp]
    A --> U[Candidate queries<br/>with provenance]
    X --> U
    S --> U
    U --> B[BLAST<br/>blastn / blastn-short]
    B --> E[Evidence<br/>loci, support, competition]
    E --> R[Report and export<br/>for human review]
```

1. **Quality control.** fastp trims and filters the reads. Pass the real library adapters when you know them, because automatic detection can fail on molecules shorter than the read.
2. **Host filtering (optional).** Bowtie2 removes reads that map to a host index that you provide. It is off unless you turn it on.
3. **Assembly.** You can use Velvet, SPAdes or metaSPAdes. The `assembly-consensus` profile (**MULTI**) runs all three and keeps every contig, recording which assembler produced it. It is a union of the outputs, not a base-level consensus.
4. **Short fragments and read rescue.** Assembly pieces of 20–100 bp are collected and searched with `blastn-short`. Post-QC reads are searched directly ("read rescue") in three cases: there are post-QC reads of 20–100 bp, assembly fails, or the longest contig is under 200 bp. `--rescue-mode` forces it. The aim is to keep short evidence searchable when assembly gives little; how much this recovers on real samples has not been measured.
5. **Similarity search.** Contigs, fragments and rescued reads are merged into one set of queries. Each query keeps its origin and hash. The set is searched with `blastn` and `blastn-short` against a database prepared with `makeblastdb` and a manifest of hashes.
6. **Evidence.** Each query is first compared across the database (competition with host, contaminant and related references when the database has them). HSPs are then grouped into loci per reference, never mixing hits whose best match is a non-target or that are shorter than 20 bp with the others; those stay in a separate exploratory list. Coverage is the union of aligned positions of the remaining loci. Read support (remapping with Bowtie2/samtools) is optional. The sample gets one of three levels, below.
7. **Export.** You get a FASTA, the full hit table, one summary row per candidate, provenance, logs and a Markdown/JSON report.

The dashboard and the command line call the same scripts. Directory layout: [docs/arquitetura.md](docs/arquitetura.md) (PT).

## Installation

Supported platforms: **Linux x86_64**, or **Windows x86_64 with WSL2/Ubuntu**. macOS and ARM are not supported. The first install needs internet. It creates a pinned conda environment, by default in `~/.gene-in-bundle` (set `GENEIN_BUNDLE_DIR` to change it). Leave the source folder where it is after you install.

What you need:

- **Disk:** about 6 GB free for the environment, plus room for databases and results. For a sample the size of 300,000 read pairs, the environment check asks for 45 GB free.
- **Memory:** assembly needs at least 2 GiB of free memory. SPAdes and metaSPAdes get a memory limit (`-m`) equal to the free memory minus 1 GiB, so we suggest 8 GB of RAM or more. Under WSL2 the Linux machine gets, by default, half of the Windows RAM; change it with `memory=` in `.wslconfig`.

`bundle/install_wsl.sh` works on any Linux x86_64; the name is historical.

```bash
git clone https://github.com/AlexgrothViro/Gene-In.git
cd Gene-In
bash bundle/install_wsl.sh       # installs fastp, BLAST+, Bowtie2, SPAdes, Velvet, ...
bash bundle/run.sh test-env      # checks the environment
```

On Windows, with WSL2: download the ZIP of the latest version from [Releases](https://github.com/AlexgrothViro/Gene-In/releases), or clone the repository, into a permanent folder; then run `INSTALAR_GENEIN.bat` and `ABRIR_GENEIN.bat` from it. There is also an installer-based app, [Gene-In Desktop](#related-software). Prerequisites, separate data folders and troubleshooting: [docs/installation-reproducibility.md](docs/installation-reproducibility.md) (PT).

## Quickstart demo

Neither the source nor the package includes a reference database or example reads. The demo downloads the porcine teschovirus (PTV) sequences from NCBI and simulates 2,000 read pairs from one of them: the first whose title says "complete genome" (it prints which one). NCBI's order can change, so the chosen sequence can differ between installations:

```bash
bash bundle/run.sh db DB=ptv                 # download the PTV reference and build BLAST + Bowtie2 indexes
bash bundle/run.sh demo DB=ptv               # write data/raw/DEMO_R1.fastq.gz and DEMO_R2.fastq.gz
bash bundle/run.sh genein run \
  --sample DEMO --r1 "$PWD/data/raw/DEMO_R1.fastq.gz" --r2 "$PWD/data/raw/DEMO_R2.fastq.gz" \
  --blast-db "$PWD/blastdb/ptv" --output-root "$HOME/genein-demo" \
  --analysis-profile assembly-consensus --evidence-v2 --threads 2
```

The demo reads are simulated from the same reference that is in the database. Recovering them shows that the installation works; it says nothing about sensitivity. The `--output-root` directory must not exist yet, and it must be outside the source folder.

## Building a reference database

Choose the database for the question you are asking. To build it from your own FASTA (the indexes can live outside the source folder):

```bash
bash bundle/run.sh db DB=my_db REF_FASTA=/data/reference.fa \
  BLAST_DB=/data/blastdb/my_db BOWTIE2_INDEX=/data/bowtie2/my_db
```

`bash bundle/run.sh db-list` lists the built-in NCBI profiles. A query that returns more than 20,000 sequences stops and asks for `DB_RETMAX=<n>` or `DB_ALLOW_LARGE=1`. Every database gets a `.db-manifest.json` with its hashes and the tool versions used to build it. `genein run` refuses a database without one. Keep the FASTA, the query and the date of each database you use. Details: [docs/uso-e-bancos.md](docs/uso-e-bancos.md) (PT).

## Running an analysis

**Dashboard.** Run `bash run_linux.sh` (or `ABRIR_GENEIN.bat`) and open the full address it prints (`http://127.0.0.1:8000/?t=...`). The `t=` part is a session key that changes at each start: other web sites open in the same browser cannot use the dashboard. Then:

1. Under **New analysis → Database**, select or prepare a database.
2. Choose the reads of one sample and an assembler (or MULTI).
3. Optional: enter adapters, a host index, a decoy panel or remapping.
4. Read the status, warnings and support, then export the candidates.

The dashboard serves on 127.0.0.1 only. Stop it with Ctrl+C; closing the terminal also stops a running analysis. A tour of the tools: [docs/painel-e-opcoes.md](docs/painel-e-opcoes.md) (PT).

**Command line.** Every analysis goes through `bash bundle/run.sh genein run`:

| Option | Purpose |
|---|---|
| `--sample` with `--r1/--r2`, `--single`, `--contigs` or `--builder-dir` | One sample: paired reads, single-end reads, contigs or prepared Gene-In Builder output folder (`1.0.0`–`1.0.2`) |
| `--batch-manifest lote.tsv` | Several samples with their controls (positive/negative), from a TSV file |
| `--blast-db PREFIX` | Prepared database (needs `PREFIX.db-manifest.json`) |
| `--output-root DIR` | New output directory, outside the source folder |
| `--analysis-profile assembly-consensus` | MULTI (Velvet + SPAdes + metaSPAdes) |
| `--analysis-profile default --assembler spades` | A single assembler: `velvet`, `spades` or `metaspades` |
| `--host-index PREFIX --host-name NAME` | Turns on host filtering with a Bowtie2 index |
| `--composite-db`, `--subject-labels` | Competition against a labelled panel of targets and non-targets |
| `--threads N`, `--evidence-v2` | Threads; also export the Evidence artifacts for a single sample (always on for batches) |

`bash bundle/run.sh genein run --help` lists all options. Usage examples for each input type: [docs/uso-e-bancos.md](docs/uso-e-bancos.md) (PT).

## Outputs

| File | Content |
|---|---|
| `candidate_sequences.fa` | Sequences that aligned to the database |
| `candidate_sequences.tsv` | Full table: one row per alignment (query, reference, BLAST task) |
| `candidate_summary.tsv` | One row per candidate: best hit (highest bitscore), lowest e-value, taxon and reference description |
| `candidate_queries.json` | Every query searched, with origin and hash, including those with no hit |
| `evidence_report.md`, `sample_evidence.json` | Status, loci, coverage, support, competition and warnings |
| `execution.json` | Technical record of the run: version, commit, parameters and final state |

Read length, candidate length and HSP length are different measures. Repeated identical sequences are not independent molecules. Coverage is per reference; do not add up different references as if they were one genome.

| Level (`evidence_level`) | When |
|---|---|
| `NO_SIGNAL` | No locus of at least 20 bp whose best match is a target. Short or non-target hits, if any, are listed in `exploratory_candidates` |
| `REVIEW` | Candidates for review, but the sample does not qualify (one target-specific locus of at least 150 bp, or two loci on the same reference adding up to 150 bp), or no negative control in the batch passed the computational comparison, or the only evidence is unassembled/rescued reads without 2 independent templates |
| `DETECTED` | Contract code, not a detection of a virus. The sample meets the qualification rule and a negative control in the same batch passed the computational comparison (`CONTROL_BELOW_SAMPLE` or `CONTROL_NOT_DETECTED`). The candidates are still for human review and need an independent molecular assay |

`evidence_report.md` and the dashboard show `CANDIDATOS_PARA_REVISAO` for `REVIEW` and `DETECTED` and `SEM_CANDIDATOS_PARA_REVISAO` for `NO_SIGNAL`. A single sample run on its own is never above `REVIEW`. How to read each field and status: [docs/uso-e-bancos.md#resultados-e-interpretação](docs/uso-e-bancos.md#resultados-e-interpretação) (PT).

## Limitations and validation status

- The pipeline has been tested on **synthetic data**: exact references, a fixed seed and no sequencing errors. These tests show that the code paths work. **Sensitivity, specificity and false-candidate rates on real samples have not been measured yet.**
- An earlier configuration was tested on 27 synthetic libraries and failed its G0.8 acceptance gate. That result is kept on record and has not been re-run with this version.
- A similarity hit depends on what is in the database. A database with only viruses cannot rule out host, contaminant or related non-target sequences. Use a competition panel and controls when it matters.
- Spurious candidates are possible. Finding no candidates does not prove a virus is absent.
- RAM, disk space and run time depend on the library, the database and the assembler. The environment check (`bash bundle/run.sh test-env`) shows usable memory and free space where data, temporary files and the environment live, and warns below 45 GB free for data (the measured case: 300,000 read pairs, about 30 million HSPs).

Details: [docs/validacao.md](docs/validacao.md) (PT).

## Related software

- **Gene-In Desktop** (Windows installer, in preparation): runs this pipeline in a WSL2 distribution that the app manages. Its engine is a separate build (`2.0.2+desktop`) with extra features (graded evidence, the Builder assembler); cite the Desktop version and commit when you use it.
- **Gene-In Builder** (MIT): host and contaminant filtering plus MEGAHIT assembly, whose output can be passed to Gene-In. Integrated in the Desktop as an optional assembler; with this repository, pass its output folder with `genein run --builder-dir`. Contigs, fragments and unassembled reads (whole, from 20 bp) are searched; the restricted fragments (< 50 bp) are only counted.

## Citation

> Groth, A. *Gene-In: recovery and review of candidate viral sequences from sequencing reads.* Version 2.1.0, 2026. https://github.com/AlexgrothViro/Gene-In

Include the exact commit you used (`bash bundle/run.sh genein --version`), the databases and the parameters. In a ZIP without the `.git` folder, the commit is the first line of `SOURCE_COMMIT`, written by `scripts/ops/build_release.py`. The program version is 2.1.0 (`pyproject.toml`, `RELEASE.json`); the `VERSION` file (`2.0.0-alpha.2`) names the Evidence results contract, not the program. Structured metadata: [CITATION.cff](CITATION.cff). Suggested Methods text: [docs/citacao.md](docs/citacao.md) (PT). Cite the third-party tools (fastp, SPAdes, Velvet, BLAST+, Bowtie2, samtools) as well.

## Issues

Report problems and questions on [GitHub Issues](https://github.com/AlexgrothViro/Gene-In/issues). Include the output of `bash bundle/run.sh test-env` and the run's `execution.json` file. Security problems: see [SECURITY.md](SECURITY.md). Contributions: [CONTRIBUTING.md](CONTRIBUTING.md) and [Code of Conduct](CODE_OF_CONDUCT.md).

## License

Copyright © 2026 Alexsander Groth. Gene-In is free software under the [GNU General Public License v3.0 or later](LICENSE). Third-party components keep their own licenses; see [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
