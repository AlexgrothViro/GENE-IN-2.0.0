#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Create, validate, export, and offline-import labeled competitive panels."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import gzip
import json
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import sys
import tarfile
import tempfile

try:
    from .build_competitive_panel import (
        ALLOWED_FASTA_ALPHABET,
        CATEGORIES,
        READ_CHUNK_BYTES,
        _max_total_bases,
    )
    from .common import fsync_directory, replace_atomic, sha256_file, write_json_atomic
    from .finalize_panel import COMPETITOR_BACKGROUND_CATEGORIES, tool_version
    from .verify_blast_database_manifest import verify as verify_blast_manifest
except ImportError:
    from build_competitive_panel import (
        ALLOWED_FASTA_ALPHABET,
        CATEGORIES,
        READ_CHUNK_BYTES,
        _max_total_bases,
    )
    from common import fsync_directory, replace_atomic, sha256_file, write_json_atomic
    from finalize_panel import COMPETITOR_BACKGROUND_CATEGORIES, tool_version
    from verify_blast_database_manifest import verify as verify_blast_manifest


PANEL_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{2,127}$")
DEFAULT_HOST_MAX_BASES = 50_000_000
MIN_DISK_OVERHEAD_BYTES = 50_000_000
DISK_BYTES_PER_BASE = 12
DEFAULT_MAX_ARCHIVE_BYTES = 1024 ** 3
DEFAULT_MAX_UNCOMPRESSED_BYTES = 2 * (1024 ** 3)
DEFAULT_MAX_TAR_MEMBERS = 64


def _positive_env_int(name: str, default: int) -> int:
    raw = os.environ.get(name, "").strip()
    if raw:
        try:
            parsed = int(raw)
            if parsed > 0:
                return parsed
        except ValueError:
            pass
    return default


def resolved_host_limit(override: int | None = None) -> int:
    if override is not None:
        return int(override)
    return _positive_env_int("GENEIN_PANEL_HOST_MAX_BASES", DEFAULT_HOST_MAX_BASES)


_resolved_host_limit = resolved_host_limit


def validate_panel_id(panel_id: str) -> str:
    value = str(panel_id or "").strip()
    if not PANEL_ID_RE.fullmatch(value) or ".." in value:
        raise ValueError(
            "Nome de painel inválido; use de 3 a 128 caracteres (letras, números, '.', '_' ou '-') começando por letra ou número."
        )
    return value


def count_fasta_bases(path: str | Path, *, max_bases_cap: int | None = None) -> tuple[int, int]:
    """Stream plain or gzip FASTA and return exact decompressed (sequences, bases)."""
    source = Path(path)
    if not source.is_file() or source.stat().st_size == 0:
        raise ValueError(f"Arquivo FASTA ausente ou vazio: {source}")
    base_cap = _max_total_bases() if max_bases_cap is None else max(1, int(max_bases_cap))
    with source.open("rb") as probe:
        magic = probe.read(2)
    opener = gzip.open if (magic == b"\x1f\x8b" or source.suffix == ".gz") else open
    seq_count = 0
    total_bases = 0
    current_id: str | None = None
    seen_bases_in_current = False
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
                        raise ValueError(f"Cabeçalho FASTA muito longo em {source}")
                    if current_id is not None and not seen_bases_in_current:
                        raise ValueError(f"Sequência FASTA vazia para '{current_id}' em {source}")
                    header = line[1:].split(maxsplit=1)
                    current_id = header[0] if header else ""
                    if not current_id or not current_id.isprintable():
                        raise ValueError(f"Cabeçalho FASTA inválido em {source}")
                    seq_count += 1
                    seen_bases_in_current = False
                elif line:
                    if current_id is None:
                        raise ValueError(f"Conteúdo encontrado antes do primeiro cabeçalho FASTA em {source}")
                    seq = line.upper()
                    if set(seq) - ALLOWED_FASTA_ALPHABET:
                        raise ValueError(f"Alfabeto FASTA inválido em {source} ({current_id})")
                    total_bases += len(seq)
                    if total_bases > base_cap:
                        raise ValueError(
                            f"FASTA excede o teto máximo permitido de {base_cap:,} bases: {source}"
                        )
                    seen_bases_in_current = True
                at_line_start = line_ended
    except (OSError, EOFError, UnicodeDecodeError) as exc:
        raise ValueError(f"Arquivo FASTA/gzip inválido ou corrompido ({source}): {exc}") from exc
    if seq_count == 0 or not seen_bases_in_current:
        raise ValueError(f"FASTA sem sequências válidas: {source}")
    return seq_count, total_bases


def inspect_sources_and_gate(
    sources_by_category: dict[str, list[Path | str]],
    out_root: str | Path,
    *,
    host_max_bases: int | None = None,
    free_bytes_override: int | None = None,
) -> dict:
    """Count exact decompressed bases per category and enforce HOST + disk gates."""
    if not isinstance(sources_by_category, dict):
        raise ValueError("Fontes por categoria inválidas.")
    limit_host = resolved_host_limit(host_max_bases)
    max_total_bases = _max_total_bases()
    bases_by_category: dict[str, int] = {}
    sequences_by_category: dict[str, int] = {}
    total_files = 0
    for category, raw_paths in sources_by_category.items():
        if category not in CATEGORIES:
            raise ValueError(f"Categoria competitiva inválida: {category}")
        paths = [Path(item) for item in (raw_paths or []) if str(item or "").strip()]
        if not paths:
            continue
        cat_seqs = 0
        cat_bases = 0
        for item in paths:
            seq_count, base_count = count_fasta_bases(item, max_bases_cap=max_total_bases)
            cat_seqs += seq_count
            cat_bases += base_count
            total_files += 1
        bases_by_category[category] = cat_bases
        sequences_by_category[category] = cat_seqs

    total_bases = sum(bases_by_category.values())
    total_sequences = sum(sequences_by_category.values())
    host_bases = bases_by_category.get("HOST", 0)
    required_disk_bytes = max(MIN_DISK_OVERHEAD_BYTES, total_bases * DISK_BYTES_PER_BASE)

    root_path = Path(out_root)
    probe_dir = root_path if root_path.exists() else root_path.parent
    while not probe_dir.exists() and probe_dir != probe_dir.parent:
        probe_dir = probe_dir.parent
    if free_bytes_override is not None:
        free_bytes = int(free_bytes_override)
    else:
        try:
            free_bytes = shutil.disk_usage(probe_dir).free
        except OSError as exc:
            raise ValueError(f"Não foi possível verificar espaço em disco em '{probe_dir}': {exc}") from exc

    present_categories = set(bases_by_category)
    has_target = "TARGET_VIRUS" in present_categories
    has_competitor = bool(present_categories & COMPETITOR_BACKGROUND_CATEGORIES)
    warnings: list[str] = []
    if has_target and has_competitor and not (present_categories & {"HOST", "NEAR_NON_TARGET_VIRUS"}):
        warnings.append(
            "Painel parcial sem hospedeiro nem vírus próximos: detecta controles técnicos "
            "(adaptadores/contaminantes), mas não exclui homologia biológica cruzada."
        )
    if not has_target or not has_competitor:
        return {
            "ok": False,
            "code": "MISSING_REQUIRED_ROLES",
            "message": "Informe pelo menos um FASTA em TARGET_VIRUS e ao menos uma categoria competidora (vírus próximo, hospedeiro, vetor/adaptador ou contaminante).",
            "total_files": total_files,
            "total_sequences": total_sequences,
            "total_bases": total_bases,
            "host_bases": host_bases,
            "host_limit_bases": limit_host,
            "bases_by_category": bases_by_category,
            "sequences_by_category": sequences_by_category,
            "required_disk_bytes": required_disk_bytes,
            "free_disk_bytes": free_bytes,
            "warnings": warnings,
            "actions": [],
        }

    if total_bases > max_total_bases:
        return {
            "ok": False,
            "code": "TOTAL_BASES_LIMIT_EXCEEDED",
            "message": (
                f"Total de bases no painel ({total_bases:,}) excede o limite operacional de {max_total_bases:,} bases."
            ),
            "total_files": total_files,
            "total_sequences": total_sequences,
            "total_bases": total_bases,
            "host_bases": host_bases,
            "host_limit_bases": limit_host,
            "bases_by_category": bases_by_category,
            "sequences_by_category": sequences_by_category,
            "required_disk_bytes": required_disk_bytes,
            "free_disk_bytes": free_bytes,
            "warnings": warnings,
            "actions": [],
        }

    if host_bases > limit_host:
        host_mb = host_bases / 1_000_000
        limit_mb = limit_host / 1_000_000
        return {
            "ok": False,
            "code": "HOST_LIMIT_EXCEEDED",
            "message": (
                f"Selecionado em HOST: {host_bases:,} bases ({host_mb:.1f} Mb) — "
                f"Limite do painel competitivo: {limit_host:,} bases ({limit_mb:.1f} Mb). "
                "Para depleção de genoma completo (ex.: Sus scrofa), use o Builder; "
                "inclua no painel competitivo apenas regiões ou sequências curadas."
            ),
            "total_files": total_files,
            "total_sequences": total_sequences,
            "total_bases": total_bases,
            "host_bases": host_bases,
            "host_limit_bases": limit_host,
            "bases_by_category": bases_by_category,
            "sequences_by_category": sequences_by_category,
            "required_disk_bytes": required_disk_bytes,
            "free_disk_bytes": free_bytes,
            "warnings": warnings,
            "actions": ["revise_host", "open_builder"],
        }

    if free_bytes < required_disk_bytes:
        return {
            "ok": False,
            "code": "INSUFFICIENT_DISK_SPACE",
            "message": (
                f"Espaço livre insuficiente para indexar o painel inteiro: necessário ~{required_disk_bytes / (1024 ** 2):.1f} MiB, "
                f"disponível {free_bytes / (1024 ** 2):.1f} MiB."
            ),
            "total_files": total_files,
            "total_sequences": total_sequences,
            "total_bases": total_bases,
            "host_bases": host_bases,
            "host_limit_bases": limit_host,
            "bases_by_category": bases_by_category,
            "sequences_by_category": sequences_by_category,
            "required_disk_bytes": required_disk_bytes,
            "free_disk_bytes": free_bytes,
            "warnings": warnings,
            "actions": [],
        }

    return {
        "ok": True,
        "code": "OK",
        "message": (
            f"Conferido: {total_sequences} sequência(s), {total_bases:,} bases totais "
            f"(HOST: {host_bases:,} bases); espaço suficiente para indexação."
        ),
        "total_files": total_files,
        "total_sequences": total_sequences,
        "total_bases": total_bases,
        "host_bases": host_bases,
        "host_limit_bases": limit_host,
        "bases_by_category": bases_by_category,
        "sequences_by_category": sequences_by_category,
        "required_disk_bytes": required_disk_bytes,
        "free_disk_bytes": free_bytes,
        "warnings": warnings,
        "actions": [],
    }


def _run_checked(cmd: list[str], *, log_path: Path | None = None) -> None:
    completed = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if log_path is not None:
        log_path.write_text((completed.stdout or "") + (completed.stderr or ""), encoding="utf-8")
    if completed.returncode != 0:
        detail = (completed.stderr or completed.stdout or "").strip()
        raise RuntimeError(f"Comando falhou ({completed.returncode}): {detail}")


def verify_panel_ready(panel_dir: str | Path) -> dict:
    """Verify SUCCESS.json, panel_manifest.json SHA-256 files, BLAST and Bowtie2 indexes."""
    root = Path(panel_dir)
    if not root.is_dir() or root.is_symlink():
        return {"ready": False, "panel_id": root.name, "reason": "Pasta do painel não encontrada."}
    success_path = root / "SUCCESS.json"
    manifest_path = root / "panel_manifest.json"
    if not success_path.is_file() or not manifest_path.is_file():
        return {"ready": False, "panel_id": root.name, "reason": "Painel incompleto (sem SUCCESS.json ou panel_manifest.json)."}
    try:
        success = json.loads(success_path.read_text(encoding="utf-8", errors="strict"))
        manifest = json.loads(manifest_path.read_text(encoding="utf-8", errors="strict"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        return {"ready": False, "panel_id": root.name, "reason": f"Manifesto ilegível: {exc}"}
    if success.get("status") != "done" or success.get("panel_id") != root.name or manifest.get("panel_id") != root.name:
        return {"ready": False, "panel_id": root.name, "reason": "Identidade do painel inconsistente no manifesto."}
    if success.get("manifest_sha256") != sha256_file(manifest_path):
        return {"ready": False, "panel_id": root.name, "reason": "Hash do manifesto diverge de SUCCESS.json."}
    files = manifest.get("files")
    if not isinstance(files, dict) or not files:
        return {"ready": False, "panel_id": root.name, "reason": "Lista de arquivos do manifesto vazia."}
    root_resolved = root.resolve()
    declared_files: set[str] = set()
    for rel, meta in files.items():
        if not isinstance(rel, str):
            return {"ready": False, "panel_id": root.name, "reason": f"Caminho inválido no manifesto: {rel!r}"}
        rel_posix = rel.replace("\\", "/")
        parts = [part for part in rel_posix.split("/") if part]
        if (
            rel_posix.startswith("/")
            or re.match(r"^[A-Za-z]:", rel_posix)
            or not parts
            or any(part in {".", ".."} for part in parts)
        ):
            return {"ready": False, "panel_id": root.name, "reason": f"Caminho inválido no manifesto: {rel!r}"}
        norm_rel = "/".join(parts)
        declared_files.add(norm_rel)
        target = (root / Path(*parts)).resolve()
        try:
            target.relative_to(root_resolved)
        except ValueError:
            return {"ready": False, "panel_id": root.name, "reason": f"Arquivo escapa a pasta do painel: {rel}"}
        if not target.is_file() or target.stat().st_size != meta.get("size") or sha256_file(target) != meta.get("sha256"):
            return {"ready": False, "panel_id": root.name, "reason": f"Arquivo alterado ou ausente: {rel}"}
    actual_files: set[str] = set()
    for item in root.rglob("*"):
        if item.is_symlink():
            return {"ready": False, "panel_id": root.name, "reason": f"Link simbólico não permitido no painel: {item.name}"}
        if item.is_file():
            rel_actual = item.relative_to(root).as_posix()
            if rel_actual not in {"SUCCESS.json", "panel_manifest.json"}:
                if item.name.startswith(".") or item.name.endswith(".tmp"):
                    return {"ready": False, "panel_id": root.name, "reason": f"Arquivo temporário não permitido no painel: {rel_actual}"}
                actual_files.add(rel_actual)
    extra_files = actual_files - declared_files
    if extra_files:
        return {"ready": False, "panel_id": root.name, "reason": f"Arquivos não declarados no manifesto: {', '.join(sorted(extra_files)[:5])}"}
    index_kind = str(manifest.get("index_kind") or "bt2")
    if index_kind not in {"bt2", "bt2l"}:
        return {"ready": False, "panel_id": root.name, "reason": f"Tipo de índice Bowtie2 inválido: {index_kind}"}
    other_kind = "bt2l" if index_kind == "bt2" else "bt2"
    required_core = {"panel.fa", "labels.tsv", "blast/panel.db-manifest.json"} | {
        f"bowtie2/panel.{part}.{index_kind}" for part in ("1", "2", "3", "4", "rev.1", "rev.2")
    }
    missing_core = required_core - declared_files
    if missing_core:
        return {"ready": False, "panel_id": root.name, "reason": f"Manifesto não cobre artefatos obrigatórios: {', '.join(sorted(missing_core)[:5])}"}
    if any(p.endswith(f".{other_kind}") for p in actual_files):
        return {"ready": False, "panel_id": root.name, "reason": f"Índice Bowtie2 incompatível com index_kind={index_kind}."}
    blast_prefix = root / "blast" / "panel"
    try:
        verify_blast_manifest(blast_prefix)
    except (OSError, ValueError) as exc:
        return {"ready": False, "panel_id": root.name, "reason": f"Índice BLAST inválido: {exc}"}
    if not all((root / "bowtie2" / f"panel.{part}.{index_kind}").is_file() for part in ("1", "2", "3", "4", "rev.1", "rev.2")):
        return {"ready": False, "panel_id": root.name, "reason": "Índice Bowtie2 incompleto."}

    resolved_root = root_resolved
    return {
        "ready": True,
        "panel_id": root.name,
        "panel_dir": str(resolved_root),
        "created_at": manifest.get("created_at", ""),
        "sequence_count": manifest.get("sequence_count", 0),
        "total_bases": manifest.get("total_bases", 0),
        "base_counts_by_category": manifest.get("base_counts_by_category", {}),
        "categories": manifest.get("categories", []),
        "index_kind": manifest.get("index_kind", "bt2"),
        "constructors": manifest.get("constructors", {}),
        "manifest_sha256": success.get("manifest_sha256"),
        "competition_db": str(resolved_root / "blast" / "panel"),
        "competition_labels": str(resolved_root / "labels.tsv"),
        "remapping_reference": str(resolved_root / "panel.fa"),
        "remapping_index": str(resolved_root / "bowtie2" / "panel"),
    }


def list_panels(out_root: str | Path) -> list[dict]:
    panels_dir = Path(out_root) / "panels"
    if not panels_dir.is_dir():
        return []
    items = []
    for entry in sorted(panels_dir.iterdir()):
        if not entry.is_dir() or entry.name.startswith("."):
            continue
        info = verify_panel_ready(entry)
        if info.get("ready"):
            items.append(info)
    items.sort(key=lambda item: (item.get("created_at") or "", item["panel_id"]), reverse=True)
    return items


def get_panel(panel_id: str, out_root: str | Path) -> dict:
    safe_id = validate_panel_id(panel_id)
    info = verify_panel_ready(Path(out_root) / "panels" / safe_id)
    if not info.get("ready"):
        raise FileNotFoundError(info.get("reason") or f"Painel não encontrado ou incompleto: {safe_id}")
    return info


def build_panel(
    panel_id: str,
    sources_by_category: dict[str, list[Path | str]],
    out_root: str | Path,
    *,
    host_max_bases: int | None = None,
    threads: int = 2,
    free_bytes_override: int | None = None,
) -> dict:
    safe_id = validate_panel_id(panel_id)
    root = Path(out_root).resolve()
    gate = inspect_sources_and_gate(
        sources_by_category, root, host_max_bases=host_max_bases, free_bytes_override=free_bytes_override,
    )
    if not gate["ok"]:
        raise ValueError(gate["message"])
    for cmd in ("makeblastdb", "bowtie2-build"):
        if not shutil.which(cmd):
            raise RuntimeError(f"Ferramenta obrigatória ausente: {cmd}")
    staging_root = root / ".staging"
    final = root / "panels" / safe_id
    if final.exists():
        raise FileExistsError(f"Já existe um painel instalado com o nome '{safe_id}'.")
    staging_root.mkdir(parents=True, exist_ok=True)
    final.parent.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix=f".build-{safe_id}-", dir=staging_root))
    try:
        (staging / "blast").mkdir()
        (staging / "bowtie2").mkdir()
        here = Path(__file__).resolve().parent
        build_args = [sys.executable, str(here / "build_competitive_panel.py")]
        for category, paths in sources_by_category.items():
            for path in paths or []:
                if str(path or "").strip():
                    build_args.extend(["--source", f"{category}={Path(path).resolve()}"])
        build_args.extend(["--out-fasta", str(staging / "panel.fa"), "--out-labels", str(staging / "labels.tsv")])
        _run_checked(build_args)
        _run_checked([
            "makeblastdb", "-in", str(staging / "panel.fa"), "-dbtype", "nucl",
            "-parse_seqids", "-out", str(staging / "blast" / "panel"),
        ], log_path=staging / "makeblastdb.log")
        _run_checked([
            "bowtie2-build", "--threads", str(max(1, int(threads))),
            str(staging / "panel.fa"), str(staging / "bowtie2" / "panel"),
        ], log_path=staging / "bowtie2-build.log")
        _run_checked([
            sys.executable, str(here / "finalize_panel.py"),
            "--staging", str(staging), "--final", str(final), "--panel-id", safe_id,
            "--allow-category-subset",
        ])
    finally:
        shutil.rmtree(staging, ignore_errors=True)
    return get_panel(safe_id, root)


def export_panel_archive(panel_id: str, out_root: str | Path, archive_path: str | Path) -> Path:
    info = get_panel(panel_id, out_root)
    panel_dir = Path(info["panel_dir"])
    destination = Path(archive_path).resolve()
    destination.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{destination.name}.", suffix=".tmp", dir=destination.parent)
    os.close(fd)
    tmp_path = Path(tmp_name)
    try:
        with tarfile.open(tmp_path, "w:gz") as tar:
            for item in sorted(panel_dir.rglob("*")):
                if item.is_symlink():
                    raise ValueError(f"Link simbólico não permitido na exportação do painel: {item}")
                if not item.is_file() or item.name.startswith(".") or item.name.endswith(".tmp"):
                    continue
                arcname = f"{info['panel_id']}/{item.relative_to(panel_dir).as_posix()}"
                tar.add(item, arcname=arcname, recursive=False)
        replace_atomic(tmp_path, destination)
        fsync_directory(destination.parent)
    finally:
        if tmp_path.exists():
            tmp_path.unlink()
    return destination


def _validate_tar_member(member: tarfile.TarInfo) -> tuple[str, Path]:
    if member.issym() or member.islnk() or member.ischr() or member.isblk() or member.isfifo() or member.isdev():
        raise ValueError(f"Entrada especial ou link não permitido no pacote: {member.name}")
    pax_headers = getattr(member, "pax_headers", None) or {}
    if any(str(k).startswith("GNU.sparse") for k in pax_headers):
        raise ValueError(f"Entrada esparsa não permitida no pacote: {member.name}")
    raw = member.name.replace("\\", "/")
    if raw.startswith("/") or re.match(r"^[A-Za-z]:", raw):
        raise ValueError(f"Caminho absoluto não permitido no pacote: {member.name}")
    parts = [part for part in raw.split("/") if part]
    if not parts or any(part in {".", ".."} for part in parts):
        raise ValueError(f"Caminho inseguro no pacote: {member.name}")
    return parts[0], Path(*parts[1:]) if len(parts) > 1 else Path()


def _compare_constructor_versions(manifest: dict) -> list[str]:
    warnings: list[str] = []
    archived = manifest.get("constructors") or {}
    for tool in ("makeblastdb", "bowtie2-build"):
        archived_ver = str((archived.get(tool) or {}).get("version") or "").strip()
        local_ver = str(tool_version(tool, include_hash=False).get("version") or "").strip()
        if archived_ver and local_ver and local_ver != "UNAVAILABLE" and archived_ver != local_ver:
            warnings.append(
                f"Versão de {tool} diferente da usada no pacote (pacote: {archived_ver}; local: {local_ver})."
            )
    return warnings


def import_panel_archive(archive_path: str | Path, out_root: str | Path) -> dict:
    archive = Path(archive_path).resolve()
    if not archive.is_file() or archive.stat().st_size == 0:
        raise ValueError(f"Pacote .tar.gz não encontrado ou vazio: {archive}")
    max_archive_bytes = _positive_env_int("GENEIN_PANEL_MAX_ARCHIVE_BYTES", DEFAULT_MAX_ARCHIVE_BYTES)
    max_uncompressed_bytes = _positive_env_int("GENEIN_PANEL_MAX_UNCOMPRESSED_BYTES", DEFAULT_MAX_UNCOMPRESSED_BYTES)
    max_members = _positive_env_int("GENEIN_PANEL_MAX_TAR_MEMBERS", DEFAULT_MAX_TAR_MEMBERS)
    if archive.stat().st_size > max_archive_bytes:
        raise ValueError(f"Pacote .tar.gz excede o limite de {max_archive_bytes // (1024 ** 2)} MiB.")
    root = Path(out_root).resolve()
    staging_parent = root / ".staging"
    panels_parent = root / "panels"
    staging_parent.mkdir(parents=True, exist_ok=True)
    panels_parent.mkdir(parents=True, exist_ok=True)

    staging_dir: Path | None = None
    try:
        with tarfile.open(archive, "r:gz") as tar:
            top_names: set[str] = set()
            seen_rel: set[str] = set()
            member_count = 0
            total_uncompressed = 0
            panel_id: str | None = None
            extract_dir: Path | None = None
            final_dir: Path | None = None

            for member in tar:
                member_count += 1
                if member_count > max_members:
                    raise ValueError(f"Pacote excede o limite de {max_members} entradas.")
                top, rel = _validate_tar_member(member)
                top_names.add(top)
                if len(top_names) > 1:
                    raise ValueError("O pacote deve conter exatamente uma pasta de painel na raiz.")
                if panel_id is None:
                    panel_id = validate_panel_id(top)
                    final_dir = panels_parent / panel_id
                    if final_dir.exists():
                        raise FileExistsError(f"Já existe um painel instalado com o nome '{panel_id}'.")
                    staging_dir = Path(tempfile.mkdtemp(prefix=f".import-{panel_id}-", dir=staging_parent))
                    extract_dir = staging_dir / panel_id
                    extract_dir.mkdir()
                if member.isdir():
                    continue
                if not member.isreg() or rel == Path():
                    raise ValueError(f"Membro inválido no pacote: {member.name}")
                rel_posix = rel.as_posix()
                if rel_posix in seen_rel:
                    raise ValueError(f"Entrada duplicada no pacote: {rel_posix}")
                seen_rel.add(rel_posix)
                if member.size < 0:
                    raise ValueError(f"Tamanho inválido no pacote para {member.name}")
                total_uncompressed += member.size
                if total_uncompressed > max_uncompressed_bytes:
                    raise ValueError(
                        f"Conteúdo descomprimido do pacote excede o limite de {max_uncompressed_bytes // (1024 ** 2)} MiB."
                    )
                free_bytes = shutil.disk_usage(staging_parent).free
                if free_bytes < member.size + MIN_DISK_OVERHEAD_BYTES:
                    raise ValueError("Espaço livre insuficiente em disco para importar o pacote.")
                assert extract_dir is not None
                dest = (extract_dir / rel).resolve()
                dest.relative_to(extract_dir.resolve())
                dest.parent.mkdir(parents=True, exist_ok=True)
                extracted = tar.extractfile(member)
                if extracted is None:
                    raise ValueError(f"Não foi possível extrair {member.name}")
                copied = 0
                with extracted, dest.open("wb") as handle:
                    while True:
                        buf = extracted.read(READ_CHUNK_BYTES)
                        if not buf:
                            break
                        copied += len(buf)
                        if copied > member.size or (total_uncompressed - member.size + copied) > max_uncompressed_bytes:
                            raise ValueError(f"Tamanho real excede cabeçalho ou cota do pacote: {member.name}")
                        handle.write(buf)
            if panel_id is None or extract_dir is None or final_dir is None or not seen_rel:
                raise ValueError("Pacote de painel vazio.")
            info = verify_panel_ready(extract_dir)
            if not info.get("ready"):
                raise ValueError(info.get("reason") or "Pacote falhou na conferência de integridade.")
            manifest = json.loads((extract_dir / "panel_manifest.json").read_text(encoding="utf-8"))
            warnings = _compare_constructor_versions(manifest)
            os.replace(extract_dir, final_dir)
            fsync_directory(panels_parent)
    except (tarfile.TarError, EOFError, OSError) as exc:
        if isinstance(exc, FileExistsError):
            raise
        raise ValueError(f"Pacote .tar.gz inválido ou corrompido: {exc}") from exc
    finally:
        if staging_dir is not None:
            shutil.rmtree(staging_dir, ignore_errors=True)
    imported = get_panel(panel_id, root)
    imported["version_warnings"] = warnings
    return imported


def load_panel_recipes(repo_root: str | Path) -> dict:
    path = Path(repo_root) / "config" / "panel_recipes.json"
    if not path.is_file():
        return {"schema": "genein.panel_recipes.v1", "recipes": []}
    return json.loads(path.read_text(encoding="utf-8", errors="strict"))


def _parse_sources(specs: list[str]) -> dict[str, list[Path]]:
    grouped: dict[str, list[Path]] = {}
    for spec in specs:
        if "=" not in spec:
            raise ValueError(f"Formato inválido em --source (esperado CATEGORIA=FASTA): {spec}")
        category, raw_path = spec.split("=", 1)
        if category not in CATEGORIES:
            raise ValueError(f"Categoria competitiva inválida: {category}")
        grouped.setdefault(category, []).append(Path(raw_path))
    return grouped


def main() -> None:
    def _handle_sigterm(signum, frame):  # pragma: no cover - OS signal handler
        raise SystemExit(128 + signum)

    signal.signal(signal.SIGTERM, _handle_sigterm)
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    p_pre = sub.add_parser("preflight")
    p_pre.add_argument("--out-root", required=True, type=Path)
    p_pre.add_argument("--source", action="append", required=True)
    p_pre.add_argument("--host-max-bases", type=int)

    p_build = sub.add_parser("build")
    p_build.add_argument("--panel-id", required=True)
    p_build.add_argument("--out-root", required=True, type=Path)
    p_build.add_argument("--source", action="append", required=True)
    p_build.add_argument("--host-max-bases", type=int)
    p_build.add_argument("--threads", type=int, default=2)

    p_list = sub.add_parser("list")
    p_list.add_argument("--out-root", required=True, type=Path)

    p_exp = sub.add_parser("export")
    p_exp.add_argument("--panel-id", required=True)
    p_exp.add_argument("--out-root", required=True, type=Path)
    p_exp.add_argument("--out-archive", required=True, type=Path)

    p_imp = sub.add_parser("import")
    p_imp.add_argument("--archive", required=True, type=Path)
    p_imp.add_argument("--out-root", required=True, type=Path)

    args = parser.parse_args()
    if args.command == "preflight":
        result = inspect_sources_and_gate(_parse_sources(args.source), args.out_root, host_max_bases=args.host_max_bases)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        raise SystemExit(0 if result["ok"] else 2)
    if args.command == "build":
        result = build_panel(
            args.panel_id, _parse_sources(args.source), args.out_root,
            host_max_bases=args.host_max_bases, threads=args.threads,
        )
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return
    if args.command == "list":
        print(json.dumps({"panels": list_panels(args.out_root)}, ensure_ascii=False, indent=2))
        return
    if args.command == "export":
        exported = export_panel_archive(args.panel_id, args.out_root, args.out_archive)
        print(json.dumps({"exported": str(exported)}, ensure_ascii=False))
        return
    if args.command == "import":
        imported = import_panel_archive(args.archive, args.out_root)
        print(json.dumps(imported, ensure_ascii=False, indent=2))
        return


if __name__ == "__main__":
    main()
