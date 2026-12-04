#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
from __future__ import annotations

import argparse
import json
from pathlib import Path

try:
    from .activation_policy import (
        load_experimental_activation_policy,
        load_public_activation_policy,
    )
    from .common import as_float, as_int, interval_size, parse_intervals, write_text_atomic
    from .evidence_contract import evidence_label, promote_for_public_output, public_review_label
except ImportError:
    from activation_policy import (
        load_experimental_activation_policy,
        load_public_activation_policy,
    )
    from common import as_float, as_int, interval_size, parse_intervals, write_text_atomic
    from evidence_contract import evidence_label, promote_for_public_output, public_review_label


def _format_bp(value: int) -> str:
    return f"{int(value):,}".replace(",", ".")


def _format_breadth_pct(value: float) -> str:
    pct = max(0.0, float(value) * 100.0)
    if abs(pct - round(pct)) < 1e-6:
        return f"{int(round(pct))}%"
    return f"{pct:.1f}%".replace(".", ",")


def _aligned_bp_for_candidates(items: list[dict]) -> int | None:
    if not items:
        return None
    grouped: dict[tuple[str, str], list[dict]] = {}
    for item in items:
        grouped.setdefault((str(item.get("reference_id") or ""), str(item.get("segment") or "unsegmented")), []).append(item)
    total = 0
    measured = False
    for group in grouped.values():
        intervals = [iv for c in group for iv in parse_intervals(c.get("reference_intervals", ""))]
        if intervals:
            total += interval_size(intervals)
            measured = True
        else:
            fallback = max((as_int(c.get("covered_reference_bp")) for c in group), default=0)
            if fallback > 0:
                total += fallback
                measured = True
    return total if measured else None


def _zero_support_untested_loci(candidates: list[dict]) -> list[dict]:
    return [
        item for item in candidates
        if as_int(item.get("covered_reference_bp")) > 0
        and (item.get("specificity_status") or "NOT_EVALUATED") == "NOT_EVALUATED"
        and (item.get("support") or {}).get("status") == "SUPPORT_AVAILABLE"
        and as_int((item.get("support") or {}).get("unique_templates")) == 0
    ]


def _render_candidate_support_line(item: dict) -> str:
    support = item.get("support") if isinstance(item.get("support"), dict) else {}
    coverage = item.get("coverage") if isinstance(item.get("coverage"), dict) else {}
    aligned_bp = as_int(item.get("covered_reference_bp"))
    aligned_txt = f"{_format_bp(aligned_bp)} pb" if aligned_bp > 0 else "não avaliado"
    tpl_txt = (
        str(as_int(support.get("unique_templates")))
        if support.get("status") == "SUPPORT_AVAILABLE"
        else "não avaliado"
    )
    cov_txt = (
        _format_breadth_pct(as_float(coverage.get("breadth_1x")))
        if coverage.get("status") == "AVAILABLE"
        else "não avaliado"
    )
    line = (
        f"- `{item.get('candidate_id', '')}` — referência `{item.get('reference_id', '')}`, "
        f"categoria `{item.get('category', '')}`, locus `{item.get('locus_id', '')}`, "
        f"classe `{item.get('candidate_class', 'NOT_EVALUATED')}`, "
        f"Bases alinhadas à referência por similaridade: {aligned_txt}, "
        f"Templates únicos no remapeamento: {tpl_txt}, "
        f"Cobertura por reads a 1× no locus: {cov_txt}"
    )
    if (
        aligned_bp > 0
        and (item.get("specificity_status") or "NOT_EVALUATED") == "NOT_EVALUATED"
        and support.get("status") == "SUPPORT_AVAILABLE"
        and as_int(support.get("unique_templates")) == 0
    ):
        line += " *(aviso: 0 templates únicos no remapeamento e especificidade competitiva não avaliada)*"
    return line


def _support_overview(data: dict) -> tuple[str, str, str, str, list[dict]]:
    candidates = data.get("candidates", [])
    exploratory = data.get("exploratory_candidates") or []
    metrics = data.get("metrics") or {}
    coverage = data.get("coverage") if isinstance(data.get("coverage"), dict) else {}
    coverage_status = coverage.get("status", "NOT_EVALUATED")
    alerts = [dict(item) for item in (data.get("alerts") or []) if isinstance(item, dict)]

    # Aligned reference bases (similarity alignment union)
    total_aligned_bp = metrics.get("total_nonredundant_reference_bp")
    ref_cov_status = metrics.get("reference_coverage_status")
    if total_aligned_bp is None and ref_cov_status != "NOT_EVALUATED":
        total_aligned_bp = _aligned_bp_for_candidates(candidates)
    if not candidates:
        aligned_cell = "0 pb" if ref_cov_status in {None, "NO_ELIGIBLE_REFERENCE"} else f"{_format_bp(total_aligned_bp or 0)} pb"
    elif total_aligned_bp is None or ref_cov_status == "NOT_EVALUATED":
        aligned_cell = "Não avaliado"
    else:
        aligned_cell = f"{_format_bp(total_aligned_bp)} pb"

    # Remapping support and breadth_1x (strictly from status, never from zeros alone)
    measured_support = [
        c.get("support") or {}
        for c in candidates
        if isinstance(c.get("support"), dict) and c["support"].get("status") == "SUPPORT_AVAILABLE"
    ]
    measured_coverage = [
        c.get("coverage") or {}
        for c in candidates
        if isinstance(c.get("coverage"), dict) and c["coverage"].get("status") == "AVAILABLE"
    ]
    if measured_support:
        max_templates = max(as_int(item.get("unique_templates")) for item in measured_support)
        templates_cell = (
            f"{max_templates} (medido em {len(measured_support)} de {len(candidates)} locus(i))"
            if len(measured_support) < len(candidates)
            else f"{max_templates}"
        )
    else:
        templates_cell = "Não avaliado"

    if measured_coverage:
        max_breadth = max(as_float(item.get("breadth_1x")) for item in measured_coverage)
        breadth_pct_txt = _format_breadth_pct(max_breadth)
        breadth_cell = (
            f"{breadth_pct_txt} (medido em {len(measured_coverage)} de {len(candidates)} locus(i))"
            if len(measured_coverage) < len(candidates)
            else breadth_pct_txt
        )
    else:
        breadth_cell = "Não avaliado"

    zero_untested = _zero_support_untested_loci(candidates)
    existing_codes = {item.get("code") for item in alerts}
    if zero_untested and "ZERO_REMAPPING_SUPPORT_WITHOUT_COMPETITION" not in existing_codes:
        zero_bp = _aligned_bp_for_candidates(zero_untested) or 0
        zero_covs = [
            c["coverage"] for c in zero_untested
            if isinstance(c.get("coverage"), dict) and c["coverage"].get("status") == "AVAILABLE"
        ]
        cov_clause = (
            f" e {_format_breadth_pct(max(as_float(cov.get('breadth_1x')) for cov in zero_covs))} de cobertura por reads a 1×"
            if zero_covs
            else " (cobertura por reads a 1× não avaliada)"
        )
        if len(zero_untested) == len(candidates):
            msg = (
                f"Foram alinhados {_format_bp(zero_bp)} pb à referência por similaridade. "
                f"O remapeamento registrou 0 templates únicos{cov_clause}. "
                "A especificidade competitiva não foi avaliada."
            )
        else:
            loci_txt = ", ".join(str(c.get("locus_id") or "") for c in zero_untested)
            msg = (
                f"No(s) locus(i) {loci_txt}, foram alinhados {_format_bp(zero_bp)} pb à referência por similaridade. "
                f"O remapeamento registrou 0 templates únicos{cov_clause}. "
                "A especificidade competitiva não foi avaliada."
            )
        alerts.append({
            "code": "ZERO_REMAPPING_SUPPORT_WITHOUT_COMPETITION",
            "locus_ids": [str(c.get("locus_id") or "") for c in zero_untested],
            "message": msg,
        })

    if not candidates:
        exp_measured = any(
            (isinstance(item.get("support"), dict) and item["support"].get("status") == "SUPPORT_AVAILABLE")
            or (isinstance(item.get("coverage"), dict) and item["coverage"].get("status") == "AVAILABLE")
            for item in exploratory
        )
        remap_executed = exp_measured or coverage_status in {"COVERAGE_AVAILABLE", "INSUFFICIENT_COVERAGE"}
        remap_note = (
            "Remapeamento executado sem candidatos principais."
            if remap_executed
            else "Suporte por reads não avaliado."
        )
        summary_text = (
            f"Nenhum candidato principal recuperado (nível de evidência: `{data.get('evidence_level', 'NO_SIGNAL')}`). "
            f"{remap_note}"
        )
    elif not measured_support:
        if total_aligned_bp is not None and ref_cov_status != "NOT_EVALUATED":
            summary_text = (
                f"Foram alinhados {_format_bp(total_aligned_bp)} pb à referência por similaridade. "
                "Suporte por reads não avaliado."
            )
        else:
            summary_text = "Suporte por reads não avaliado."
    elif len(zero_untested) == len(candidates):
        zero_msg = next(
            (item.get("message", "") for item in alerts if item.get("code") == "ZERO_REMAPPING_SUPPORT_WITHOUT_COMPETITION"),
            "",
        )
        summary_text = zero_msg or (
            f"Foram alinhados {_format_bp(total_aligned_bp or 0)} pb à referência por similaridade. "
            f"O remapeamento registrou 0 templates únicos e {breadth_cell} de cobertura por reads a 1×. "
            "A especificidade competitiva não foi avaliada."
        )
    else:
        max_templates = max(as_int(item.get("unique_templates")) for item in measured_support)
        aligned_prefix = (
            f"Foram alinhados {_format_bp(total_aligned_bp)} pb à referência por similaridade. "
            if total_aligned_bp is not None and ref_cov_status != "NOT_EVALUATED"
            else ""
        )
        summary_text = (
            f"{aligned_prefix}Templates únicos no remapeamento: {max_templates}; "
            f"cobertura por reads a 1× no locus: {breadth_cell}."
        )
        if zero_untested:
            loci_txt = ", ".join(str(c.get("locus_id") or "") for c in zero_untested)
            summary_text += f" Aviso de zero templates sem competição restrito ao(s) locus(i): {loci_txt}."

    return aligned_cell, templates_cell, breadth_cell, summary_text, alerts


def _load_policy(args: argparse.Namespace) -> dict | None:
    """Resolve --activation-policy/--experimental-activation-policy, if given.

    Both public and experimental policies validate identically (Astra: the
    same technical completion path for experiments and public runs); the
    only difference is which record is authoritative for this export. When
    neither flag is given, ``None`` preserves the historical default of
    validating against the active public policy.
    """
    if getattr(args, "experimental_activation_policy", None):
        return load_experimental_activation_policy(
            args.experimental_activation_policy, profiles_path=args.profiles,
        )
    if getattr(args, "activation_policy", None):
        return load_public_activation_policy(args.activation_policy, profiles_path=args.profiles)
    return None


def render(
    data: dict,
    *,
    validated: bool = False,
    compatibility_mode: str | None = None,
    run_dir=None,
) -> str:
    if not validated:
        data = promote_for_public_output(data, compatibility_mode=compatibility_mode)
    if isinstance(data.get("samples"), list):
        raise ValueError("batch evidence must be rendered by summarize_batch.py")
    specificity = data["specificity"].get("status", "NOT_EVALUATED")
    coverage = data["coverage"].get("status", "NOT_EVALUATED")
    controls = data["controls"].get("status", "NOT_EVALUATED")
    candidates = data.get("candidates", [])
    exploratory = data.get("exploratory_candidates") or []
    metrics = data.get("metrics") or {}
    qualification = metrics.get("qualification_status", "NOT_EVALUATED")
    if metrics.get("qualification_rule") and qualification == "QUALIFIED":
        qualification = f"{qualification} ({metrics['qualification_rule']})"
    caveats = list(data["caveats"])
    if candidates:
        caveats.insert(0, "As sequências estão disponíveis para triagem humana; recuperação não confirma origem viral nem espécie.")
    aligned_cell, templates_cell, breadth_cell, support_summary_text, effective_alerts = _support_overview(data)
    caveat_lines = "\n".join(f"- {item}" for item in dict.fromkeys(caveats)) or "- Nenhuma."
    candidate_lines = "\n".join(
        _render_candidate_support_line(item) for item in candidates
    ) or "- Nenhum candidato recuperado nas condições avaliadas."
    if exploratory:
        candidate_lines += (
            f"\n\n{len(exploratory)} locus(i) exploratório(s) em `exploratory_candidates` (alinhamento abaixo de "
            "20 pb ou melhor hit fora do alvo); não entram no veredito nem na cobertura principal."
        )
    mode_notice = (
        "**ANÁLISE:** resultados calculados com os parâmetros configurados. Uso para pesquisa e triagem "
        "bioinformática, não para diagnóstico; confirme candidatos por método molecular independente."
    )
    alert_lines = "".join(
        f"\n>\n> **Atenção — {item.get('code', '')}:** {item.get('message', '')}"
        for item in effective_alerts
    )
    details = ""
    detailed_artifacts = False
    eulerian_section = ""
    if run_dir is not None:
        run_path = Path(run_dir)
        detailed_artifacts = any(
            (run_path / name).is_file()
            for name in ("fragment_evidence.tsv", "locus_evidence.tsv", "hsp_evidence.tsv")
        )
        try:
            from .report_details import render_details
        except ImportError:
            from report_details import render_details
        if detailed_artifacts:
            details = render_details(run_path, data)
        eulerian_path = run_path / "eulerian_decoy_report.json"
        if eulerian_path.is_file():
            eulerian = json.loads(eulerian_path.read_text(encoding="utf-8", errors="strict"))
            prov = eulerian.get("provenance") or {}
            summ = eulerian.get("summary") or {}
            reps = int(prov.get("replicates") or 1)
            rep_word = "réplica" if reps == 1 else "réplicas"
            coverage_note = (
                "A cobertura usa as consultas com hit original elegível nas duas buscas. Empates entre posições ficam fora da cobertura."
                if prov.get("coverage_scope") == "original_hit_queries_unambiguous_clusters"
                else "A cobertura registrada nesta versão do controle pode somar consultas diferentes em cada busca."
            )
            bin_rows = "\n".join(
                f"| {row.get('label', '')} | {row.get('summary_text', '')} | "
                f"{row.get('original_covered_ref_bp', 0)} | {row.get('decoy_max_observed_covered_ref_bp', 0)} |"
                for row in (eulerian.get("by_length_bin") or [])
            )
            eulerian_section = f"""## Controle analítico — Decoy euleriano

- Controle paralelo ao veredito principal (`DETECTED` / `REVIEW` / `NO_SIGNAL` inalterado).
- Método: `{prov.get('method', '')}` | Semente: `{prov.get('base_seed', '')}` | Réplicas: `{reps}` | SHA-256 da referência: `{prov.get('input_reference_sha256', '')}`
- Alertas contra o maior escore observado no decoy: {summ.get('alert_candidates', 0)} de {summ.get('original_hit_candidates', 0)} candidato(s) com hit original.
- {coverage_note}

| Faixa | Candidatos com alerta / total (em {reps} {rep_word}) | Cobertura original (pb) | Maior cobertura observada no decoy (pb) |
|---|---|---|---|
{bin_rows}

"""
    candidate_section = (
        f"## Candidatos medidos\n\n{candidate_lines}"
        if not detailed_artifacts
        else "## Candidatos\n\nOs candidatos recuperados e suas métricas aparecem na tabela por locus abaixo."
        + (f"\n\n{len(exploratory)} locus(i) exploratório(s) ficam em `exploratory_candidates` e fora do veredito."
           if exploratory else "")
    )
    return f"""# Gene-In 2.0 — relatório de evidência — {data['sample_id']}

> {mode_notice}{alert_lines}

## Estado público

| Dimensão | Valor |
|---|---|
| Run ID | `{data['run_id']}` |
| Execução | `{data['execution_status']}` |
| Resultado da análise | `{public_review_label(data['analysis_outcome'])}` |
| Recuperação | {evidence_label(data)} |
| Rótulo para revisão | `{public_review_label(data['evidence_level'])}` (não representa confirmação viral) |
| Qualificação da amostra | `{qualification}` |
| Especificidade no painel | `{specificity}` |
| Cobertura | `{coverage}` |
| Bases alinhadas à referência por similaridade | {aligned_cell} |
| Templates únicos no remapeamento | {templates_cell} |
| Cobertura por reads a 1× no locus | {breadth_cell} |
| Controles | `{controls}` |

**Alinhamento e suporte por reads:** {support_summary_text}

{candidate_section}

## Observações técnicas

{caveat_lines}

{eulerian_section}{details}

"""


def main() -> None:
    parser = argparse.ArgumentParser(description="Export an evidence report")
    parser.add_argument("--json", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument(
        "--compatibility-mode",
        choices=["explicit_legacy_adaptation"],
    )
    policy_group = parser.add_mutually_exclusive_group()
    policy_group.add_argument("--activation-policy")
    policy_group.add_argument("--experimental-activation-policy")
    parser.add_argument("--profiles")
    args = parser.parse_args()
    policy = _load_policy(args)
    with open(args.json, "r", encoding="utf-8", errors="strict") as handle:
        data = promote_for_public_output(
            json.load(handle), policy=policy, compatibility_mode=args.compatibility_mode,
        )
    write_text_atomic(args.out, render(data, validated=True, run_dir=Path(args.json).resolve().parent))


if __name__ == "__main__":
    main()
