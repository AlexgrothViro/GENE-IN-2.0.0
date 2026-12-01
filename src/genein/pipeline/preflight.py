# SPDX-License-Identifier: GPL-3.0-or-later
"""Quick input checks that run before the output directory is reserved.

The pipeline still validates every record. These checks only read the beginning of
each file, so that a wrong, truncated or swapped input is refused with exit code 2
and no output folder, instead of failing later as a tool failure.
"""
from __future__ import annotations

import csv
import os
import sys
import zlib
from pathlib import Path

QUICK_RECORDS = 1000


def _validation(root: Path):
    for folder in ("scripts/lib", "scripts/evidence"):
        path = str(root / folder)
        if path not in sys.path:
            sys.path.insert(0, path)
    import input_validation  # noqa: PLC0415 - lives in the source tree, not the package

    return input_validation


def same_file(first: str, second: str) -> bool:
    try:
        return os.path.samefile(first, second)
    except OSError:
        return os.path.abspath(first) == os.path.abspath(second)


def quick_fastq(root: Path, path: str, mate: str | None = None) -> None:
    """Read up to QUICK_RECORDS records (and pairs) from the start of the file(s)."""
    validation = _validation(root)
    first_path = Path(path)
    second_path = Path(mate) if mate else None
    try:
        with validation._open_text(first_path) as first:
            second = validation._open_text(second_path) if second_path else None
            try:
                for number in range(1, QUICK_RECORDS + 1):
                    left = validation._read_fastq_record(first, first_path, number)
                    right = validation._read_fastq_record(second, second_path, number) if second else None
                    if left is None:
                        if number == 1:
                            raise ValueError(f"FASTQ sem registros: {first_path}")
                        if second and right is not None:
                            raise ValueError(f"FASTQ pareado com número de reads diferente: {first_path} / {second_path}")
                        return
                    if second:
                        if right is None:
                            raise ValueError(f"FASTQ pareado com número de reads diferente: {first_path} / {second_path}")
                        if validation._pair_id(left[0]) != validation._pair_id(right[0]):
                            raise ValueError(f"IDs de reads não pareados no registro {number}: {left[0]} != {right[0]}. "
                                             "Confira se R1 e R2 são da mesma amostra e estão na mesma ordem.")
            finally:
                if second:
                    second.close()
    except (UnicodeDecodeError, EOFError, OSError, zlib.error) as exc:
        raise ValueError(f"{validation.CORRUPT_FASTQ} ({first_path if second_path is None else f'{first_path} / {second_path}'})") from exc


def quick_fasta(root: Path, path: str) -> None:
    """The first records of a contigs FASTA must be FASTA, not FASTQ or binary data."""
    source = Path(path)
    try:
        with source.open("r", encoding="utf-8", errors="strict") as handle:
            first = handle.readline()
            if not first.startswith(">"):
                raise ValueError(f"FASTA de contigs inválido: a primeira linha deve começar com '>' ({source}).")
            seen_sequence = False
            for number, line in enumerate(handle, start=2):
                text = line.strip()
                if text and not text.startswith(">"):
                    if set(text.upper()) - set("ACGTURYSWKMBDHVN-*."):
                        raise ValueError(f"FASTA de contigs com caracteres inválidos na linha {number} ({source}).")
                    seen_sequence = True
                if number > QUICK_RECORDS * 4:
                    break
            if not seen_sequence:
                raise ValueError(f"FASTA de contigs sem sequências ({source}).")
    except UnicodeDecodeError as exc:
        raise ValueError(f"FASTA de contigs ilegível ou binário ({source}).") from exc


def batch_manifest(root: Path, path: str) -> None:
    """Columns, roles, duplicate samples and readable FASTQ pairs of a batch TSV."""
    _validation(root)
    from evaluate_controls import validate_manifest  # noqa: PLC0415

    manifest = Path(path)
    try:
        with manifest.open("r", encoding="utf-8", errors="strict", newline="") as handle:
            rows = list(csv.DictReader(handle, delimiter="\t"))
    except UnicodeDecodeError as exc:
        raise ValueError(f"Manifesto de lote ilegível (não é texto UTF-8): {manifest}") from exc
    except csv.Error as exc:
        raise ValueError(f"Manifesto de lote malformado ({manifest}): {exc}") from exc
    validate_manifest(rows)
    if len({row["batch_id"] for row in rows}) != 1:
        raise ValueError("O manifesto de lote deve ter um único batch_id.")
    seen_files: dict[str, str] = {}
    for row in rows:
        reads = []
        for column in ("r1", "r2"):
            value = (row.get(column) or "").strip()
            if not value:
                raise ValueError(f"Amostra {row['sample_id']}: coluna {column} vazia.")
            target = Path(value) if Path(value).is_absolute() else manifest.parent / value
            if not target.is_file() or target.stat().st_size == 0:
                raise ValueError(f"Amostra {row['sample_id']}: FASTQ ausente ou vazio: {target}")
            key = os.path.realpath(target)
            if key in seen_files:
                raise ValueError(f"O mesmo arquivo aparece duas vezes no lote ({row['sample_id']} e {seen_files[key]}): {target}")
            seen_files[key] = row["sample_id"]
            reads.append(str(target))
        quick_fastq(root, reads[0], reads[1])
