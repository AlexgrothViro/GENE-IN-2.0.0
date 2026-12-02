#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Eulerian dinucleotide-preserving decoy control and paired BLAST comparison."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from datetime import datetime, timezone
import hashlib
import os
from pathlib import Path
import random
import re
import shutil
import subprocess
import tempfile

try:
    from .activation_policy import (
        load_experimental_activation_policy,
        load_public_activation_policy,
    )
    from .blast_router import profile_parameters, run_router
    from .common import (
        blast_db_arg,
        interval_size,
        read_fasta,
        sha256_file,
        write_json_atomic,
        write_text_atomic,
        write_tsv_atomic,
    )
except ImportError:
    from activation_policy import (
        load_experimental_activation_policy,
        load_public_activation_policy,
    )
    from blast_router import profile_parameters, run_router
    from common import (
        blast_db_arg,
        interval_size,
        read_fasta,
        sha256_file,
        write_json_atomic,
        write_text_atomic,
        write_tsv_atomic,
    )


EULERIAN_METHOD = "altschul_erickson_dinuc_v1"
EULERIAN_SCHEMA = "genein.eulerian_decoy.v1"
DEFAULT_SEED = 20261202
DEFAULT_REPLICATES = 1
MAX_REPLICATES = 20

_ACGT_SPLIT_RE = re.compile(r"([ACGT]+)")

LENGTH_BINS = (
    ("lt20", "<20 pb", 0, 19),
    ("20_39", "20–39 pb", 20, 39),
    ("40_59", "40–59 pb", 40, 59),
    ("60_100", "60–100 pb", 60, 100),
    ("gt100", ">100 pb", 101, None),
)

TSV_FIELDS = [
    "qseqid",
    "query_length",
    "length_bin",
    "original_best_bitscore",
    "original_best_qcov",
    "original_best_evalue",
    "original_best_sseqid",
    "original_hit_count",
    "max_observed_decoy_bitscore",
    "replicates_meeting_or_exceeding_original",
    "replicates",
    "alert",
    "alert_message",
]


def _seed_from_token(token: str) -> int:
    return int(hashlib.sha256(token.encode("utf-8")).hexdigest()[:16], 16)


def replicate_seeds(base_seed: int, replicates: int) -> list[int]:
    """Derive deterministic replicate seeds from a single base seed."""
    return [_seed_from_token(f"{base_seed}|replicate|{index}") for index in range(1, replicates + 1)]


def _dinuc_counts(sequence: str) -> Counter[str]:
    return Counter(sequence[i : i + 2] for i in range(len(sequence) - 1))


def _shuffle_acgt_run(run: str, rng: random.Random) -> str:
    """Altschul-Erickson (1985) dinucleotide shuffle for a contiguous ACGT run."""
    if len(run) <= 2:
        return run
    edges: dict[str, list[str]] = defaultdict(list)
    for first, second in zip(run, run[1:]):
        edges[first].append(second)
    last = run[-1]

    # Wilson loop-erased random walk builds a uniform in-arborescence rooted at `last`.
    tree = {last}
    last_edge: dict[str, str] = {}
    for vertex in sorted(edges):
        if vertex in tree:
            continue
        next_hop: dict[str, str] = {}
        curr = vertex
        while curr not in tree:
            nxt = rng.choice(edges[curr])
            next_hop[curr] = nxt
            curr = nxt
        curr = vertex
        while curr not in tree:
            last_edge[curr] = next_hop[curr]
            tree.add(curr)
            curr = next_hop[curr]

    stacks: dict[str, list[str]] = {}
    for vertex, targets in edges.items():
        remaining = list(targets)
        if vertex != last:
            remaining.remove(last_edge[vertex])
            rng.shuffle(remaining)
            # Pop from the end during walk so last_edge[vertex] is taken last.
            stacks[vertex] = [last_edge[vertex], *remaining]
        else:
            rng.shuffle(remaining)
            stacks[vertex] = remaining

    curr = run[0]
    walk = [curr]
    while stacks.get(curr):
        curr = stacks[curr].pop()
        walk.append(curr)
    shuffled = "".join(walk)

    if (
        len(shuffled) != len(run)
        or shuffled[0] != run[0]
        or shuffled[-1] != run[-1]
        or _dinuc_counts(shuffled) != _dinuc_counts(run)
    ):
        raise AssertionError("Eulerian shuffle invariant check failed")
    return shuffled


def dinucleotide_shuffle(sequence: str, rng: random.Random) -> str:
    """Shuffle a nucleotide sequence preserving exact dinucleotides inside ACGT runs.

    Ambiguity symbols and masked gaps (non-ACGT characters such as N) stay fixed
    at their original coordinates so long assembly gaps are not scattered across
    the sequence.
    """
    normalized = sequence.upper()
    if not normalized:
        return ""
    parts = _ACGT_SPLIT_RE.split(normalized)
    out_parts: list[str] = []
    for index, part in enumerate(parts):
        if not part:
            continue
        if index % 2 == 1:
            out_parts.append(_shuffle_acgt_run(part, rng))
        else:
            out_parts.append(part)
    shuffled = "".join(out_parts)
    if len(shuffled) != len(normalized):
        raise AssertionError("Shuffled sequence length mismatch")
    return shuffled


def shuffle_fasta_records(records: dict[str, str], replicate_seed: int) -> list[tuple[str, str]]:
    """Deterministically shuffle every FASTA record for one decoy replicate."""
    output: list[tuple[str, str]] = []
    for seq_id, sequence in records.items():
        rec_rng = random.Random(_seed_from_token(f"{replicate_seed}|{seq_id}"))
        output.append((seq_id, dinucleotide_shuffle(sequence, rec_rng)))
    return output


def _write_fasta(path: Path, records: list[tuple[str, str]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", errors="strict", newline="\n") as handle:
        for seq_id, sequence in records:
            handle.write(f">{seq_id}\n")
            for start in range(0, len(sequence), 80):
                handle.write(sequence[start : start + 80] + "\n")


def _make_blast_db(fasta_path: Path, db_prefix: Path) -> None:
    makeblastdb = shutil.which("makeblastdb")
    if not makeblastdb:
        raise RuntimeError("makeblastdb is not available")
    db_prefix.parent.mkdir(parents=True, exist_ok=True)
    completed = subprocess.run(
        [makeblastdb, "-in", str(fasta_path), "-dbtype", "nucl", "-out", blast_db_arg(db_prefix)],
        capture_output=True,
        text=True,
        check=False,
    )
    if completed.returncode != 0:
        detail = (completed.stderr or completed.stdout or "").strip()
        raise RuntimeError(f"makeblastdb failed ({completed.returncode}): {detail}")


def _parse_blast_hits(path: Path, minimum_qcov: float) -> tuple[dict[str, list[dict]], dict[str, list[tuple[int, int]]]]:
    """Parse 16-column BLAST TSV filtered by identical query-coverage threshold."""
    hits_by_query: dict[str, list[dict]] = defaultdict(list)
    ref_intervals: dict[str, list[tuple[int, int]]] = defaultdict(list)
    if not path.is_file() or path.stat().st_size == 0:
        return hits_by_query, ref_intervals
    with path.open("r", encoding="utf-8", errors="strict") as handle:
        for raw in handle:
            line = raw.rstrip("\r\n")
            if not line:
                continue
            fields = line.split("\t")
            if len(fields) != 16:
                raise ValueError("BLAST output does not match expected 16-column format")
            qseqid, sseqid = fields[0], fields[1]
            qstart, qend, sstart, send = int(fields[6]), int(fields[7]), int(fields[8]), int(fields[9])
            evalue, bitscore = float(fields[10]), float(fields[11])
            qlen = int(fields[12])
            qcov = min(1.0, (abs(qend - qstart) + 1) / max(1, qlen))
            if qcov < minimum_qcov:
                continue
            hits_by_query[qseqid].append({
                "sseqid": sseqid,
                "bitscore": bitscore,
                "evalue": evalue,
                "qcov": qcov,
                "sstart": min(sstart, send),
                "send": max(sstart, send),
            })
            ref_intervals[sseqid].append((min(sstart, send), max(sstart, send)))
    return hits_by_query, ref_intervals


def _best_hit(hits: list[dict]) -> dict | None:
    if not hits:
        return None
    return max(hits, key=lambda item: (item["bitscore"], item["qcov"], -item["evalue"]))


def _covered_bp_for_queries(
    hits_by_query: dict[str, list[dict]],
    query_ids: set[str] | None = None,
) -> int:
    by_subject: dict[str, list[tuple[int, int]]] = defaultdict(list)
    for qseqid, hits in hits_by_query.items():
        if query_ids is not None and qseqid not in query_ids:
            continue
        for hit in hits:
            by_subject[hit["sseqid"]].append((hit["sstart"], hit["send"]))
    return sum(interval_size(intervals) for intervals in by_subject.values())


def _length_bin_for(length: int) -> tuple[str, str]:
    for bin_id, label, low, high in LENGTH_BINS:
        if length >= low and (high is None or length <= high):
            return bin_id, label
    return "gt100", ">100 pb"


def _replicas_word(replicates: int) -> str:
    return "réplica" if replicates == 1 else "réplicas"


def _alert_message(exceeding: int, replicates: int, has_original_hit: bool) -> str:
    if not has_original_hit:
        return "Sem alinhamento original que atenda ao critério de cobertura."
    return (
        f"Em {exceeding} de {replicates} {_replicas_word(replicates)}, "
        "o decoy igualou ou superou o escore original."
    )


def render_eulerian_report_md(report: dict) -> str:
    """Render standalone Markdown summary for the Eulerian decoy comparison."""
    prov = report["provenance"]
    summary = report["summary"]
    reps = int(prov["replicates"])
    rep_word = _replicas_word(reps)
    lines = [
        "# Controle analítico — Decoy euleriano",
        "",
        "> **Controle analítico paralelo:** esta comparação avalia quantos sinais persistem após "
        "embaralhar as referências preservando dinucleotídeos. **O veredito principal da amostra "
        "(`DETECTED` / `REVIEW` / `NO_SIGNAL`) permanece inalterado.**",
        "",
        "## Rastreabilidade",
        "",
        "| Campo | Valor |",
        "|---|---|",
        f"| Método | `{prov['method']}` |",
        f"| Semente base | `{prov['base_seed']}` |",
        f"| Réplicas | `{reps}` |",
        f"| SHA-256 da referência original | `{prov['input_reference_sha256']}` |",
        f"| SHA-256 das consultas | `{prov['input_queries_sha256']}` |",
        f"| Critério de cobertura | `qcov >= {prov['coverage_criterion']['minimum_qcov']:.2f}` |",
        "",
        "## Resumo comparativo",
        "",
        "| Métrica | Valor |",
        "|---|---|",
        f"| Consultas avaliadas | {summary['total_queries']} |",
        f"| Candidatos com hit original | {summary['original_hit_candidates']} |",
        f"| Candidatos com alerta no decoy | {summary['alert_candidates']} de {summary['original_hit_candidates']} |",
        f"| Cobertura da referência (original) | {summary['original_covered_ref_bp']} pb |",
        f"| Cobertura média da referência (decoy) | {summary['decoy_mean_covered_ref_bp']:.1f} pb |",
        f"| Maior cobertura observada no decoy | {summary['decoy_max_observed_covered_ref_bp']} pb |",
        "",
        "## Estratificação por faixa de comprimento",
        "",
        f"| Faixa | Candidatos com alerta / total (em {reps} {rep_word}) | Cobertura original (pb) | Maior cobertura observada no decoy (pb) |",
        "|---|---|---|---|",
    ]
    for item in report["by_length_bin"]:
        lines.append(
            f"| {item['label']} | {item['summary_text']} | "
            f"{item['original_covered_ref_bp']} | {item['decoy_max_observed_covered_ref_bp']} |"
        )
    lines.extend([
        "",
        "## Candidatos (original vs. maior escore observado no decoy)",
        "",
        "| Consulta | Comprimento (pb) | Melhor bitscore original | Maior escore observado no decoy | Alerta |",
        "|---|---|---|---|---|",
    ])
    for row in report["candidates"]:
        orig_score = "-" if row["original_best_bitscore"] is None else f"{row['original_best_bitscore']:.1f}"
        decoy_score = "-" if row["max_observed_decoy_bitscore"] is None else f"{row['max_observed_decoy_bitscore']:.1f}"
        lines.append(
            f"| `{row['qseqid']}` | {row['query_length']} | {orig_score} | {decoy_score} | {row['alert_message']} |"
        )
    lines.append("")
    return "\n".join(lines)


def evaluate_eulerian_decoy(
    queries_fasta: str | Path,
    reference_fasta: str | Path,
    out_dir: str | Path,
    *,
    replicates: int = DEFAULT_REPLICATES,
    base_seed: int = DEFAULT_SEED,
    threads: int = 2,
    minimum_qcov: float = 0.0,
    activation_policy: str | Path | None = None,
    experimental_activation_policy: str | Path | None = None,
    profiles_path: str | Path | None = None,
    recover_short_fragments: bool = True,
) -> dict:
    """Run paired BLAST comparisons against reference FASTA and Eulerian decoys."""
    if isinstance(replicates, bool) or not isinstance(replicates, int) or not 1 <= replicates <= MAX_REPLICATES:
        raise ValueError(f"replicates must be an integer between 1 and {MAX_REPLICATES}")
    if isinstance(base_seed, bool) or not isinstance(base_seed, int) or base_seed < 0:
        raise ValueError("base_seed must be a non-negative integer")
    if isinstance(minimum_qcov, bool) or not isinstance(minimum_qcov, (int, float)) or not 0.0 <= float(minimum_qcov) <= 1.0:
        raise ValueError("minimum_qcov must be between 0.0 and 1.0")
    if threads < 1:
        raise ValueError("threads must be positive")

    queries_path = Path(queries_fasta).resolve()
    reference_path = Path(reference_fasta).resolve()
    out_path = Path(out_dir).resolve()
    out_path.mkdir(parents=True, exist_ok=True)

    queries = read_fasta(queries_path)
    references = read_fasta(reference_path)
    if not queries:
        raise ValueError("queries FASTA contains no sequences")
    if not references:
        raise ValueError("reference FASTA contains no sequences")

    if experimental_activation_policy:
        policy = load_experimental_activation_policy(
            str(experimental_activation_policy),
            profiles_path=str(profiles_path) if profiles_path else None,
        )
    else:
        policy = load_public_activation_policy(
            str(activation_policy) if activation_policy else None,
            profiles_path=str(profiles_path) if profiles_path else None,
        )
    rep_seeds = replicate_seeds(base_seed, replicates)
    normalized_refs = {k: v.upper().replace("U", "T") for k, v in references.items()}
    min_qcov = float(minimum_qcov)

    decoy_hashes: list[dict[str, object]] = []
    replicate_hits: list[dict[str, list[dict]]] = []
    replicate_covered_bp: list[int] = []
    orig_routing: dict = {}

    with tempfile.TemporaryDirectory(prefix="genein-eulerian-") as tmp_name:
        tmp = Path(tmp_name)
        orig_fasta = tmp / "original_ref.fa"
        _write_fasta(orig_fasta, [(k, v) for k, v in normalized_refs.items()])
        orig_db = tmp / "orig_db" / "ref"
        _make_blast_db(orig_fasta, orig_db)
        orig_tsv = tmp / "orig_hits.tsv"
        orig_routing = run_router(
            str(queries_path),
            str(orig_db),
            policy["thresholds"],
            threads,
            None,
            None,
            orig_tsv,
            recover_short_fragments=recover_short_fragments,
        )
        orig_hits, _ = _parse_blast_hits(orig_tsv, min_qcov)

        for index, r_seed in enumerate(rep_seeds, 1):
            shuffled_records = shuffle_fasta_records(normalized_refs, r_seed)
            decoy_fasta = tmp / f"decoy_{index}.fa"
            _write_fasta(decoy_fasta, shuffled_records)
            decoy_hashes.append({
                "replicate": index,
                "seed": r_seed,
                "fasta_sha256": sha256_file(decoy_fasta),
            })
            decoy_db = tmp / f"decoy_db_{index}" / "ref"
            _make_blast_db(decoy_fasta, decoy_db)
            decoy_tsv = tmp / f"decoy_hits_{index}.tsv"
            run_router(
                str(queries_path),
                str(decoy_db),
                policy["thresholds"],
                threads,
                None,
                None,
                decoy_tsv,
                recover_short_fragments=recover_short_fragments,
            )
            r_hits, _ = _parse_blast_hits(decoy_tsv, min_qcov)
            replicate_hits.append(r_hits)
            replicate_covered_bp.append(_covered_bp_for_queries(r_hits))

    candidates: list[dict] = []
    for qseqid, seq in queries.items():
        qlen = len(seq)
        bin_id, bin_label = _length_bin_for(qlen)
        q_orig_hits = orig_hits.get(qseqid, [])
        orig_best = _best_hit(q_orig_hits)
        orig_score = round(orig_best["bitscore"], 4) if orig_best else None

        per_rep = []
        decoy_scores: list[float] = []
        exceeding = 0
        for index, r_hits in enumerate(replicate_hits, 1):
            rep_best = _best_hit(r_hits.get(qseqid, []))
            rep_score = round(rep_best["bitscore"], 4) if rep_best else None
            rep_qcov = round(rep_best["qcov"], 6) if rep_best else None
            per_rep.append({
                "replicate": index,
                "best_bitscore": rep_score,
                "best_qcov": rep_qcov,
            })
            if rep_score is not None:
                decoy_scores.append(rep_score)
                if orig_score is not None and rep_score >= orig_score:
                    exceeding += 1

        max_decoy = max(decoy_scores) if decoy_scores else None
        has_orig = orig_best is not None
        alert = bool(has_orig and exceeding > 0)
        msg = _alert_message(exceeding, replicates, has_orig)
        candidates.append({
            "qseqid": qseqid,
            "query_length": qlen,
            "length_bin": bin_id,
            "length_bin_label": bin_label,
            "original_best_bitscore": orig_score,
            "original_best_qcov": round(orig_best["qcov"], 6) if orig_best else None,
            "original_best_evalue": orig_best["evalue"] if orig_best else None,
            "original_best_sseqid": orig_best["sseqid"] if orig_best else None,
            "original_hit_count": len(q_orig_hits),
            "max_observed_decoy_bitscore": max_decoy,
            "replicates_meeting_or_exceeding_original": exceeding,
            "replicates": replicates,
            "alert": alert,
            "alert_message": msg,
            "replicate_scores": per_rep,
        })

    by_bin_queries: dict[str, list[dict]] = defaultdict(list)
    for row in candidates:
        by_bin_queries[row["length_bin"]].append(row)

    by_length_bin: list[dict] = []
    for bin_id, label, _, _ in LENGTH_BINS:
        rows_in_bin = by_bin_queries.get(bin_id, [])
        if bin_id == "lt20" and not rows_in_bin:
            continue
        qids_in_bin = {row["qseqid"] for row in rows_in_bin}
        orig_hit_count = sum(1 for row in rows_in_bin if row["original_best_bitscore"] is not None)
        alert_count = sum(1 for row in rows_in_bin if row["alert"])
        orig_cov = _covered_bp_for_queries(orig_hits, qids_in_bin)
        rep_covs = [_covered_bp_for_queries(r_hits, qids_in_bin) for r_hits in replicate_hits]
        mean_cov = round(sum(rep_covs) / len(rep_covs), 2) if rep_covs else 0.0
        max_cov = max(rep_covs, default=0)
        summary_text = f"{alert_count} de {orig_hit_count} candidatos de {label} (em {replicates} {_replicas_word(replicates)})"
        by_length_bin.append({
            "bin_id": bin_id,
            "label": label,
            "total_queries": len(rows_in_bin),
            "original_hit_candidates": orig_hit_count,
            "alert_candidates": alert_count,
            "replicates": replicates,
            "summary_text": summary_text,
            "original_covered_ref_bp": orig_cov,
            "decoy_mean_covered_ref_bp": mean_cov,
            "decoy_max_observed_covered_ref_bp": max_cov,
        })

    orig_total_cov = _covered_bp_for_queries(orig_hits)
    orig_hit_candidates = sum(1 for row in candidates if row["original_best_bitscore"] is not None)
    alert_candidates = sum(1 for row in candidates if row["alert"])

    report = {
        "schema": EULERIAN_SCHEMA,
        "verdict_modified": False,
        "terminology_note": (
            "Comparação contra o maior escore observado no decoy por consulta e por faixa; "
            "controle analítico paralelo que não altera o veredito principal."
        ),
        "provenance": {
            "method": EULERIAN_METHOD,
            "base_seed": base_seed,
            "replicates": replicates,
            "replicate_seeds": rep_seeds,
            "non_acgt_preserved": True,
            "recover_short_fragments": recover_short_fragments,
            "coverage_criterion": {"minimum_qcov": min_qcov},
            "input_queries_sha256": sha256_file(queries_path),
            "input_reference_sha256": sha256_file(reference_path),
            "reference_sequence_count": len(references),
            "reference_total_bp": sum(len(v) for v in references.values()),
            "decoy_fastas_sha256": decoy_hashes,
            "blastn_version": orig_routing.get("blastn_version", "UNKNOWN"),
            "blast_parameters": orig_routing.get("profiles", profile_parameters(policy["thresholds"])),
            "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        },
        "summary": {
            "total_queries": len(queries),
            "original_hit_candidates": orig_hit_candidates,
            "alert_candidates": alert_candidates,
            "replicates": replicates,
            "original_covered_ref_bp": orig_total_cov,
            "decoy_mean_covered_ref_bp": round(sum(replicate_covered_bp) / len(replicate_covered_bp), 2),
            "decoy_max_observed_covered_ref_bp": max(replicate_covered_bp, default=0),
        },
        "by_length_bin": by_length_bin,
        "candidates": candidates,
    }

    write_json_atomic(out_path / "eulerian_decoy_report.json", report)
    write_text_atomic(out_path / "eulerian_decoy_report.md", render_eulerian_report_md(report))
    tsv_rows = [{field: row[field] for field in TSV_FIELDS} for row in candidates]
    write_tsv_atomic(out_path / "eulerian_decoy_queries.tsv", tsv_rows, TSV_FIELDS)
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate queries against an Eulerian dinucleotide decoy reference")
    parser.add_argument("--queries", required=True, help="Query FASTA (contigs/candidate fragments)")
    parser.add_argument("--reference", required=True, help="Reference FASTA to shuffle preserving dinucleotides")
    parser.add_argument("--out-dir", required=True, help="Output directory for JSON/MD/TSV decoy reports")
    parser.add_argument("--replicates", type=int, default=DEFAULT_REPLICATES)
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED)
    parser.add_argument("--threads", type=int, default=2)
    parser.add_argument("--minimum-qcov", type=float, default=0.0)
    parser.add_argument("--profiles")
    policy_group = parser.add_mutually_exclusive_group()
    policy_group.add_argument("--activation-policy")
    policy_group.add_argument("--experimental-activation-policy")
    parser.add_argument("--no-recover-short-fragments", action="store_true")
    args = parser.parse_args()
    evaluate_eulerian_decoy(
        args.queries,
        args.reference,
        args.out_dir,
        replicates=args.replicates,
        base_seed=args.seed,
        threads=args.threads,
        minimum_qcov=args.minimum_qcov,
        activation_policy=args.activation_policy,
        experimental_activation_policy=args.experimental_activation_policy,
        profiles_path=args.profiles,
        recover_short_fragments=not args.no_recover_short_fragments,
    )


if __name__ == "__main__":
    main()
