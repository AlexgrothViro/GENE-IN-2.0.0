# SPDX-License-Identifier: GPL-3.0-or-later
"""Unit and real-BLAST tests for the Eulerian dinucleotide decoy control (2.2.0)."""
from collections import Counter
import hashlib
import json
from pathlib import Path
import random
import shutil
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "scripts/evidence"))

from common import write_json_atomic  # noqa: E402
from eulerian_decoy import (  # noqa: E402
    EULERIAN_METHOD,
    EULERIAN_SCHEMA,
    dinucleotide_shuffle,
    evaluate_eulerian_decoy,
    replicate_seeds,
    shuffle_fasta_records,
)
from export_evidence import render  # noqa: E402


def _dinucs(seq: str) -> Counter[str]:
    return Counter(seq[i : i + 2] for i in range(len(seq) - 1))


class EulerianShuffleTests(unittest.TestCase):
    def test_preserves_dinucleotides_endpoints_and_non_acgt_positions(self):
        rng = random.Random(20261202)
        left = "".join(rng.choice("ACGT") for _ in range(180))
        right = "".join(rng.choice("ACGT") for _ in range(140))
        seq = f"{left}NNNNNNNNNNRYSW{right}".lower()

        shuffled = dinucleotide_shuffle(seq, random.Random(99))
        self.assertEqual(len(shuffled), len(seq))
        self.assertEqual(shuffled[180:194], "NNNNNNNNNNRYSW")
        self.assertEqual(shuffled[0], left[0])
        self.assertEqual(shuffled[179], left[-1])
        self.assertEqual(shuffled[194], right[0])
        self.assertEqual(shuffled[-1], right[-1])
        self.assertEqual(_dinucs(shuffled[:180]), _dinucs(left))
        self.assertEqual(_dinucs(shuffled[194:]), _dinucs(right))
        self.assertNotEqual(shuffled, seq.upper())

    def test_deterministic_by_seed_and_distinct_across_replicates(self):
        rng = random.Random(11)
        records = {"seg1": "".join(rng.choice("ACGT") for _ in range(250))}
        a = shuffle_fasta_records(records, 1001)
        b = shuffle_fasta_records(records, 1001)
        c = shuffle_fasta_records(records, 1002)
        self.assertEqual(a, b)
        self.assertNotEqual(a, c)


@unittest.skipUnless(shutil.which("blastn") and shutil.which("makeblastdb"), "BLAST+ tools required")
class EulerianBlastComparisonTests(unittest.TestCase):
    def test_real_blast_paired_comparison_and_export_integration(self):
        rng = random.Random(77)
        ref_seq = "".join(rng.choice("ACGT") for _ in range(2500))
        base_seed = 20261202
        rep1_seed = replicate_seeds(base_seed, 3)[0]
        decoy1_seq = shuffle_fasta_records({"viral_ref": ref_seq}, rep1_seed)[0][1]

        # Construct a 25 bp query whose last 16 bp match the original ref (modest hit)
        # while all 25 bp match decoy replicate 1 (higher decoy score -> alert=True).
        #Wait: ensure the first 9 bases differ from ref around pos 200 if needed; taking decoy1_seq[500:525]
        # and grafting its 17 bp prefix at the end isn't guaranteed in orig; instead pick decoy slice and
        # splice a 16-bp exact slice of orig at pos 200 so orig has 16/16 and decoy1 has 25/25 if we put 25bp in decoy!
        # Since decoy1 is fixed for ref_seq, pick decoy_25 = decoy1_seq[400:425], and embed decoy_25[:17] in ref_seq at 100..117?
        # Changing ref_seq changes decoy1! Instead, simply set ref_seq first and pick a query q_noisy with 17 bp from ref + rest random,
        # OR notice: find a 22-mer in decoy1_seq whose 15-bp prefix also occurs in ref_seq (or accept 17-mer already in ref_seq):
        # Here we construct ref_seq randomly; check if decoy_1 gives a higher/equal bitscore for a 22 bp query
        # built as: 15 bp exact from decoy1_seq[300:315] joined to 10 bp from ref_seq[100:110]? Even better:
        # Take ref_seq[300:316] (16 bp in orig -> bitscore ~32) + ref_seq[316:325] shuffled? No, we know both ref_seq and decoy1_seq!
        # Put an exact 16-bp k-mer that appears in BOTH ref_seq (only 16 bp) and extend 9 bp matching decoy1_seq:
        # wait - find any 12-mer occurring in both ref_seq and decoy1_seq (always many in 2500 bp)!
        anchor = None
        for klen in (12, 10, 8):
            for i in range(0, len(decoy1_seq) - 25):
                kmer = decoy1_seq[i : i + klen]
                pos = ref_seq.find(kmer)
                if pos != -1 and decoy1_seq[i + klen : i + 25] != ref_seq[pos + klen : pos + 25]:
                    anchor = decoy1_seq[i : i + 25]
                    break
            if anchor is not None:
                break
        self.assertIsNotNone(anchor)

        with tempfile.TemporaryDirectory() as tmp_dir:
            root = Path(tmp_dir)
            ref_fa = root / "ref.fa"
            qry_fa = root / "queries.fa"
            ref_fa.write_text(f">viral_ref\n{ref_seq}\n", encoding="utf-8")
            qry_fa.write_text(
                f">contig_strong_300\n{ref_seq[100:400]}\n"
                f">frag_short_25\n{anchor}\n",
                encoding="utf-8",
            )

            out1 = root / "out_1rep"
            rep1 = evaluate_eulerian_decoy(qry_fa, ref_fa, out1, replicates=1, base_seed=base_seed, threads=1)
            self.assertEqual(rep1["schema"], EULERIAN_SCHEMA)
            self.assertIs(rep1["verdict_modified"], False)
            self.assertEqual(rep1["provenance"]["method"], EULERIAN_METHOD)
            self.assertEqual(rep1["provenance"]["input_reference_sha256"], hashlib.sha256(ref_fa.read_bytes()).hexdigest())

            out3 = root / "out_3rep"
            rep3 = evaluate_eulerian_decoy(qry_fa, ref_fa, out3, replicates=3, base_seed=base_seed, threads=1)
            by_id = {row["qseqid"]: row for row in rep3["candidates"]}

            strong = by_id["contig_strong_300"]
            self.assertFalse(strong["alert"])
            self.assertEqual(strong["replicates_meeting_or_exceeding_original"], 0)
            self.assertIn("0 de 3 réplicas", strong["alert_message"])

            noisy = by_id["frag_short_25"]
            self.assertTrue(noisy["alert"])
            self.assertGreaterEqual(noisy["replicates_meeting_or_exceeding_original"], 1)
            self.assertIn("de 3 réplicas, o decoy igualou ou superou o escore original", noisy["alert_message"])

            bin_20_39 = next(b for b in rep3["by_length_bin"] if b["bin_id"] == "20_39")
            self.assertEqual(bin_20_39["original_hit_candidates"], 1)
            self.assertEqual(bin_20_39["alert_candidates"], 1)
            self.assertIn("1 de 1 candidatos de 20–39 pb (em 3 réplicas)", bin_20_39["summary_text"])

            for filename in ("eulerian_decoy_report.json", "eulerian_decoy_report.md", "eulerian_decoy_queries.tsv"):
                text = (out3 / filename).read_text(encoding="utf-8")
                self.assertNotIn("teto do embaralhamento", text.lower())
            self.assertIn("Maior escore observado no decoy", (out3 / "eulerian_decoy_report.md").read_text(encoding="utf-8"))

            # export_evidence.py remains byte-identical without eulerian_decoy_report.json
            # and includes the parallel section when present.
            doc = {
                "run_id": "run-eulerian-test",
                "sample_id": "amostra_teste",
                "execution_status": "done",
                "analysis_outcome": "NO_EVIDENCE_RECOVERED",
                "evidence_level": "NO_SIGNAL",
                "reported_conclusion": "SEM_CANDIDATOS_PARA_REVISAO",
                "specificity": {"status": "NOT_EVALUATED"},
                "coverage": {"status": "COVERAGE_UNAVAILABLE"},
                "controls": {"status": "UNCONTROLLED"},
                "candidates": [],
                "caveats": ["Sem candidatos."],
                "metrics": {},
            }
            dir_without = root / "no_eulerian"
            dir_without.mkdir()
            rendered_without = render(doc, validated=True, run_dir=dir_without)
            self.assertNotIn("Decoy euleriano", rendered_without)

            dir_with = root / "with_eulerian"
            dir_with.mkdir()
            write_json_atomic(dir_with / "eulerian_decoy_report.json", rep3)
            rendered_with = render(doc, validated=True, run_dir=dir_with)
            self.assertIn("## Controle analítico — Decoy euleriano", rendered_with)
            self.assertIn("1 de 1 candidatos de 20–39 pb (em 3 réplicas)", rendered_with)


if __name__ == "__main__":
    unittest.main()
