#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
from datetime import datetime, timezone
from pathlib import Path

try:
    from .common import fsync_directory, fsync_file, read_fasta, read_tsv, sha256_file, write_json_atomic
except ImportError:
    from common import fsync_directory, fsync_file, read_fasta, read_tsv, sha256_file, write_json_atomic


REQUIRED_CATEGORIES = {
    "TARGET_VIRUS", "NEAR_NON_TARGET_VIRUS", "HOST", "VECTOR_ADAPTER",
    "KNOWN_CONTAMINANT", "SYNTHETIC_SEQUENCE",
}
COMPETITOR_BACKGROUND_CATEGORIES = {
    "HOST", "KNOWN_CONTAMINANT", "NEAR_NON_TARGET_VIRUS", "VECTOR_ADAPTER",
}


def tool_version(command: str, *, include_hash: bool = True) -> dict[str, str]:
    executable = shutil.which(command)
    if not executable:
        return {"executable": "UNAVAILABLE", "version": "UNAVAILABLE", "sha256": "UNAVAILABLE"}
    result = subprocess.run([executable, "--version"], capture_output=True, text=True, check=False)
    text = (result.stdout or result.stderr).splitlines()
    return {
        "executable": str(Path(executable).resolve()),
        "version": text[0] if text else "UNKNOWN",
        "sha256": sha256_file(executable) if include_hash else "",
    }


def promote_directory(staging: Path, final: Path) -> None:
    os.replace(staging, final)


def main() -> None:
    parser = argparse.ArgumentParser(description="Validate and atomically promote a complete competitive panel")
    parser.add_argument("--staging", required=True, type=Path)
    parser.add_argument("--final", required=True, type=Path)
    parser.add_argument("--panel-id", required=True)
    parser.add_argument(
        "--allow-category-subset",
        action="store_true",
        help="Require TARGET_VIRUS and at least one competitor category instead of all six categories.",
    )
    args = parser.parse_args()
    if args.final.exists():
        raise FileExistsError(f"panel already exists: {args.final}")
    if args.final.name != args.panel_id:
        raise ValueError("final panel directory must match panel_id")
    if (args.staging / "SUCCESS.json").exists():
        raise ValueError("panel staging contains an invalid pre-existing SUCCESS.json")
    (args.staging / "panel_manifest.json").unlink(missing_ok=True)
    args.final.parent.mkdir(parents=True, exist_ok=True)
    if args.staging.stat().st_dev != args.final.parent.stat().st_dev:
        raise ValueError("panel staging and final directory must share a filesystem")
    fasta = args.staging / "panel.fa"
    labels = args.staging / "labels.tsv"
    sequences = read_fasta(fasta)
    label_rows = read_tsv(labels)
    if not label_rows or {row.get("sseqid") for row in label_rows} != set(sequences):
        raise ValueError("panel labels do not match FASTA identifiers")
    categories = {row.get("category") for row in label_rows}
    if args.allow_category_subset:
        if "TARGET_VIRUS" not in categories or not (categories & COMPETITOR_BACKGROUND_CATEGORIES):
            raise ValueError("competitive panel requires TARGET_VIRUS and at least one competitor category")
    else:
        missing_categories = REQUIRED_CATEGORIES - categories
        if missing_categories:
            raise ValueError("competitive panel missing categories: " + ", ".join(sorted(missing_categories)))
    blast_files = [args.staging / "blast" / f"panel.{ext}" for ext in ("nhr", "nin", "nsq")]
    if any(not path.is_file() or path.stat().st_size == 0 for path in blast_files):
        raise ValueError("incomplete BLAST database")
    bt2 = [args.staging / "bowtie2" / f"panel.{ext}.bt2" for ext in ("1", "2", "3", "4", "rev.1", "rev.2")]
    bt2l = [args.staging / "bowtie2" / f"panel.{ext}.bt2l" for ext in ("1", "2", "3", "4", "rev.1", "rev.2")]
    index_files = bt2 if all(path.is_file() and path.stat().st_size for path in bt2) else bt2l
    if not all(path.is_file() and path.stat().st_size for path in index_files):
        raise ValueError("incomplete Bowtie2 index")
    partials = [
        path for path in args.staging.rglob("*")
        if path.is_file() and (path.name.startswith(".") or path.name.endswith(".tmp"))
    ]
    if partials:
        raise ValueError("temporary panel artifacts remain: " + ", ".join(path.name for path in partials))
    # Write blast/panel.db-manifest.json compatible with verify_blast_database_manifest.py
    # before snapshotting panel_manifest.json so the promoted panel is ready for 1-click use.
    blast_produced = sorted(
        p for p in (args.staging / "blast").glob("panel.*")
        if p.is_file() and not p.name.endswith(".db-manifest.json") and not p.name.endswith(".tmp")
    )
    write_json_atomic(
        args.staging / "blast" / "panel.db-manifest.json",
        {
            "schema_version": "1.0",
            "panel_id": args.panel_id,
            "produced_files": {
                p.name: {"size": p.stat().st_size, "sha256": sha256_file(p)}
                for p in blast_produced
            },
        },
    )
    base_counts_by_category: dict[str, int] = {}
    for row in label_rows:
        cat = str(row.get("category") or "UNLABELED")
        seq = sequences.get(row.get("sseqid") or "", "")
        base_counts_by_category[cat] = base_counts_by_category.get(cat, 0) + len(seq)
    files = sorted(
        path for path in args.staging.rglob("*")
        if path.is_file() and path.name not in {"SUCCESS.json", "panel_manifest.json"}
    )
    if not files:
        raise ValueError("competitive panel has no artifacts")
    for path in files:
        fsync_file(path)
    manifest = {
        "schema_version": "2.0", "panel_id": args.panel_id,
        "created_at": datetime.now(timezone.utc).isoformat(), "sequence_count": len(sequences),
        "total_bases": sum(base_counts_by_category.values()),
        "base_counts_by_category": dict(sorted(base_counts_by_category.items())),
        "categories": sorted(categories),
        "has_biological_competitors": bool(categories & {"HOST", "NEAR_NON_TARGET_VIRUS"}),
        "index_kind": index_files[0].suffix.lstrip("."),
        "constructors": {"makeblastdb": tool_version("makeblastdb"), "bowtie2-build": tool_version("bowtie2-build")},
        "files": {
            path.relative_to(args.staging).as_posix(): {"size": path.stat().st_size, "sha256": sha256_file(path)}
            for path in files
        },
    }
    write_json_atomic(args.staging / "panel_manifest.json", manifest)
    success = {
        "panel_id": args.panel_id, "status": "done", "shadow_mode": False,
        "manifest": "panel_manifest.json", "manifest_sha256": sha256_file(args.staging / "panel_manifest.json"),
    }
    fsync_directory(args.staging)
    try:
        promote_directory(args.staging, args.final)
    except Exception:
        (args.staging / "panel_manifest.json").unlink(missing_ok=True)
        fsync_directory(args.staging)
        raise
    fsync_directory(args.final.parent)
    try:
        # The promoted panel is consumable only after this final commit write.
        write_json_atomic(args.final / "SUCCESS.json", success)
        fsync_directory(args.final)
    except Exception:
        (args.final / "SUCCESS.json").unlink(missing_ok=True)
        fsync_directory(args.final)
        try:
            promote_directory(args.final, args.staging)
            (args.staging / "panel_manifest.json").unlink(missing_ok=True)
            fsync_directory(args.final.parent)
        except Exception:
            pass
        raise
    print(args.final)


if __name__ == "__main__":
    main()
