#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Check the actual Bowtie2 index against the declared FASTA and BLAST loci."""
from __future__ import annotations

import argparse
import hashlib
import subprocess
import tempfile
from pathlib import Path

try:
    from .common import read_fasta, read_tsv, parse_intervals, sha256_file, write_json_atomic
except ImportError:
    from common import read_fasta, read_tsv, parse_intervals, sha256_file, write_json_atomic


def index_sequence(sequence: str) -> str:
    # Bowtie2 stores ambiguous reference bases as N. Do not claim identity of
    # the original ambiguity codes: compare the sequences the mapper can use.
    return ''.join(base if base in 'ACGT' else 'N' for base in sequence.upper())


# A remapping reference is a curated panel, not a genome collection. The caps keep a
# wrong file (or a hostile one) from exhausting memory while it is read twice.
MAX_REFERENCE_BYTES = 2 * 1024**3
MAX_REFERENCE_SEQUENCES = 200_000
# bowtie2-inspect writes the whole index back as FASTA; a stuck call must not hang the job.
INSPECT_TIMEOUT_SECONDS = 1800


def operand(path: str) -> str:
    """Keep a path that starts with '-' from being read as an option."""
    return f'./{path}' if path.startswith('-') else path


def validate_managed_panel_pair(reference, index, competition_db, competition_labels):
    """A generated panel uses one identifier namespace for both indexes."""
    reference = Path(reference).resolve()
    index = Path(index).resolve()
    for panel in (reference.parent, index.parent.parent):
        expected_reference = panel / "panel.fa"
        expected_index = panel / "bowtie2" / "panel"
        if not (panel / "panel_manifest.json").is_file():
            continue
        if reference != expected_reference and index != expected_index:
            continue
        if (reference != expected_reference or index != expected_index
                or not competition_db or Path(competition_db).resolve() != panel / "blast" / "panel"
                or not competition_labels or Path(competition_labels).resolve() != panel / "labels.tsv"):
            raise ValueError(f"Use o mesmo painel '{panel.name}' na comparação competitiva e no remapeamento.")


def validate(index: str, reference: str, loci_path: str | None) -> dict:
    size = Path(reference).stat().st_size
    if size > MAX_REFERENCE_BYTES:
        raise ValueError(f'reference FASTA is larger than {MAX_REFERENCE_BYTES} bytes; use the curated panel, not a genome collection')
    reference_sequences = read_fasta(reference)
    if len(reference_sequences) > MAX_REFERENCE_SEQUENCES:
        raise ValueError(f'reference FASTA has more than {MAX_REFERENCE_SEQUENCES} sequences')
    if not reference_sequences or any(not seq for seq in reference_sequences.values()):
        raise ValueError('reference FASTA is empty or contains an empty sequence')
    with tempfile.TemporaryDirectory(prefix='genein-index-check-') as temp:
        inspected = Path(temp) / 'index.fa'
        with inspected.open('w') as handle:
            subprocess.run(['bowtie2-inspect', operand(index)], stdout=handle, check=True,
                           timeout=INSPECT_TIMEOUT_SECONDS)
        indexed = read_fasta(inspected)
    if set(reference_sequences) != set(indexed):
        raise ValueError('reference FASTA and Bowtie2 index have different sequence IDs')
    for name, sequence in reference_sequences.items():
        if index_sequence(sequence) != indexed[name].upper():
            raise ValueError(f'reference FASTA and Bowtie2 index sequence mismatch: {name}')
    loci = read_tsv(loci_path) if loci_path else []
    for locus in loci:
        name = locus['sseqid']
        if name not in reference_sequences:
            raise ValueError(f"locus {locus['locus_id']} references unknown sequence {name}")
        length = len(reference_sequences[name])
        if locus.get('reference_length') and int(locus['reference_length']) != length:
            raise ValueError(f"locus {locus['locus_id']} reference length differs from FASTA/index")
        intervals = parse_intervals(locus['reference_intervals'])
        if not intervals or any(left < 1 or right < left or right > length for left, right in intervals):
            raise ValueError(f"locus {locus['locus_id']} interval outside reference bounds")
    return {
        'status': 'VALIDATED', 'index_prefix': str(Path(index).resolve()),
        'reference_fasta': str(Path(reference).resolve()), 'reference_sha256': sha256_file(reference),
        'comparison': 'IDs and full indexed sequences; non-ACGT FASTA bases normalized to N',
        'locus_count': len(loci),
        'sequences': {name: {'length': len(seq), 'indexed_sequence_sha256': hashlib.sha256(index_sequence(seq).encode()).hexdigest()} for name, seq in reference_sequences.items()},
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--index', required=True)
    parser.add_argument('--reference', required=True)
    parser.add_argument('--loci')
    parser.add_argument('--out', required=True)
    args = parser.parse_args()
    write_json_atomic(args.out, validate(args.index, args.reference, args.loci))


if __name__ == '__main__':
    main()
