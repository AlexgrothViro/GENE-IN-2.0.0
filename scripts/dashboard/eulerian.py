# SPDX-License-Identifier: GPL-3.0-or-later
"""Dashboard resolution, storage, and reporting for Eulerian decoy evaluations."""
from __future__ import annotations

import json
import os
from pathlib import Path

from input_validation import validate_run_id
from evidence_dashboard import atomic_json

from dashboard import config
from dashboard.evidence_options import local_path


MAX_REPLICATES = 20
DEFAULT_REPLICATES = 1
DEFAULT_SEED = 20261202
ARTIFACT_FILES = {
    "json": "eulerian_decoy_report.json",
    "md": "eulerian_decoy_report.md",
    "tsv": "eulerian_decoy_queries.tsv",
}


def get_eulerian_root(*, repo_root: Path | None = None) -> Path:
    output_root = os.environ.get("GENEIN_OUTPUT_ROOT", "").strip()
    if output_root:
        return Path(output_root) / "eulerian_decoy"
    root = Path(repo_root) if repo_root else config.get_repo_root()
    return root / "results" / "eulerian_decoy"


def _evidence_runs_root(*, repo_root: Path | None = None) -> Path:
    output_root = os.environ.get("GENEIN_OUTPUT_ROOT", "").strip()
    if output_root:
        return Path(output_root) / "evidence" / "runs"
    root = Path(repo_root) if repo_root else config.get_repo_root()
    return root / "results" / "evidence" / "runs"


def validate_replicates(value: object) -> int:
    if value in (None, ""):
        return DEFAULT_REPLICATES
    if isinstance(value, bool):
        raise ValueError("Número de réplicas inválido.")
    try:
        parsed = int(value)
    except (TypeError, ValueError) as exc:
        raise ValueError("Número de réplicas inválido.") from exc
    if not 1 <= parsed <= MAX_REPLICATES:
        raise ValueError(f"O número de réplicas deve ficar entre 1 e {MAX_REPLICATES}.")
    return parsed


def validate_seed(value: object) -> int:
    if value in (None, ""):
        return DEFAULT_SEED
    if isinstance(value, bool):
        raise ValueError("Semente inválida.")
    try:
        parsed = int(value)
    except (TypeError, ValueError) as exc:
        raise ValueError("Semente inválida; informe um inteiro não negativo.") from exc
    if parsed < 0:
        raise ValueError("Semente inválida; informe um inteiro não negativo.")
    return parsed


def _read_json_if_valid(path: Path) -> dict | None:
    if not path.is_file():
        return None
    try:
        payload = json.loads(path.read_text(encoding="utf-8", errors="strict"))
        return payload if isinstance(payload, dict) else None
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return None


def _db_fasta_for_name(db_name: str, root: Path) -> Path | None:
    raw_name = str(db_name or "").strip()
    if not raw_name:
        return None
    alias = config._DB_ALIAS.get(raw_name, raw_name)
    candidates: list[Path] = []
    work_root = os.environ.get("GENEIN_WORK_ROOT", "").strip()
    if work_root:
        candidates.append(Path(work_root) / "data" / "ref" / f"{alias}.fa")
        candidates.append(Path(work_root) / "data" / "ref" / f"{alias}.fasta")
    candidates.extend([
        root / "data" / "ref" / f"{alias}.fa",
        root / "data" / "ref" / f"{alias}.fasta",
        root / "data" / "ref" / f"{raw_name}.fa",
    ])
    for path in candidates:
        if path.is_file() and path.stat().st_size > 0:
            return path.resolve()
    return None


def _infer_run_reference(run_id: str, root: Path) -> tuple[str, Path | None]:
    meta = _read_json_if_valid(root / "results" / "runs" / run_id / "metadata.json") or {}
    params = meta.get("params") if isinstance(meta.get("params"), dict) else {}
    db_name = str(params.get("db") or "").strip()
    if db_name:
        found = _db_fasta_for_name(db_name, root)
        if found is not None:
            return db_name, found
    ev_run = _evidence_runs_root(repo_root=root) / run_id
    prov = _read_json_if_valid(ev_run / "provenance.json") or {}
    prov_params = prov.get("parameters") if isinstance(prov.get("parameters"), dict) else {}
    prov_db = str(prov_params.get("db") or "").strip()
    if prov_db:
        found = _db_fasta_for_name(prov_db, root)
        if found is not None:
            return prov_db, found
    return db_name or prov_db, None


def resolve_queries_fasta(params: dict, root: Path) -> tuple[Path, str]:
    raw_queries = str(params.get("queries_fasta") or "").strip()
    source_run_id = str(params.get("source_run_id") or "").strip()
    if raw_queries:
        resolved = local_path(raw_queries, root, "as consultas FASTA")
        if not resolved.is_file() or resolved.stat().st_size == 0:
            raise ValueError("Arquivo FASTA de consultas não encontrado ou vazio.")
        return resolved, validate_run_id(source_run_id) if source_run_id else ""
    if not source_run_id:
        raise ValueError("Informe uma execução anterior ou um arquivo FASTA de consultas.")
    run_id = validate_run_id(source_run_id)
    ev_dir = _evidence_runs_root(repo_root=root) / run_id
    legacy_dir = root / "results" / "runs" / run_id
    candidates = [
        ev_dir / "candidate_sequences.fa",
        legacy_dir / "hit_contigs.fasta",
        legacy_dir / "assembly_contigs.fa",
    ]
    work_dir = root / "results" / "dashboard-work" / run_id / "results" / "short_fragments"
    if work_dir.is_dir():
        candidates.extend(sorted(work_dir.glob("*_candidate_queries.fa")))
    for path in candidates:
        if path.is_file() and path.stat().st_size > 0:
            return path.resolve(), run_id
    raise ValueError(
        f"A execução {run_id} não possui arquivo FASTA de consultas/candidatos disponível para comparar."
    )


def resolve_reference_fasta(params: dict, root: Path, *, source_run_id: str = "") -> tuple[Path, str]:
    raw_ref = str(params.get("reference_fasta") or "").strip()
    db_name = str(params.get("db") or "").strip()
    if raw_ref:
        resolved = local_path(raw_ref, root, "a referência FASTA")
        if not resolved.is_file() or resolved.stat().st_size == 0:
            raise ValueError("Arquivo FASTA de referência não encontrado ou vazio.")
        return resolved, db_name
    if db_name:
        found = _db_fasta_for_name(db_name, root)
        if found is None:
            raise ValueError(f"FASTA do banco '{db_name}' não encontrado em data/ref. Prepare o banco ou informe o caminho FASTA.")
        return found, db_name
    if source_run_id:
        inferred_db, inferred_path = _infer_run_reference(source_run_id, root)
        if inferred_path is not None:
            return inferred_path, inferred_db
    raise ValueError("Informe o banco preparado ou o caminho do arquivo FASTA de referência.")


def resolve_eulerian_inputs(params: dict, root: Path) -> dict:
    if not isinstance(params, dict):
        raise ValueError("Parâmetros inválidos para comparação com decoy euleriano.")
    queries_fasta, source_run_id = resolve_queries_fasta(params, root)
    reference_fasta, db_name = resolve_reference_fasta(params, root, source_run_id=source_run_id)
    replicates = validate_replicates(params.get("replicates"))
    seed = validate_seed(params.get("seed"))
    return {
        "queries_fasta": queries_fasta,
        "reference_fasta": reference_fasta,
        "replicates": replicates,
        "seed": seed,
        "source_run_id": source_run_id,
        "db": db_name,
    }


def write_eulerian_metadata(eval_dir: Path, payload: dict) -> None:
    eval_dir.mkdir(parents=True, exist_ok=True)
    atomic_json(eval_dir / "metadata.json", payload)


def _evaluation_summary(eval_dir: Path, meta: dict, report: dict) -> dict:
    summary = report.get("summary") or {}
    prov = report.get("provenance") or {}
    return {
        "eval_id": eval_dir.name,
        "source_run_id": meta.get("source_run_id", ""),
        "db": meta.get("db", ""),
        "created_at": meta.get("created_at") or prov.get("timestamp_utc") or "",
        "replicates": int(prov.get("replicates") or meta.get("replicates") or 1),
        "seed": int(prov.get("base_seed") if prov.get("base_seed") is not None else meta.get("seed", DEFAULT_SEED)),
        "total_queries": summary.get("total_queries", 0),
        "original_hit_candidates": summary.get("original_hit_candidates", 0),
        "alert_candidates": summary.get("alert_candidates", 0),
    }


def list_eulerian_evaluations(source_run_id: str | None = None, *, repo_root: Path | None = None) -> list[dict]:
    root = get_eulerian_root(repo_root=repo_root)
    if not root.is_dir():
        return []
    target_run = validate_run_id(source_run_id) if source_run_id else ""
    items: list[dict] = []
    for entry in root.iterdir():
        if not entry.is_dir() or entry.name.startswith("."):
            continue
        report = _read_json_if_valid(entry / "eulerian_decoy_report.json")
        if report is None:
            continue
        meta = _read_json_if_valid(entry / "metadata.json") or {}
        if target_run and meta.get("source_run_id") != target_run:
            continue
        items.append(_evaluation_summary(entry, meta, report))
    items.sort(key=lambda item: (item.get("created_at") or "", item.get("eval_id") or ""), reverse=True)
    return items


def load_eulerian_result(*, eval_id: str = "", run_id: str = "", repo_root: Path | None = None) -> dict:
    root = Path(repo_root) if repo_root else config.get_repo_root()
    if eval_id:
        safe_eval = validate_run_id(eval_id)
        eval_dir = get_eulerian_root(repo_root=root) / safe_eval
        report = _read_json_if_valid(eval_dir / "eulerian_decoy_report.json")
        if report is None:
            return {"found": False}
        meta = _read_json_if_valid(eval_dir / "metadata.json") or {}
        return {
            "found": True,
            "eval_id": safe_eval,
            "source_run_id": meta.get("source_run_id", ""),
            "source": "posthoc",
            "metadata": meta,
            "report": report,
        }
    if run_id:
        safe_run = validate_run_id(run_id)
        in_run_report = _read_json_if_valid(_evidence_runs_root(repo_root=root) / safe_run / "eulerian_decoy_report.json")
        if in_run_report is not None:
            return {
                "found": True,
                "eval_id": "",
                "source_run_id": safe_run,
                "source": "run",
                "metadata": {"source_run_id": safe_run},
                "report": in_run_report,
            }
        matches = list_eulerian_evaluations(source_run_id=safe_run, repo_root=root)
        if matches:
            return load_eulerian_result(eval_id=matches[0]["eval_id"], repo_root=root)
    return {"found": False}


def resolve_eulerian_artifact(eval_id: str, artifact_type: str, *, repo_root: Path | None = None) -> Path:
    filename = ARTIFACT_FILES.get(artifact_type)
    if not filename:
        raise ValueError("Tipo de artefato euleriano inválido.")
    safe_eval = validate_run_id(eval_id)
    base_dir = get_eulerian_root(repo_root=repo_root).resolve()
    target = (base_dir / safe_eval / filename).resolve()
    target.relative_to(base_dir)
    if not target.is_file():
        raise FileNotFoundError("Artefato euleriano não encontrado.")
    return target
