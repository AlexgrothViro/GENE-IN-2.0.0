#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""After an assembler fallback, files and messages name the assembler that ran (2.1.0).

SPAdes and metaSPAdes are replaced by executables that fail with exit 21; the
router falls back to the real Velvet. Criteria, fixed before running: the
BLAST table is named after Velvet (``<sample>_k<k>_vs_db.tsv``, no
``_spades_vs_db.tsv``), the final summary says ``Montador: velvet (fallback de
spades)`` and the assembly metadata records ``ASSEMBLER_USED="velvet"``.

Software regression with synthetic strings. Exit 77 means SKIPPED.
"""
from __future__ import annotations

import os
from pathlib import Path
import random
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
TOOLS = ("bash", "flock", "fastp", "velveth", "velvetg", "blastn", "makeblastdb", "blastdbcmd", "blastdb_aliastool")
SEED = 20261203
FAKE = """#!/usr/bin/env bash
if [[ "$*" == *--version* ]]; then echo "SPAdes genome assembler v4.0.0"; exit 0; fi
echo "simulated assembler failure" >&2
exit 21
"""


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
    work = Path(tempfile.mkdtemp(prefix="genein-fallback-", dir=os.environ.get("GENEIN_TEST_ARTIFACT_ROOT")))
    print(f"[ARTIFACTS] {work}", flush=True)
    rng = random.Random(SEED)
    reference = "".join(rng.choices("ACGT", k=2000))
    fasta = work / "reference.fa"
    fasta.write_text(f">fixture_ref\n{reference}\n", encoding="ascii")
    complement = str.maketrans("ACGT", "TGCA")
    r1, r2 = work / "R1.fastq", work / "R2.fastq"
    with r1.open("w") as left, r2.open("w") as right:
        for index, start in enumerate(range(0, 1650, 10)):
            first = reference[start:start + 150]
            second = reference[start + 150:start + 300].translate(complement)[::-1]
            left.write(f"@pair{index}/1\n{first}\n+\n{'I' * len(first)}\n")
            right.write(f"@pair{index}/2\n{second}\n+\n{'I' * len(second)}\n")
    fake = work / "fake bin"
    fake.mkdir()
    for name in ("spades.py", "metaspades.py"):
        (fake / name).write_text(FAKE, encoding="ascii")
        (fake / name).chmod(0o755)
    bank = work / "bank" / "reference"
    bank.parent.mkdir()
    with tempfile.TemporaryDirectory(prefix="build-", dir=work) as temporary:
        subprocess.run(["makeblastdb", "-in", str(fasta), "-dbtype", "nucl", "-parse_seqids", "-title", "fallback",
                        "-out", str(Path(temporary) / "database")], check=True, stdout=subprocess.DEVNULL)
        staging = Path(tempfile.mkdtemp(prefix=".staging-", dir=bank.parent))
        for path in Path(temporary).iterdir():
            shutil.copy2(path, staging / path.name)
    promote(staging, bank, fasta, "blastdbcmd", "blastdb_aliastool",
            Path(str(bank) + ".db-manifest.json"), build_name="database")
    empty = work / "empty.env"
    empty.touch()
    sample = "fallback"
    env = {**os.environ, "PATH": f"{fake}{os.pathsep}{os.environ['PATH']}", "GENEIN_WORK_ROOT": str(work / "run"),
           "GENEIN_CONFIG_FILE": str(empty), "BLAST_DB": str(bank), "HOST_FILTER_ENABLED": "false",
           "SAMPLE_R1": str(r1), "SAMPLE_R2": str(r2), "PYTHONDONTWRITEBYTECODE": "1"}
    (work / "run").mkdir()
    log = work / "pipeline.log"
    with log.open("w") as stream:
        code = subprocess.run(["bash", str(ROOT / "scripts/pipeline/run.sh"), "--sample", sample,
                               "--analysis-profile", "default", "--assembler", "spades", "--threads", "1"],
                              cwd=ROOT, env=env, stdout=stream, stderr=subprocess.STDOUT, timeout=900).returncode
    text = log.read_text(errors="replace")
    if code:
        print(text[-3000:], file=sys.stderr)
    require(code == 0, f"pipeline exit {code}; see {log}")
    blast = work / "run/results/blast"
    names = sorted(path.name for path in blast.glob(f"{sample}_*vs_db.tsv"))
    require(any(name.startswith(f"{sample}_k") for name in names), f"BLAST table not named after Velvet: {names}")
    require(f"{sample}_spades_vs_db.tsv" not in names, "BLAST table still named after SPAdes")
    require("Montador: velvet (fallback de spades)" in text, "final summary does not name the effective assembler")
    metadata = (work / "run/data/assemblies" / f"{sample}_assembly/assembly_metadata.env").read_text()
    require('ASSEMBLER_USED="velvet"' in metadata and "ASSEMBLY_FALLBACK=1" in metadata, "metadata lost the fallback")
    print("[PASS] Fallback: arquivo BLAST e resumo nomeiam o Velvet que montou; SPAdes falso falhou com 21.", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
