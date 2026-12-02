# Gene-In 2.0.2

Gene-In recovers **candidate viral sequences** from sequencing reads and organizes them for **human review**: quality control (fastp), optional host filtering (Bowtie2), assembly (Velvet, SPAdes, metaSPAdes, or all three with MULTI), recovery of 20–100 bp fragments and reads, BLAST against a database you choose, and an evidence report with provenance. It does not assign origin, species or diagnosis. See the [README](https://github.com/AlexgrothViro/Gene-In#readme).

## In this release

- First public release under the **GNU GPL v3.0 or later**. Earlier copies keep the license they were distributed with.
- Documentation rewritten (English and Portuguese).
- Security: the local dashboard now requires a per-start session key and refuses requests from other web sites; importing a FASTQ whose name contains shell or make syntax can no longer run commands.
- Resources: SPAdes and metaSPAdes always get a memory limit that fits the machine; temporary files stay with the run; remapping no longer writes a SAM of every read; free space is checked before large downloads.
- Robustness: bad inputs are refused before anything is written; closing the terminal stops a run; an interrupted database build leaves the previous database intact.
- New input: `genein run --builder-dir` takes an output folder of [Gene-In Builder](https://github.com/AlexgrothViro/genein-builder) 1.0.0 or 1.0.1 (contigs, fragments and unassembled reads, whole from 20 bp; above 250,000 unassembled reads none is collected and the report says so). Its restricted fragments (< 50 bp) are counted but not searched.
- Experimental and validation runs only: thresholds can be overridden explicitly (`--allow-modified-params` or `GENEIN_ALLOW_TEST_PARAMS=1`); such runs are labelled `EXPERIMENTAL_UNFROZEN_TEST`. The public default is unchanged.

## Versions

- Software: **2.0.2** (`genein --version` also prints the commit).
- The `VERSION` file (`2.0.0-alpha.2`) is the version of the Evidence result contract, not of the program.
- Scientific parameters, profiles and the Evidence contract are unchanged from the 2.0.2 line.

## Validation status

The pipeline has been tested on **synthetic data only**. Sensitivity, specificity and false-candidate rates on real samples have **not** been measured. A historical 27-library evaluation of an earlier configuration failed its G0.8 gate. The earlier internal evaluation was run on a commit that was not published; this DOI points to the code published here.

## Install

Linux x86_64 or Windows with WSL2: see [Installation](https://github.com/AlexgrothViro/Gene-In#installation). Download the source ZIP below or clone the repository.

## Cite

Groth, A. *Gene-In: recovery and review of candidate viral sequences from sequencing reads.* Version 2.0.2, 2026. DOI: (added by Zenodo). Record the commit, databases and parameters of each run.
