#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
from __future__ import annotations

import argparse
import gzip
import hashlib
import os
import re
import tempfile
from pathlib import Path

try:
    from .common import write_tsv_atomic
except ImportError:
    from common import write_tsv_atomic


CATEGORIES = {
    "TARGET_VIRUS", "NEAR_NON_TARGET_VIRUS", "HOST", "VECTOR_ADAPTER",
    "KNOWN_CONTAMINANT", "SYNTHETIC_SEQUENCE",
}
SHORT_CATEGORY = {
    "TARGET_VIRUS": "TV",
    "NEAR_NON_TARGET_VIRUS": "NN",
    "HOST": "HO",
    "VECTOR_ADAPTER": "VA",
    "KNOWN_CONTAMINANT": "KC",
    "SYNTHETIC_SEQUENCE": "SS",
}
ALLOWED_FASTA_ALPHABET = frozenset("ACGTURYSWKMBDHVN")
DEFAULT_MAX_TOTAL_BASES = 250_000_000
READ_CHUNK_BYTES = 1_048_576


def _max_total_bases() -> int:
    raw = os.environ.get("GENEIN_PANEL_MAX_TOTAL_BASES", "").strip()
    if raw:
        try:
            parsed = int(raw)
            if parsed > 0:
                return parsed
        except ValueError:
            pass
    return DEFAULT_MAX_TOTAL_BASES


def safe_token(value: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_.-]", "_", value)[:28].rstrip("._-")
    return cleaned or "seq"


def read_fasta_auto(path: str | Path, *, max_total_bases: int | None = None) -> dict[str, str]:
    """Read plain or gzip-compressed FASTA, normalize U->T, reject '-' gaps, and bound .gz expansion."""
    source = Path(path)
    base_cap = _max_total_bases() if max_total_bases is None else max(1, int(max_total_bases))
    with source.open("rb") as probe:
        magic = probe.read(2)
    opener = gzip.open if (magic == b"\x1f\x8b" or source.suffix == ".gz") else open
    sequences: dict[str, list[str]] = {}
    current: str | None = None
    total_bases = 0
    try:
        with opener(source, "rt", encoding="utf-8", errors="strict") as handle:
            at_line_start = True
            while True:
                chunk = handle.readline(READ_CHUNK_BYTES)
                if not chunk:
                    break
                line_ended = chunk.endswith(("\n", "\r"))
                line = chunk.strip()
                if at_line_start and line.startswith(">"):
                    if not line_ended:
                        raise ValueError(f"FASTA header exceeds {READ_CHUNK_BYTES} bytes in {source}")
                    if current is not None and not sequences[current]:
                        raise ValueError(f"empty FASTA sequence for {current!r}")
                    fields = line[1:].split(maxsplit=1)
                    current = fields[0] if fields else ""
                    if not current or not current.isprintable() or current in sequences:
                        raise ValueError(f"invalid or duplicate FASTA identifier: {current!r}")
                    sequences[current] = []
                elif line:
                    if current is None:
                        raise ValueError("FASTA sequence found before first header")
                    sequence = line.upper()
                    bad = set(sequence) - ALLOWED_FASTA_ALPHABET
                    if bad:
                        raise ValueError(f"invalid FASTA alphabet for {current!r}: {''.join(sorted(bad))}")
                    sequence = sequence.replace("U", "T")
                    total_bases += len(sequence)
                    if total_bases > base_cap:
                        raise ValueError(
                            f"FASTA exceeds maximum panel limit of {base_cap:,} bases: {source}"
                        )
                    sequences[current].append(sequence)
                at_line_start = line_ended
    except (OSError, EOFError, UnicodeDecodeError) as exc:
        raise ValueError(f"failed to read FASTA {source}: {exc}") from exc
    if not sequences or (current is not None and not sequences[current]):
        raise ValueError(f"FASTA contains empty or missing sequences: {source}")
    return {seq_id: "".join(parts) for seq_id, parts in sequences.items()}


def main() -> None:
    parser = argparse.ArgumentParser(description="Build a labeled competitive FASTA; makeblastdb is run separately")
    parser.add_argument("--source", action="append", required=True, metavar="CATEGORY=FASTA")
    parser.add_argument("--out-fasta", required=True)
    parser.add_argument("--out-labels", required=True)
    args = parser.parse_args()
    fasta_target = Path(args.out_fasta)
    fasta_target.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{fasta_target.name}.", suffix=".tmp", dir=fasta_target.parent)
    labels = []
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as output:
            seen = set()
            seen_source_entries: set[tuple[str, str, str]] = set()
            base_cap = _max_total_bases()
            cumulative_bases = 0
            for spec in args.source:
                if "=" not in spec:
                    parser.error("--source must use CATEGORY=FASTA")
                category, path = spec.split("=", 1)
                if category not in CATEGORIES:
                    parser.error(f"invalid competitive category: {category}")
                for original_id, sequence in read_fasta_auto(path, max_total_bases=base_cap).items():
                    cumulative_bases += len(sequence)
                    if cumulative_bases > base_cap:
                        raise ValueError(f"panel total bases exceed limit of {base_cap:,}")
                    entry_key = (category, original_id, sequence)
                    if entry_key in seen_source_entries:
                        raise ValueError(f"duplicate competitive entry: {category}/{original_id}")
                    seen_source_entries.add(entry_key)
                    digest = hashlib.sha256(f"{category}|{original_id}|{sequence}".encode()).hexdigest()[:12]
                    identifier = f"GI2_{SHORT_CATEGORY[category]}_{digest}_{safe_token(original_id)}"
                    if len(identifier) > 50 or identifier in seen:
                        raise ValueError(f"competitive identifier collision or overflow: {identifier}")
                    seen.add(identifier)
                    output.write(f">{identifier}\n")
                    for offset in range(0, len(sequence), 80):
                        output.write(sequence[offset:offset + 80] + "\n")
                    labels.append({"sseqid": identifier, "category": category, "taxon": original_id, "segment": "unsegmented"})
        os.replace(tmp_name, fasta_target)
    finally:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)
    write_tsv_atomic(args.out_labels, labels, ["sseqid", "category", "taxon", "segment"])


if __name__ == "__main__":
    main()
