#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Dirty positive and negative samples through the real Evidence route (2.1.0).

Reproduces, small and deterministic, the pre-release review of 02/12/2026: a
competitive database with a target virus, a host and a contaminant, and
contigs from all three. Random host and contaminant contigs make short
accidental hits on the virus, as in a real run with evalue 1000.

Criteria, fixed before running:
- positive (viral contig 5% divergent + host + contaminant), no batch control:
  REVIEW / CANDIDATES_FOR_REVIEW, at least one TARGET_SPECIFIC candidate,
  sample QUALIFIED and main reference coverage above zero;
- negative (host + contaminant only): NO_SIGNAL, no candidates and zero bases
  of main reference coverage; every hit on the virus is exploratory.

This is a software regression with synthetic strings, not a measure of
sensitivity or specificity. Exit 77 means SKIPPED (tools missing).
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
SEED = 20261202


def mutate(sequence: str, rate: float, rng: random.Random) -> str:
    out = []
    for base in sequence:
        out.append(rng.choice([b for b in "ACGT" if b != base]) if rng.random() < rate else base)
    return "".join(out)


def fixtures(work: Path) -> dict:
    rng = random.Random(SEED)
    virus = "".join(rng.choices("ACGT", k=3000))
    host = "".join(rng.choices("ACGT", k=20000))
    contaminant = "".join(rng.choices("ACGT", k=20000))
    panel = work / "panel.fa"
    panel.write_text(f">viral_ref\n{virus}\n>host_ref\n{host}\n>contaminant_ref\n{contaminant}\n", encoding="ascii")
    labels = work / "labels.tsv"
    labels.write_text("sseqid\tcategory\ttaxon\tsegment\n"
                      "viral_ref\tTARGET_VIRUS\tsynthetic virus\tunsegmented\n"
                      "host_ref\tHOST\tsynthetic host\tunsegmented\n"
                      "contaminant_ref\tKNOWN_CONTAMINANT\tsynthetic contaminant\tunsegmented\n", encoding="ascii")
    background = []
    for index in range(20):
        source = host if index % 2 else contaminant
        start = rng.randrange(0, len(source) - 600)
        background.append((f"background_{index}", source[start:start + rng.randrange(300, 600)]))
    positive = work / "positive.fa"
    viral_contig = mutate(virus[1200:1800], 0.05, rng)
    positive.write_text("".join(f">{name}\n{seq}\n" for name, seq in [("viral_contig", viral_contig), *background]),
                        encoding="ascii")
    negative = work / "negative.fa"
    negative.write_text("".join(f">{name}\n{seq}\n" for name, seq in background), encoding="ascii")
    return {"panel": panel, "labels": labels, "positive": positive, "negative": negative}


def require(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def main() -> int:
    missing = [tool for tool in TOOLS if not shutil.which(tool)]
    if missing:
        print(f"[SKIP] ferramentas ausentes: {', '.join(missing)}. Exit 77.", flush=True)
        return 77
    sys.path.insert(0, str(ROOT / "scripts/evidence"))
    from promote_blast_database import promote
    work = Path(tempfile.mkdtemp(prefix="genein-dirty-", dir=os.environ.get("GENEIN_TEST_ARTIFACT_ROOT")))
    print(f"[ARTIFACTS] {work}", flush=True)
    data = fixtures(work)
    bank = work / "bank" / "competition"
    bank.parent.mkdir()
    with tempfile.TemporaryDirectory(prefix="build-", dir=work) as temporary:
        subprocess.run(["makeblastdb", "-in", str(data["panel"]), "-dbtype", "nucl", "-parse_seqids",
                        "-title", "dirty fixture", "-out", str(Path(temporary) / "database")],
                       check=True, stdout=subprocess.DEVNULL)
        staging = Path(tempfile.mkdtemp(prefix=".staging-", dir=bank.parent))
        for path in Path(temporary).iterdir():
            shutil.copy2(path, staging / path.name)
    promote(staging, bank, data["panel"], "blastdbcmd", "blastdb_aliastool",
            Path(str(bank) + ".db-manifest.json"), build_name="database")
    empty_config = work / "empty.env"
    empty_config.touch()
    results = {}
    for case in ("positive", "negative"):
        case_root = work / case
        case_root.mkdir()
        env = {**os.environ, "GENEIN_WORK_ROOT": str(case_root), "GENEIN_CONFIG_FILE": str(empty_config),
               "BLAST_DB": str(bank), "HOST_FILTER_ENABLED": "false", "EVIDENCE_V2": "true",
               "EVIDENCE_ROOT": str(case_root / "evidence"), "EVIDENCE_RUN_ID": f"dirty-{case}",
               "EVIDENCE_COMPETITION_ENABLED": "true", "EVIDENCE_COMPOSITE_DB": str(bank),
               "EVIDENCE_SUBJECT_LABELS": str(data["labels"]), "SEARCH_PROFILES": "A,B",
               "PYTHONDONTWRITEBYTECODE": "1"}
        log = work / f"{case}.log"
        with log.open("w") as stream:
            code = subprocess.run(["bash", str(ROOT / "scripts/pipeline/run.sh"), "--sample", f"dirty-{case}",
                                   "--contigs", str(data[case]), "--threads", "1", "--evidence-v2"],
                                  cwd=ROOT, env=env, stdout=stream, stderr=subprocess.STDOUT, timeout=900).returncode
        if code:
            print(log.read_text(errors="replace")[-3000:], file=sys.stderr)
        require(code == 0, f"{case}: exit {code}; see {log}")
        evidence = json.loads((case_root / "evidence/runs" / f"dirty-{case}" / "sample_evidence.json").read_text())
        results[case] = evidence
        print(f"[INFO] {case}: {evidence['analysis_outcome']}/{evidence['evidence_level']}, "
              f"{len(evidence['candidates'])} candidato(s), {len(evidence['exploratory_candidates'])} exploratório(s), "
              f"{evidence['metrics']['total_nonredundant_reference_bp']} pb de cobertura principal", flush=True)

    positive, negative = results["positive"], results["negative"]
    require(positive["evidence_level"] == "REVIEW", "positive without control must be REVIEW")
    require(positive["analysis_outcome"] == "CANDIDATES_FOR_REVIEW", "positive outcome must be CANDIDATES_FOR_REVIEW")
    require(any(c["specificity_status"] == "TARGET_SPECIFIC" for c in positive["candidates"]),
            "the divergent viral contig must be TARGET_SPECIFIC")
    require(positive["metrics"]["qualification_status"] == "QUALIFIED", "positive sample must qualify")
    require(positive["metrics"]["total_nonredundant_reference_bp"] > 0, "positive main coverage must be above zero")
    require(negative["evidence_level"] == "NO_SIGNAL", "negative must be NO_SIGNAL")
    require(negative["candidates"] == [], "negative must have no candidates")
    require(negative["metrics"]["total_nonredundant_reference_bp"] == 0, "negative main coverage must be zero")
    print("[PASS] Amostra suja: positiva REVIEW com locus TARGET_SPECIFIC; negativa NO_SIGNAL com 0 pb.", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
