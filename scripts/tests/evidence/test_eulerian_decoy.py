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
from unittest.mock import patch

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

    def test_rna_uracil_normalized_and_shuffled(self):
        rng = random.Random(33)
        seq = "AUGCUAGCUAGCUAGCUGAUCGAUCGAUCGAUGCAUGC"
        shuffled = dinucleotide_shuffle(seq, rng)
        self.assertNotIn("U", shuffled)
        self.assertEqual(len(shuffled), len(seq))
        self.assertEqual(_dinucs(shuffled), _dinucs(seq.replace("U", "T")))
        self.assertNotEqual(shuffled, seq.replace("U", "T"))


class EulerianReportingTests(unittest.TestCase):
    def test_coverage_uses_original_hit_cohort_and_excludes_tied_loci(self):
        def row(query, start, score):
            return "\t".join(map(str, (query, "ref", 100, 25, 0, 0, 1, 25, start, start + 24,
                                       0.1, score, 25, 100, "A" * 25, "A" * 25)))

        original = [row("q1", 1, 40), row("q1", 51, 40), row("q2", 1, 40)]
        decoy = [row("q1", 1, 50), row("only_decoy", 51, 50)]

        def router(_query, database, _config, _threads, short, _conventional, _combined, **_kwargs):
            rows = original if Path(database).parent.name == "orig_db" else decoy
            short.write_text("\n".join(rows) + "\n", encoding="utf-8")
            return {}

        with tempfile.TemporaryDirectory() as temp, patch("eulerian_decoy._make_blast_db"), patch("eulerian_decoy.run_router", side_effect=router):
            root = Path(temp)
            queries = root / "queries.fa"
            ref = root / "ref.fa"
            queries.write_text("".join(f">{name}\n{'A' * 25}\n" for name in ("q1", "q2", "only_decoy")), encoding="utf-8")
            ref.write_text(f">ref\n{'A' * 100}\n", encoding="utf-8")
            first = evaluate_eulerian_decoy(queries, ref, root / "first")
            original.reverse()
            second = evaluate_eulerian_decoy(queries, ref, root / "second")

        self.assertEqual(first["summary"], second["summary"])
        self.assertEqual(first["candidates"], second["candidates"])
        self.assertEqual(first["summary"]["original_covered_ref_bp"], 25)
        self.assertEqual(first["summary"]["decoy_max_observed_covered_ref_bp"], 25)
        self.assertEqual(first["summary"]["original_hit_candidates"], 2)
        self.assertEqual(first["summary"]["alert_candidates"], 1)

    def test_replay_uses_preserved_inputs_parameters_and_hashes(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            ref = root / "ref.fa"
            queries = root / "queries.fa"
            ref.write_text(">s\nACGTACGT\n", encoding="utf-8")
            queries.touch()
            out = root / "original"
            original = evaluate_eulerian_decoy(queries, ref, out, base_seed=73, allow_empty_queries=True, snapshot_inputs=True,
                                                recover_short_fragments=False, minimum_aligned_bp=24, minimum_qcov=0.6)
            provenance = original["provenance"]
            snapshots = provenance["input_snapshots"]
            snapshot_queries, snapshot_ref = out / snapshots["queries"], out / snapshots["reference"]
            ref.write_text(">s\nTTTTCCCC\n", encoding="utf-8")
            replay = evaluate_eulerian_decoy(snapshot_queries, snapshot_ref, root / "replay", replicates=5,
                                              replay_provenance=provenance)
            for field in ("base_seed", "input_queries_sha256", "input_reference_sha256", "coverage_criterion", "routing_config",
                          "recover_short_fragments", "blast_parameters"):
                self.assertEqual(replay["provenance"][field], provenance[field])
            self.assertEqual(replay["provenance"]["replicates"], 5)
            with self.assertRaisesRegex(ValueError, "diferem dos hashes"):
                evaluate_eulerian_decoy(snapshot_queries, ref, root / "invalid", replay_provenance=provenance)


@unittest.skipUnless(shutil.which("blastn") and shutil.which("makeblastdb"), "BLAST+ tools required")
class EulerianBlastComparisonTests(unittest.TestCase):
    def test_real_blast_paired_comparison_and_export_integration(self):
        rng = random.Random(77)
        ref_seq = "".join(rng.choice("ACGT") for _ in range(2500))
        base_seed = 20261202
        rep1_seed = replicate_seeds(base_seed, 3)[0]
        decoy1_seq = shuffle_fasta_records({"viral_ref": ref_seq}, rep1_seed)[0][1]

        # Construct a 35 bp chimeric query whose first 20 bp match the original ref
        # (>= 20 bp eligible span) while a 25 bp suffix (sharing a 10-mer bridge)
        # matches decoy replicate 1 exactly -> higher decoy bitscore and alert=True.
        anchor = None
        for i in range(0, len(ref_seq) - 20):
            bridge = ref_seq[i + 10 : i + 20]
            pos = decoy1_seq.find(bridge)
            if pos != -1 and pos + 25 <= len(decoy1_seq) and decoy1_seq[pos + 10 : pos + 25] != ref_seq[i + 20 : i + 35]:
                anchor = ref_seq[i : i + 20] + decoy1_seq[pos + 10 : pos + 25]
                break
        if anchor is None:
            for klen in (8, 7):
                for i in range(0, len(ref_seq) - 20):
                    bridge = ref_seq[i + 20 - klen : i + 20]
                    pos = decoy1_seq.find(bridge)
                    if pos != -1 and pos + 28 <= len(decoy1_seq):
                        anchor = ref_seq[i : i + 20] + decoy1_seq[pos + klen : pos + 28]
                        break
                if anchor is not None:
                    break
        self.assertIsNotNone(anchor)
        self.assertGreaterEqual(len(anchor), 20)
        self.assertLessEqual(len(anchor), 39)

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

    def test_sub_20bp_noise_filtered_and_empty_queries_and_rna_handled(self):
        rng = random.Random(505)
        ref_seq = "".join(rng.choice("ACGT") for _ in range(1500))
        with tempfile.TemporaryDirectory() as tmp_dir:
            root = Path(tmp_dir)
            ref_fa = root / "ref_rna.fa"
            qry_fa = root / "qry_mixed.fa"
            ref_fa.write_text(f">rna_ref\n{ref_seq.replace('T', 'U')}\n", encoding="utf-8")
            # 12-bp seed + mismatch padding (length 30): must be excluded by minimum_aligned_bp=20
            short_seed = ref_seq[100:112] + ("AAAAACCCCCGGGGGTTT"[:18])
            # 30-bp RNA exact hit: must be normalized U->T and recovered
            rna_exact = ref_seq[300:330].replace("T", "U")
            qry_fa.write_text(f">sub20_seed\n{short_seed}\n>rna_exact\n{rna_exact}\n", encoding="utf-8")

            report = evaluate_eulerian_decoy(qry_fa, ref_fa, root / "out_mixed", replicates=1, threads=1)
            by_id = {row["qseqid"]: row for row in report["candidates"]}
            self.assertIsNone(by_id["sub20_seed"]["original_best_bitscore"])
            self.assertIsNotNone(by_id["rna_exact"]["original_best_bitscore"])

            empty_fa = root / "empty.fa"
            empty_fa.write_text("", encoding="utf-8")
            with self.assertRaises(ValueError):
                evaluate_eulerian_decoy(empty_fa, ref_fa, root / "out_fail", replicates=1, threads=1)
            empty_report = evaluate_eulerian_decoy(
                empty_fa, ref_fa, root / "out_empty", replicates=1, threads=1, allow_empty_queries=True,
            )
            self.assertEqual(empty_report["summary"]["total_queries"], 0)
            self.assertIs(empty_report["verdict_modified"], False)

            gap_fa = root / "gap.fa"
            gap_fa.write_text(">gapped\nACGT--ACGTACGTACGTACGT\n", encoding="utf-8")
            with self.assertRaises(ValueError):
                evaluate_eulerian_decoy(gap_fa, ref_fa, root / "out_gap", replicates=1, threads=1)


if __name__ == "__main__":
    unittest.main()
