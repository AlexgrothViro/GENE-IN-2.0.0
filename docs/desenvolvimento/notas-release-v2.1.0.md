# Gene-In 2.1.0

Gene-In recovers **candidate viral sequences** from sequencing reads and organizes them for **human review**: quality control (fastp), optional host filtering (Bowtie2), assembly (Velvet, SPAdes, metaSPAdes, or all three with MULTI), recovery of 20–100 bp fragments and reads, BLAST against a database you choose, and an evidence report with provenance. It does not assign origin, species or diagnosis. See the [README](https://github.com/AlexgrothViro/Gene-In#readme).

Version 2.0.2 was not archived because a pre-release audit found the problems fixed here.

## In this release

- **Decision rules (scientific revision `scientific_review_20261202_v1`, profile `open-analysis` 3.1).** A pre-release audit with a synthetic "dirty" sample (host, bacteria and a virus 5% divergent) showed that a negative control was reported `DETECTED`, with bases "covered" by accidental 12–20 bp hits, and that clean viral contigs were labelled `NON_TARGET_BEST` or `AMBIGUOUS`. Now:
  - competition rejects a target only when a non-target covers *more* of the query (one-sided rule); with no competing hit, a target is specific only if the database contains host, contaminant, near-neighbour or vector sequences; when the bitscore favours the target but the competitor covers more of the query, the status is `NOT_EVALUATED` with `SCORE_COVERAGE_CRITERIA_NOT_MET`, and a non-target only slightly ahead is a tie (`AMBIGUOUS`), as in Gene-In Desktop; reference coverage without coordinates is `null` (not measured) instead of 0, also as in the Desktop;
  - loci never mix hits whose best match is a non-target, or hits shorter than 50 bp, with the others;
  - hits shorter than 20 bp and hits whose best match is a non-target are listed as exploratory and never count toward the verdict or the main coverage;
  - three levels: `NO_SIGNAL`, `REVIEW` (candidates for review) and `DETECTED`, a contract code that does not mean a virus was detected: the sample qualifies (one target-specific locus of at least 150 bp, or two loci on the same reference adding up to 150 bp) and a negative control in the same batch passed the computational comparison; the candidates still need human review and an independent assay. A sample run on its own stays at `REVIEW`, and so does one backed only by unassembled or rescued reads without two independent templates;
  - the read-support threshold is 2 independent templates (was 3 in the profile, unused before).
- **Gene-In Builder input:** `genein run --builder-dir` takes an output folder of [Gene-In Builder](https://github.com/AlexgrothViro/genein-builder) 1.0.0, 1.0.1 or 1.0.2 (contigs, fragments and unassembled reads, whole from 20 bp; above 250,000 unassembled reads none is collected and the report says so). Its restricted fragments (< 50 bp) are counted but not searched.
- **Security:** the local dashboard requires a per-start session key and refuses requests from other web sites; importing a FASTQ whose name contains shell or make syntax can no longer run commands.
- **Resources:** SPAdes and metaSPAdes always get a memory limit that fits the machine; temporary files stay with the run; remapping no longer writes a SAM of every read; free space is checked before large downloads.
- **Robustness:** bad inputs are refused before anything is written; closing the terminal stops a run; an interrupted database build leaves the previous database intact.
- **Licence and documentation:** GNU GPL v3.0 or later; documentation in English and Portuguese.
- Experimental and validation runs only: thresholds can be overridden explicitly (`--allow-modified-params` or `GENEIN_ALLOW_TEST_PARAMS=1`); such runs are labelled `EXPERIMENTAL_UNFROZEN_TEST`.

## Versions

- Software: **2.1.0** (`genein --version` also prints the commit).
- The `VERSION` file (`2.0.0-alpha.2`) names the format of the Evidence result contract, not the program. 2.1.0 adds fields and the `REVIEW` level without invalidating earlier runs, which keep their own scientific revision and profile.

## Validation status

The pipeline has been tested on **synthetic data only**. Sensitivity, specificity and false-candidate rates on real samples have **not** been measured. A historical 27-library evaluation of an earlier configuration failed its G0.8 gate and has not been re-run. The earlier internal evaluation was run on a commit that was not published; this release is the code published here, not that commit.

## Install

Linux x86_64 or Windows with WSL2: see [Installation](https://github.com/AlexgrothViro/Gene-In#installation). Download the source ZIP below or clone the repository.

## Cite

Groth, A. *Gene-In: recovery and review of candidate viral sequences from sequencing reads.* Version 2.1.0, 2026. Record the commit, databases and parameters of each run.
