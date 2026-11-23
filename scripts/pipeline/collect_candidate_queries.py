#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Union assembled sequences and short/read rescue queries with provenance.

Contig IDs are preserved for assembly concordance. Additional exact sequences
reuse an existing query; no reverse complement conversion changes coordinates.
Read occurrence counts are provenance, never independent-template support.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lib"))
from input_validation import iter_fasta, iter_fastq
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "evidence"))
from common import sha256_file, write_json_atomic, write_text_atomic


SHORT_READ_MIN_LEN = 20
SHORT_READ_MAX_LEN = 100


def collect(contigs: Path, short_fasta: Path | None = None,
            fastqs: list[Path] | None = None, rescue_fasta: Path | None = None,
            rescue_candidates: Path | None = None):
    sequences = {}
    sequence_to_id = {}
    metadata = {}
    inputs = []

    def add(name, sequence, kind, preserve_id=False):
        sequence = sequence.upper()
        if not sequence or set(sequence) - set("ACGTRYSWKMBDHVN"):
            raise ValueError(f"Invalid nucleotide query: {name}")
        digest = hashlib.sha256(sequence.encode("ascii")).hexdigest()
        query_id = name if preserve_id else sequence_to_id.get(sequence, f"gir_{digest}")
        if query_id in sequences and sequences[query_id] != sequence:
            raise ValueError(f"Query ID collision: {query_id}")
        sequences[query_id] = sequence
        sequence_to_id.setdefault(sequence, query_id)
        entry = metadata.setdefault(query_id, {"length_bp": len(sequence),
            "sequence_sha256": digest, "source_counts": {}})
        entry["source_counts"][kind] = entry["source_counts"].get(kind, 0) + 1

    def fasta(path, kind, preserve_id=False):
        digest = hashlib.sha256()
        for name, sequence in iter_fasta(path, allow_empty=True, digest=digest):
            add(name, sequence, kind, preserve_id)
        inputs.append({"path": str(path.resolve()), "kind": kind, "sha256": digest.hexdigest()})

    fasta(contigs, "contig", True)
    if short_fasta is not None:
        fasta(short_fasta, "assembled_short")
    per_file_length_stats = []
    total_reads_all = 0
    accepted_reads_all = 0
    discarded_reads_all = 0
    below_min_all = 0
    above_max_all = 0
    for path in fastqs or []:
        digest = hashlib.sha256()
        file_total = 0
        file_accepted = 0
        file_below = 0
        file_above = 0
        for name, sequence in iter_fastq(path, digest=digest):
            file_total += 1
            seq_len = len(sequence)
            if seq_len < SHORT_READ_MIN_LEN:
                file_below += 1
            elif seq_len > SHORT_READ_MAX_LEN:
                file_above += 1
            else:
                file_accepted += 1
                add(name, sequence, "short_read")
        inputs.append({"path": str(path.resolve()), "kind": "short_read", "sha256": digest.hexdigest()})
        file_discarded = file_below + file_above
        total_reads_all += file_total
        accepted_reads_all += file_accepted
        discarded_reads_all += file_discarded
        below_min_all += file_below
        above_max_all += file_above
        per_file_length_stats.append({
            "path": str(path.resolve()),
            "min_length_bp": SHORT_READ_MIN_LEN,
            "max_length_bp": SHORT_READ_MAX_LEN,
            "total_reads": file_total,
            "accepted_reads": file_accepted,
            "discarded_reads": file_discarded,
            "below_min_length": file_below,
            "above_max_length": file_above,
        })
    if rescue_fasta is not None:
        if rescue_candidates is None:
            raise ValueError("rescue FASTA requires its candidate selection table")
        with rescue_candidates.open(encoding="utf-8", newline="") as handle:
            reader = csv.DictReader(handle, delimiter="\t")
            if not reader.fieldnames or "qseqid" not in reader.fieldnames:
                raise ValueError("rescue selection table requires qseqid")
            hit_ids = {row["qseqid"] for row in reader}
        inputs.extend({"path": str(path.resolve()), "kind": kind, "sha256": sha256_file(path)}
                      for path, kind in ((rescue_fasta, "rescue_read"), (rescue_candidates, "rescue_candidate_selection")))
        found = set()
        for name, sequence in iter_fasta(rescue_fasta):
            if name in hit_ids:
                add(name, sequence, "rescue_read")
                found.add(name)
        if found != hit_ids:
            raise ValueError("rescue selection contains query IDs absent from rescue FASTA")
    return sequences, {
        "schema_version": "1.0",
        "deduplication": "exact_same_orientation",
        "count_unit": "source_occurrence_not_independent_template",
        "inputs": inputs,
        "discarded_reads_by_length": {
            "min_length_bp": SHORT_READ_MIN_LEN,
            "max_length_bp": SHORT_READ_MAX_LEN,
            "total_reads": total_reads_all,
            "accepted_reads": accepted_reads_all,
            "discarded_reads": discarded_reads_all,
            "below_min_length": below_min_all,
            "above_max_length": above_max_all,
            "per_file": per_file_length_stats,
        },
        "queries": metadata,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--contigs", type=Path, required=True)
    parser.add_argument("--short-fasta", type=Path)
    parser.add_argument("--fastq", type=Path, action="append", default=[])
    parser.add_argument("--rescue-fasta", type=Path)
    parser.add_argument("--rescue-candidates", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--supplement-out", type=Path,
                        help="Only short queries and rescue queries; longer contigs retain their existing search")
    parser.add_argument("--builder-receipt", type=Path)
    parser.add_argument("--evidence-v2", action="store_true")
    args = parser.parse_args()
    try:
        sequences, manifest = collect(args.contigs, args.short_fasta, args.fastq,
                                      args.rescue_fasta, args.rescue_candidates)
        if args.builder_receipt:
            from import_builder_output import builder_receipt_after_collection
            receipt = builder_receipt_after_collection(
                args.builder_receipt, manifest, args.manifest, evidence_v2=args.evidence_v2
            )
    except (OSError, ValueError) as exc:
        if not args.builder_receipt:
            raise
        print(f"[FATAL] [BUILDER_COLLECTION_INVALID] {exc}", file=sys.stderr)
        return 67
    write_text_atomic(args.out, "".join(f">{name}\n{seq}\n" for name, seq in sequences.items()))
    write_json_atomic(args.manifest, manifest)
    if args.supplement_out:
        write_text_atomic(args.supplement_out, "".join(
            f">{name}\n{seq}\n" for name, seq in sequences.items()
            if len(seq) <= 100 or "contig" not in manifest["queries"][name]["source_counts"]))


    if args.builder_receipt:
        write_json_atomic(args.builder_receipt, receipt)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
