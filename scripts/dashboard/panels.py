# SPDX-License-Identifier: GPL-3.0-or-later
"""Dashboard helpers for competitive panel creation, offline packages, and 1-click remapping."""
from __future__ import annotations

import os
from pathlib import Path
import re

from build_competitive_panel import CATEGORIES
from competitive_panel_manager import (
    inspect_sources_and_gate,
    list_panels,
    load_panel_recipes,
    resolved_host_limit,
    validate_panel_id,
)
from dashboard import config
from dashboard.evidence_options import local_path


class PanelGateError(ValueError):
    """Raised when competitive panel preflight fails a HOST or disk gate."""

    def __init__(self, gate: dict):
        super().__init__(gate.get("message") or "Falha na conferência do painel.")
        self.gate = gate


def get_panels_root(*, repo_root: Path | None = None) -> Path:
    output_root = os.environ.get("GENEIN_OUTPUT_ROOT", "").strip()
    if output_root:
        return Path(output_root) / "evidence_panels"
    root = Path(repo_root) if repo_root else config.get_repo_root()
    return root / "ref" / "evidence_panels"


def resolve_panel_sources(params: dict, root: Path) -> dict[str, list[Path]]:
    if not isinstance(params, dict):
        raise ValueError("Parâmetros inválidos para painel competitivo.")
    raw_sources = params.get("sources")
    if not isinstance(raw_sources, dict):
        raise ValueError("Informe os arquivos FASTA organizados por categoria.")
    resolved: dict[str, list[Path]] = {}
    for category, values in raw_sources.items():
        if category not in CATEGORIES:
            raise ValueError(f"Categoria competitiva inválida: {category}")
        if isinstance(values, str):
            items = [line.strip() for line in values.splitlines() if line.strip()]
        elif isinstance(values, list):
            items = [str(line or "").strip() for line in values if str(line or "").strip()]
        else:
            raise ValueError(f"Lista de arquivos inválida para a categoria {category}.")
        paths: list[Path] = []
        for item in items:
            paths.append(local_path(item, root, f"FASTA ({category})"))
        if paths:
            resolved[category] = paths
    return resolved


def preflight_panel_build(params: dict, root: Path) -> dict:
    sources = resolve_panel_sources(params, root)
    panels_root = get_panels_root(repo_root=root)
    host_limit = params.get("host_max_bases")
    if host_limit in (None, ""):
        host_limit_val = None
    elif isinstance(host_limit, bool) or int(host_limit) <= 0:
        raise ValueError("Limite de bases HOST inválido.")
    else:
        host_limit_val = int(host_limit)
    return inspect_sources_and_gate(
        sources,
        panels_root,
        host_max_bases=host_limit_val,
    )


def resolve_database_remapping_source(db_name: str, root: Path) -> dict:
    raw = str(db_name or "").strip()
    if not raw:
        return {"ready": False, "db": "", "reason": "Nenhum banco viral selecionado na etapa Banco."}
    if not re.fullmatch(r"[A-Za-z0-9_.-]{1,80}", raw) or ".." in raw:
        raise ValueError("Identificador de banco inválido.")
    alias = config._DB_ALIAS.get(raw, raw)
    if not re.fullmatch(r"[A-Za-z0-9_.-]{1,80}", alias) or ".." in alias:
        raise ValueError("Identificador de banco inválido.")
    work_root = os.environ.get("GENEIN_WORK_ROOT", "").strip()
    search_roots: list[Path] = []
    if work_root:
        search_roots.append(Path(work_root))
    home_work = Path.home() / ".gene-in"
    if home_work.is_dir():
        search_roots.append(home_work)
    search_roots.append(Path(root))

    found_ref: Path | None = None
    for base in search_roots:
        base_resolved = base.resolve()
        for candidate in (base / "data" / "ref" / f"{alias}.fa", base / "data" / "ref" / f"{raw}.fa"):
            resolved = candidate.resolve()
            if resolved.is_relative_to(base_resolved) and resolved.is_file() and resolved.stat().st_size > 0:
                found_ref = resolved
                break
        if found_ref:
            break

    found_index: Path | None = None
    for base in search_roots:
        base_resolved = base.resolve()
        for name in (alias, raw):
            prefix = base / "bowtie2" / name
            bt2 = all(Path(f"{prefix}.{ext}.bt2").is_file() for ext in ("1", "2", "3", "4", "rev.1", "rev.2"))
            bt2l = all(Path(f"{prefix}.{ext}.bt2l").is_file() for ext in ("1", "2", "3", "4", "rev.1", "rev.2"))
            if bt2 or bt2l:
                resolved = prefix.resolve()
                if resolved.is_relative_to(base_resolved):
                    found_index = resolved
                    break
        if found_index:
            break

    if not found_ref or not found_index:
        return {
            "ready": False,
            "db": alias,
            "reference": "",
            "index": "",
            "reason": f"Banco '{alias}' sem FASTA/índice Bowtie2 completo. Prepare o banco antes na etapa Banco ou em Configuração.",
        }
    return {
        "ready": True,
        "db": alias,
        "reference": str(found_ref),
        "index": str(found_index),
        "reason": "Pronto para remapeamento em 1 clique.",
    }


def panels_overview(root: Path) -> dict:
    panels_root = get_panels_root(repo_root=root)
    return {
        "panels": list_panels(panels_root),
        "recipes": load_panel_recipes(root),
        "default_host_max_bases": resolved_host_limit(),
    }


def validate_build_panel_params(params: dict, root: Path) -> dict:
    panel_id = validate_panel_id(str(params.get("panel_id") or ""))
    panels_root = get_panels_root(repo_root=root)
    if (panels_root / "panels" / panel_id).exists():
        raise FileExistsError(f"Já existe um painel instalado com o nome '{panel_id}'.")
    sources = resolve_panel_sources(params, root)
    gate = preflight_panel_build(params, root)
    if not gate["ok"]:
        raise PanelGateError(gate)
    return {"panel_id": panel_id, "panels_root": panels_root, "sources": sources, "gate": gate}
