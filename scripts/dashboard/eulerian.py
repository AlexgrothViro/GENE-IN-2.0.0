# SPDX-License-Identifier: GPL-3.0-or-later
"""Dashboard resolution, storage, and reporting for Eulerian decoy evaluations."""
from __future__ import annotations

import json
import os
from pathlib import Path
import re

from input_validation import validate_run_id
from evidence_dashboard import atomic_json
from common import sha256_file
from eulerian_decoy import COVERAGE_SCOPE, QUERIES_SNAPSHOT, REFERENCE_SNAPSHOT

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
    if not re.fullmatch(r"[A-Za-z0-9_.-]{1,80}", raw_name) or ".." in raw_name:
        raise ValueError("Identificador de banco inválido.")
    alias = config._DB_ALIAS.get(raw_name, raw_name)
    if not re.fullmatch(r"[A-Za-z0-9_.-]{1,80}", alias) or ".." in alias:
        raise ValueError("Identificador de banco inválido.")
    search_roots: list[Path] = []
    work_root = os.environ.get("GENEIN_WORK_ROOT", "").strip()
    if work_root:
        search_roots.append(Path(work_root))
    home_work = Path.home() / ".gene-in"
    if home_work.is_dir():
        search_roots.append(home_work)
    search_roots.append(root)
    for base in search_roots:
        base_resolved = base.resolve()
        for name in (alias, raw_name):
            for ext in ("fa", "fasta"):
                path = base / "data" / "ref" / f"{name}.{ext}"
                resolved = path.resolve()
                if resolved.is_relative_to(base_resolved) and resolved.is_file() and resolved.stat().st_size > 0:
                    return resolved
    return None


def _infer_run_reference(run_id: str, root: Path) -> tuple[str, Path | None]:
    meta = _read_json_if_valid(root / "results" / "runs" / run_id / "metadata.json") or {}
    params = meta.get("params") if isinstance(meta.get("params"), dict) else {}
    db_name = str(params.get("db") or "").strip()
    if db_name:
        found = _db_fasta_for_name(db_name, root)
        if found is not None:
            return db_name, found
    resolved_cfg = _read_json_if_valid(root / "results" / "runs" / run_id / "resolved_config.json") or {}
    cfg_db = str(
        ((resolved_cfg.get("database") or {}).get("id"))
        or ((resolved_cfg.get("pipeline") or {}).get("DB"))
        or ""
    ).strip()
    if cfg_db:
        found = _db_fasta_for_name(cfg_db, root)
        if found is not None:
            return cfg_db, found
    ev_run = _evidence_runs_root(repo_root=root) / run_id
    prov = _read_json_if_valid(ev_run / "provenance.json") or {}
    prov_params = prov.get("parameters") if isinstance(prov.get("parameters"), dict) else {}
    prov_db = str(prov_params.get("db") or "").strip()
    if prov_db:
        found = _db_fasta_for_name(prov_db, root)
        if found is not None:
            return prov_db, found
    return db_name or cfg_db or prov_db, None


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
    candidates: list[Path] = []
    if (ev_dir / "SUCCESS.json").is_file():
        candidates.append(ev_dir / "candidate_sequences.fa")
    candidates.extend([
        legacy_dir / "hit_contigs.fasta",
        legacy_dir / "assembly_contigs.fa",
    ])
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
    source_run_id = str(params.get("source_run_id") or "").strip()
    explicit_input = any(str(params.get(key) or "").strip() for key in ("queries_fasta", "reference_fasta", "db"))
    replay_path = None
    replay_sha256 = None
    original = {}
    mode = "alternative" if source_run_id and explicit_input else "standalone"
    if source_run_id and not explicit_input:
        source_run_id = validate_run_id(source_run_id)
        ev_dir = _evidence_runs_root(repo_root=root) / source_run_id
        integrated = ev_dir / ARTIFACT_FILES["json"]
        if (ev_dir / "SUCCESS.json").is_file() and integrated.is_file():
            report = _read_json_if_valid(integrated)
            original = report.get("provenance", {}) if _is_valid_eulerian_report(report) else {}
            if not isinstance(original, dict):
                original = {}
            snapshots = original.get("input_snapshots") or {}
            query_name = snapshots.get("queries") if isinstance(snapshots, dict) else None
            if (query_name not in {"candidate_sequences.fa", QUERIES_SNAPSHOT}
                    or snapshots.get("reference") != REFERENCE_SNAPSHOT
                    or original.get("coverage_scope") != COVERAGE_SCOPE
                    or not original.get("routing_config")):
                raise ValueError("O controle integrado não tem insumos e parâmetros preservados para reprodução. Use uma avaliação avulsa com referência explícita.")
            queries_fasta, reference_fasta = ev_dir / query_name, ev_dir / REFERENCE_SNAPSHOT
            if not all(path.is_file() and not path.is_symlink() for path in (queries_fasta, reference_fasta)):
                raise ValueError("Os FASTA preservados do controle integrado não estão disponíveis.")
            replay_path = integrated
            replay_sha256 = sha256_file(integrated)
            db_name = ""
            mode = "replay"
        else:
            mode = "catalog"
    if replay_path is None:
        queries_fasta, source_run_id = resolve_queries_fasta(params, root)
        reference_fasta, db_name = resolve_reference_fasta(params, root, source_run_id=source_run_id)
    replicates = validate_replicates(params.get("replicates"))
    seed_value = params.get("seed")
    seed = validate_seed(original.get("base_seed") if seed_value in (None, "") else seed_value)
    return {
        "queries_fasta": queries_fasta,
        "reference_fasta": reference_fasta,
        "replicates": replicates,
        "seed": seed,
        "source_run_id": source_run_id,
        "db": db_name,
        "evaluation_mode": mode,
        "replay_path": replay_path,
        "replay_sha256": replay_sha256,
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
        "evaluation_mode": meta.get("evaluation_mode", ""),
        "replay_sha256": meta.get("replay_sha256"),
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


def _is_valid_eulerian_report(report: dict | None) -> bool:
    return bool(
        isinstance(report, dict)
        and report.get("schema") == "genein.eulerian_decoy.v1"
        and report.get("verdict_modified") is False
    )


def load_eulerian_result(*, eval_id: str = "", run_id: str = "", repo_root: Path | None = None) -> dict:
    root = Path(repo_root) if repo_root else config.get_repo_root()
    if eval_id:
        safe_eval = validate_run_id(eval_id)
        eval_dir = get_eulerian_root(repo_root=root) / safe_eval
        report = _read_json_if_valid(eval_dir / "eulerian_decoy_report.json")
        if not _is_valid_eulerian_report(report):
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
        ev_dir = _evidence_runs_root(repo_root=root) / safe_run
        matches = list_eulerian_evaluations(source_run_id=safe_run, repo_root=root)
        if (ev_dir / "SUCCESS.json").is_file():
            integrated = ev_dir / ARTIFACT_FILES["json"]
            in_run_report = _read_json_if_valid(integrated)
            if _is_valid_eulerian_report(in_run_report):
                integrated_sha256 = sha256_file(integrated)
                for match in matches:
                    if match["evaluation_mode"] == "replay" and match["replay_sha256"] == integrated_sha256:
                        result = load_eulerian_result(eval_id=match["eval_id"], repo_root=root)
                        if result["found"]:
                            return result
                return {
                    "found": True,
                    "eval_id": "",
                    "source_run_id": safe_run,
                    "source": "run",
                    "metadata": {"source_run_id": safe_run},
                    "report": in_run_report,
                }
        for match in matches:
            result = load_eulerian_result(eval_id=match["eval_id"], repo_root=root)
            if result["found"]:
                return result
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
