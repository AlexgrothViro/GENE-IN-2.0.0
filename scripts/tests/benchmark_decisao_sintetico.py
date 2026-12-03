#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""T1 do protocolo de validação 2026-12: benchmark in silico da lógica de decisão.

Verdade conhecida, porém SINTÉTICA. Mede se o veredito do motor 2.1.0 sinaliza o
alvo presente e rejeita o alvo ausente, variando divergência e comprimento do
fragmento. NÃO mede sensibilidade/especificidade biológica nem recuperação pelo
montador a partir de reads reais (ver T2/T3 do protocolo).

Amostras avulsas (sem controle de lote): o nível máximo possível é REVIEW.
  sinalizado     = analysis_outcome CANDIDATES_FOR_REVIEW
  não sinalizado = NO_SIGNAL

Critérios fixados antes de rodar (03/12/2026):
  C1 especificidade 100% nas negativas difíceis (0 falso candidato, 0 pb);
  C2 vírus próximo não-alvo nunca TARGET_SPECIFIC;
  C3 sensibilidade 100% no regime favorável (L>=300 pb e d<=8%);
  C4 regime difícil (L=120 pb ou d=15%) é medido e reportado, não reprovado.
Violar C1, C2 ou C3 reprova (saída !=0). Exit 77 = ferramentas ausentes.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import random
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
TOOLS = ("bash", "flock", "blastn", "makeblastdb", "blastdbcmd", "blastdb_aliastool", "samtools")
SEED = 20261203
DIVERGENCES = (0.0, 0.03, 0.08, 0.15)
LENGTHS = (120, 300, 800)
NEGATIVES = 4
FAVORABLE = lambda d, length: length >= 300 and d <= 0.08


def mutate(sequence: str, rate: float, rng: random.Random) -> str:
    return "".join(rng.choice([b for b in "ACGT" if b != base]) if rng.random() < rate else base
                   for base in sequence)


def background(rng: random.Random, host: str, contaminant: str, neighbour: str | None) -> list[tuple[str, str]]:
    sources = [host, contaminant] + ([neighbour] if neighbour else [])
    out = []
    for index in range(20):
        source = sources[index % len(sources)]
        start = rng.randrange(0, len(source) - 600)
        out.append((f"background_{index}", source[start:start + rng.randrange(300, 600)]))
    return out


def write_fasta(path: Path, records: list[tuple[str, str]]) -> None:
    path.write_text("".join(f">{name}\n{seq}\n" for name, seq in records), encoding="ascii")


def build_panel(work: Path, rng: random.Random) -> dict:
    target = "".join(rng.choices("ACGT", k=3000))
    host = "".join(rng.choices("ACGT", k=20000))
    contaminant = "".join(rng.choices("ACGT", k=20000))
    neighbour = mutate(target, 0.20, rng)  # vírus próximo não-alvo (~20% divergente)
    panel = work / "panel.fa"
    write_fasta(panel, [("viral_ref", target), ("host_ref", host),
                        ("contaminant_ref", contaminant), ("neighbour_ref", neighbour)])
    labels = work / "labels.tsv"
    labels.write_text(
        "sseqid\tcategory\ttaxon\tsegment\n"
        "viral_ref\tTARGET_VIRUS\tsynthetic target\tunsegmented\n"
        "host_ref\tHOST\tsynthetic host\tunsegmented\n"
        "contaminant_ref\tKNOWN_CONTAMINANT\tsynthetic contaminant\tunsegmented\n"
        "neighbour_ref\tNEAR_NON_TARGET_VIRUS\tsynthetic neighbour\tunsegmented\n", encoding="ascii")
    return {"panel": panel, "labels": labels, "target": target,
            "host": host, "contaminant": contaminant, "neighbour": neighbour}


def promote_bank(work: Path, panel: Path) -> Path:
    sys.path.insert(0, str(ROOT / "scripts/evidence"))
    from promote_blast_database import promote
    bank = work / "bank" / "competition"
    bank.parent.mkdir(parents=True)
    with tempfile.TemporaryDirectory(prefix="build-", dir=work) as temporary:
        subprocess.run(["makeblastdb", "-in", str(panel), "-dbtype", "nucl", "-parse_seqids",
                        "-title", "t1 panel", "-out", str(Path(temporary) / "database")],
                       check=True, stdout=subprocess.DEVNULL)
        staging = Path(tempfile.mkdtemp(prefix=".staging-", dir=bank.parent))
        for path in Path(temporary).iterdir():
            shutil.copy2(path, staging / path.name)
    promote(staging, bank, panel, "blastdbcmd", "blastdb_aliastool",
            Path(str(bank) + ".db-manifest.json"), build_name="database")
    return bank


def run_case(work: Path, bank: Path, labels: Path, config: Path, name: str, contigs: Path) -> dict:
    case_root = work / name
    case_root.mkdir()
    env = {**os.environ, "GENEIN_WORK_ROOT": str(case_root), "GENEIN_CONFIG_FILE": str(config),
           "BLAST_DB": str(bank), "HOST_FILTER_ENABLED": "false", "EVIDENCE_V2": "true",
           "EVIDENCE_ROOT": str(case_root / "evidence"), "EVIDENCE_RUN_ID": name,
           "EVIDENCE_COMPETITION_ENABLED": "true", "EVIDENCE_COMPOSITE_DB": str(bank),
           "EVIDENCE_SUBJECT_LABELS": str(labels), "SEARCH_PROFILES": "A,B",
           "PYTHONDONTWRITEBYTECODE": "1"}
    log = work / f"{name}.log"
    with log.open("w") as stream:
        code = subprocess.run(["bash", str(ROOT / "scripts/pipeline/run.sh"), "--sample", name,
                               "--contigs", str(contigs), "--threads", "1", "--evidence-v2"],
                              cwd=ROOT, env=env, stdout=stream, stderr=subprocess.STDOUT, timeout=900).returncode
    if code:
        print(log.read_text(errors="replace")[-2000:], file=sys.stderr)
        raise AssertionError(f"{name}: run.sh saiu {code}; ver {log}")
    return json.loads((case_root / "evidence/runs" / name / "sample_evidence.json").read_text())


def main() -> int:
    missing = [tool for tool in TOOLS if not shutil.which(tool)]
    if missing:
        print(f"[SKIP] ferramentas ausentes: {', '.join(missing)}. Exit 77.", flush=True)
        return 77
    rng = random.Random(SEED)
    work = Path(tempfile.mkdtemp(prefix="genein-t1-", dir=os.environ.get("GENEIN_TEST_ARTIFACT_ROOT")))
    print(f"[ARTIFACTS] {work}", flush=True)
    data = build_panel(work, rng)
    bank = promote_bank(work, data["panel"])
    config = work / "empty.env"
    config.touch()

    rows, failures = [], []
    flagged = lambda ev: ev["analysis_outcome"] == "CANDIDATES_FOR_REVIEW"
    specific = lambda ev: any(c.get("specificity_status") == "TARGET_SPECIFIC"
                              for c in ev.get("candidates", []))
    neighbour_specific = lambda ev: any(
        c.get("specificity_status") == "TARGET_SPECIFIC" and "neighbour" in (c.get("reference_id") or "")
        for c in (ev.get("candidates", []) + ev.get("exploratory_candidates", [])))

    # Positivas: alvo presente.
    for d in DIVERGENCES:
        for length in LENGTHS:
            start = rng.randrange(0, len(data["target"]) - length)
            contig = mutate(data["target"][start:start + length], d, rng)
            name = f"pos_d{int(d*100):02d}_L{length}"
            contigs = work / f"{name}.fa"
            write_fasta(contigs, [("viral_contig", contig), *background(rng, data["host"], data["contaminant"], None)])
            ev = run_case(work, bank, data["labels"], config, name, contigs)
            row = {"case": name, "truth": "present", "divergence": d, "length": length,
                   "outcome": ev["analysis_outcome"], "level": ev["evidence_level"],
                   "flagged": flagged(ev), "target_specific": specific(ev),
                   "main_coverage_bp": ev["metrics"]["total_nonredundant_reference_bp"],
                   "favorable": FAVORABLE(d, length)}
            rows.append(row)
            print(f"[POS d={d:.0%} L={length}] {row['outcome']}/{row['level']} "
                  f"specific={row['target_specific']} cov={row['main_coverage_bp']}", flush=True)
            if row["favorable"] and not (row["flagged"] and row["target_specific"]
                                         and (row["main_coverage_bp"] or 0) > 0):
                failures.append(f"C3: {name} favorável não sinalizou com locus específico")

    # Negativas difíceis: alvo ausente, fundo + vírus próximo.
    for index in range(NEGATIVES):
        name = f"neg_hard_{index}"
        contigs = work / f"{name}.fa"
        write_fasta(contigs, background(rng, data["host"], data["contaminant"], data["neighbour"]))
        ev = run_case(work, bank, data["labels"], config, name, contigs)
        row = {"case": name, "truth": "absent", "outcome": ev["analysis_outcome"],
               "level": ev["evidence_level"], "flagged": flagged(ev),
               "neighbour_specific": neighbour_specific(ev),
               "main_coverage_bp": ev["metrics"]["total_nonredundant_reference_bp"]}
        rows.append(row)
        print(f"[NEG {index}] {row['outcome']}/{row['level']} "
              f"neighbour_specific={row['neighbour_specific']} cov={row['main_coverage_bp']}", flush=True)
        if row["flagged"]:
            failures.append(f"C1: {name} sem alvo saiu sinalizado")
        if (row["main_coverage_bp"] or 0) != 0:
            failures.append(f"C1: {name} sem alvo tem cobertura principal {row['main_coverage_bp']}")
        if row["neighbour_specific"]:
            failures.append(f"C2: {name} classificou o vírus próximo como TARGET_SPECIFIC")

    positives = [r for r in rows if r["truth"] == "present"]
    negatives = [r for r in rows if r["truth"] == "absent"]
    tp = sum(1 for r in positives if r["flagged"])
    fn = len(positives) - tp
    tn = sum(1 for r in negatives if not r["flagged"])
    fp = len(negatives) - tn
    fav = [r for r in positives if r["favorable"]]
    fav_sens = sum(1 for r in fav if r["flagged"]) / len(fav) if fav else None
    summary = {
        "protocol": "protocolo-validacao-2026-12 / T1",
        "scope": "in silico decision layer; NOT biological validation",
        "seed": SEED, "grid": {"divergences": list(DIVERGENCES), "lengths": list(LENGTHS),
                               "negatives": NEGATIVES},
        "confusion_sample_level": {"TP": tp, "FN": fn, "TN": tn, "FP": fp},
        "sensitivity_all_positives": round(tp / len(positives), 3) if positives else None,
        "sensitivity_favorable_regime": round(fav_sens, 3) if fav_sens is not None else None,
        "specificity_hard_negatives": round(tn / len(negatives), 3) if negatives else None,
        "criteria_violations": failures, "rows": rows}
    out_dir = ROOT / "docs/desenvolvimento/historico/validacao-2026-12"
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "t1-decisao.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    print(f"\n[MATRIZ] TP={tp} FN={fn} TN={tn} FP={fp}", flush=True)
    print(f"[SENS favorável L>=300,d<=8%] {summary['sensitivity_favorable_regime']}", flush=True)
    print(f"[ESPEC negativas difíceis] {summary['specificity_hard_negatives']}", flush=True)
    print(f"[SENS todas as positivas] {summary['sensitivity_all_positives']} "
          "(inclui regime difícil, que é medido, não reprovado — C4)", flush=True)
    if failures:
        print("\n[REPROVADO] " + "; ".join(failures), file=sys.stderr, flush=True)
        return 1
    print("\n[APROVADO T1] C1, C2 e C3 satisfeitos. Resultado in silico, não validação biológica.", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
