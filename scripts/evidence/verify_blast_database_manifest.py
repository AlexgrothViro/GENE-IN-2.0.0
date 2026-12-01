#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Check that the BLAST indexes about to be searched match their recorded manifest."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re
import shlex
import sys

try:
    from .common import sha256_file
except ImportError:
    from common import sha256_file


def verify(prefix: Path, manifest_path: Path | None = None, *, check_hashes: bool = True,
           expected_sha256: str = "") -> int:
    prefix = prefix.resolve()
    manifest_path = manifest_path or Path(str(prefix) + ".db-manifest.json")
    raw = manifest_path.read_bytes()
    if expected_sha256 and hashlib.sha256(raw).hexdigest() != expected_sha256:
        raise ValueError("A geração do banco BLAST mudou desde a seleção. Revise o banco e inicie novamente.")
    try:
        manifest = json.loads(raw.decode("utf-8"))
    except ValueError as exc:
        raise ValueError(
            f"manifesto do banco BLAST ilegível ou corrompido (JSON inválido) em {manifest_path} / "
            "BLAST database manifest is unreadable or corrupt (invalid JSON); reconstrua o banco e seu manifesto"
        ) from exc
    files = manifest.get("produced_files") if isinstance(manifest, dict) else None
    if not isinstance(manifest, dict) or manifest.get("schema_version") != "1.0" or not isinstance(files, dict) or not files:
        raise ValueError("manifesto BLAST inválido ou sem arquivos/hashes")
    parent = prefix.parent
    index_basename = prefix.name
    alias = Path(str(prefix) + ".nal")
    if alias.exists():
        generation = manifest.get("generation_id", "")
        if not isinstance(generation, str) or not generation or Path(generation).name != generation or generation in {".", ".."}:
            raise ValueError("geração BLAST inválida no manifesto")
        storage_name = hashlib.sha256(prefix.name.encode("utf-8")).hexdigest() if "index_basename" in manifest else prefix.name
        parent = prefix.parent / f".{storage_name}.generations" / generation
        index_basename = manifest.get("index_basename", prefix.name)
        if not isinstance(index_basename, str) or not index_basename or Path(index_basename).name != index_basename or index_basename in {".", ".."}:
            raise ValueError("nome físico de índice BLAST inválido no manifesto")
        lines = [line.split(None, 1)[1] for line in alias.read_text().splitlines()
                 if line.strip().startswith("DBLIST ")]
        targets = shlex.split(lines[0]) if len(lines) == 1 else []
        if len(targets) != 1 or (prefix.parent / targets[0]).resolve() != (parent / index_basename).resolve():
            raise ValueError("alias BLAST diverge da geração registrada no manifesto")
    for name, details in files.items():
        if not isinstance(name, str) or Path(name).name != name or not name.startswith(index_basename + "."):
            raise ValueError("nome de índice BLAST inválido no manifesto")
        if not isinstance(details, dict) or not isinstance(details.get("size"), int) or details["size"] <= 0:
            raise ValueError(f"tamanho não registrado no manifesto: {name}")
        if not re.fullmatch(r"[0-9a-f]{64}", str(details.get("sha256", ""))):
            raise ValueError(f"hash não registrado no manifesto: {name}")
        path = parent / name
        if not path.is_file() or path.stat().st_size != details["size"] or (
                check_hashes and sha256_file(path) != details["sha256"]):
            raise ValueError(f"banco BLAST alterado ou incompleto: {name}; reconstrua o banco e seu manifesto")
    return len(files)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("prefix", type=Path)
    parser.add_argument("--manifest", type=Path)
    parser.add_argument("--expected-sha256", default="")
    parser.add_argument("--sizes-only", action="store_true",
                        help="Check manifest structure and file sizes without hashing (quick diagnostic).")
    args = parser.parse_args()
    try:
        count = verify(args.prefix, args.manifest, check_hashes=not args.sizes_only,
                       expected_sha256=args.expected_sha256)
    except (OSError, ValueError, TypeError) as exc:
        print(f"[FATAL] Integridade do banco BLAST: {exc}", file=sys.stderr)
        return 2
    checked = "tamanho" if args.sizes_only else "tamanho e SHA-256"
    print(f"[OK] Banco BLAST: {count} arquivos conferidos por {checked}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
