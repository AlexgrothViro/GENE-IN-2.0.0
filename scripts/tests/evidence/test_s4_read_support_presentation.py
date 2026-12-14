# SPDX-License-Identifier: GPL-3.0-or-later
"""Regression tests for S4 read support presentation vs. similarity alignment."""
from __future__ import annotations

import copy
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "scripts" / "evidence"))
sys.path.insert(0, str(ROOT / "scripts" / "lib"))

from classify_sample import classify  # noqa: E402
from common import write_json_atomic  # noqa: E402
from evidence_analytics import EvidenceAnalyticsService  # noqa: E402
from evidence_contract import PIPELINE_VERSION, SCHEMA_VERSION, validate_document  # noqa: E402
from export_evidence import render  # noqa: E402
from activation_policy import load_public_activation_policy, policy_identity  # noqa: E402


def _s4_loci():
    return [
        {
            "locus_id": "LOCUS_0a16058ec5e0",
            "sseqid": "NC_003985.1",
            "taxon": "NC_003985.1",
            "category": "UNLABELED",
            "segment": "unsegmented",
            "orientation": "+",
            "task": "blastn-short",
            "reference_intervals": "8-6292;6294-7116",
            "reference_length": "7117",
            "covered_reference_bp": "7108",
            "max_query_length": "100",
            "max_query_covered_bp": "100",
            "query_ids": "gir_1;gir_2",
            "locus_class": "ELIGIBLE",
        },
        {
            "locus_id": "LOCUS_32d0844b9509",
            "sseqid": "NC_003985.1",
            "taxon": "NC_003985.1",
            "category": "UNLABELED",
            "segment": "unsegmented",
            "orientation": "-",
            "task": "blastn-short",
            "reference_intervals": "8-7116",
            "reference_length": "7117",
            "covered_reference_bp": "7109",
            "max_query_length": "100",
            "max_query_covered_bp": "100",
            "query_ids": "gir_1;gir_2",
            "locus_class": "ELIGIBLE",
        },
    ]


def _s4_read_support(status: str = "SUPPORT_AVAILABLE", unique_templates: int = 0):
    return [
        {
            "sample_id": "s4",
            "reference_id": "NC_003985.1",
            "category": "UNLABELED",
            "locus_id": locus_id,
            "unique_templates": str(unique_templates),
            "distinct_starts": "0",
            "proper_pair_templates": "0",
            "support_status": status,
        }
        for locus_id in ("LOCUS_0a16058ec5e0", "LOCUS_32d0844b9509")
    ]


def _s4_coverage(breadth_1x: float = 0.0):
    return [
        {
            "reference_id": "NC_003985.1",
            "category": "UNLABELED",
            "locus_id": locus_id,
            "breadth_1x": str(breadth_1x),
            "breadth_3x": "0",
            "median_depth_covered": "0",
            "max_window_depth_fraction": "0",
        }
        for locus_id in ("LOCUS_0a16058ec5e0", "LOCUS_32d0844b9509")
    ]


class S4ReadSupportPresentationTests(unittest.TestCase):
    def test_s4_01_zero_remapping_without_competition_emits_specific_alert_and_keeps_verdict(self):
        doc = classify(
            "s4_01", _s4_loci(), [], _s4_read_support(), _s4_coverage(),
            "UNCONTROLLED", "shotgun",
        )
        self.assertEqual(doc["analysis_outcome"], "CANDIDATES_FOR_REVIEW")
        self.assertEqual(doc["evidence_level"], "REVIEW")
        self.assertEqual(doc["metrics"]["total_nonredundant_reference_bp"], 7109)
        codes = [item["code"] for item in doc["alerts"]]
        self.assertEqual(codes, ["COMPETITION_NOT_TESTED", "ZERO_REMAPPING_SUPPORT_WITHOUT_COMPETITION"])
        zero_alert = doc["alerts"][1]
        self.assertEqual(zero_alert["locus_ids"], ["LOCUS_0a16058ec5e0", "LOCUS_32d0844b9509"])
        self.assertEqual(
            zero_alert["message"],
            "Foram alinhados 7.109 pb à referência por similaridade. "
            "O remapeamento registrou 0 templates únicos e 0% de cobertura por reads a 1×. "
            "A especificidade competitiva não foi avaliada.",
        )

        report = render(doc)
        self.assertIn("ZERO_REMAPPING_SUPPORT_WITHOUT_COMPETITION", report)
        self.assertIn("COMPETITION_NOT_TESTED", report)
        self.assertIn("Foram alinhados 7.109 pb à referência por similaridade.", report)
        self.assertIn("O remapeamento registrou 0 templates únicos e 0% de cobertura por reads a 1×.", report)
        self.assertIn("| Bases alinhadas à referência por similaridade | 7.109 pb |", report)
        self.assertIn("| Templates únicos no remapeamento | 0 |", report)
        self.assertIn("| Cobertura por reads a 1× no locus | 0% |", report)

    def test_s4_00_without_remapping_keeps_support_not_evaluated(self):
        doc = classify("s4_00", _s4_loci(), [], [], [], "UNCONTROLLED", "shotgun")
        self.assertEqual(doc["analysis_outcome"], "CANDIDATES_FOR_REVIEW")
        self.assertEqual(doc["evidence_level"], "REVIEW")
        self.assertEqual([item["code"] for item in doc["alerts"]], ["COMPETITION_NOT_TESTED"])

        report = render(doc)
        self.assertIn("COMPETITION_NOT_TESTED", report)
        self.assertNotIn("ZERO_REMAPPING_SUPPORT_WITHOUT_COMPETITION", report)
        self.assertIn("Foram alinhados 7.109 pb à referência por similaridade. Suporte por reads não avaliado.", report)
        self.assertIn("| Bases alinhadas à referência por similaridade | 7.109 pb |", report)
        self.assertIn("| Templates únicos no remapeamento | Não avaliado |", report)
        self.assertIn("| Cobertura por reads a 1× no locus | Não avaliado |", report)

    def test_s4_10_with_competition_reports_no_signal_and_real_remapping_state(self):
        comp = [
            {
                "qseqid": qid,
                "task": "blastn-short",
                "target_sseqid": "NC_003985.1",
                "specificity_status": "NON_TARGET_BEST",
            }
            for qid in ("gir_1", "gir_2")
        ]
        doc = classify("s4_10", _s4_loci(), comp, [], [], "UNCONTROLLED", "shotgun")
        self.assertEqual(doc["analysis_outcome"], "NO_EVIDENCE_RECOVERED")
        self.assertEqual(doc["evidence_level"], "NO_SIGNAL")
        self.assertEqual(doc["alerts"], [])

        report = render(doc)
        self.assertIn("Nenhum candidato principal recuperado", report)
        self.assertIn("NO_SIGNAL", report)
        self.assertIn("Suporte por reads não avaliado.", report)
        self.assertIn("| Bases alinhadas à referência por similaridade | 0 pb |", report)
        self.assertIn("| Templates únicos no remapeamento | Não avaliado |", report)

    def test_legacy_record_with_missing_support_never_infers_measured_zero(self):
        doc = classify("s4_legacy", _s4_loci(), [], [], [], "UNCONTROLLED", "shotgun")
        legacy = copy.deepcopy(doc)
        legacy["alerts"] = []
        for cand in legacy["candidates"]:
            cand.pop("support", None)
            cand.pop("coverage", None)
        report = render(legacy, validated=True)
        self.assertIn("Suporte por reads não avaliado.", report)
        self.assertNotIn("ZERO_REMAPPING_SUPPORT_WITHOUT_COMPETITION", report)
        self.assertIn("| Templates únicos no remapeamento | Não avaliado |", report)
        self.assertIn("| Cobertura por reads a 1× no locus | Não avaliado |", report)

    def test_multilocus_positive_with_untested_zero_locus_flags_only_affected_locus_and_keeps_verdict(self):
        loci = [
            {
                "locus_id": "LOCUS_POS_1",
                "sseqid": "NC_003985.1",
                "taxon": "NC_003985.1",
                "category": "TARGET_VIRUS",
                "segment": "unsegmented",
                "orientation": "+",
                "task": "blastn",
                "reference_intervals": "100-999",
                "reference_length": "7117",
                "covered_reference_bp": "900",
                "max_query_length": "900",
                "max_query_covered_bp": "900",
                "query_ids": "q_pos",
                "locus_class": "ELIGIBLE",
            },
            {
                "locus_id": "LOCUS_ZERO_2",
                "sseqid": "NC_004441.1",
                "taxon": "NC_004441.1",
                "category": "UNLABELED",
                "segment": "unsegmented",
                "orientation": "-",
                "task": "blastn-short",
                "reference_intervals": "200-499",
                "reference_length": "7388",
                "covered_reference_bp": "300",
                "max_query_length": "100",
                "max_query_covered_bp": "100",
                "query_ids": "q_zero",
                "locus_class": "ELIGIBLE",
            },
        ]
        competitive = [
            {
                "qseqid": "q_pos",
                "task": "blastn",
                "target_sseqid": "NC_003985.1",
                "specificity_status": "TARGET_SPECIFIC",
            }
        ]
        support = [
            {
                "sample_id": "mixed",
                "reference_id": "NC_003985.1",
                "category": "TARGET_VIRUS",
                "locus_id": "LOCUS_POS_1",
                "unique_templates": "152",
                "distinct_starts": "90",
                "proper_pair_templates": "140",
                "support_status": "SUPPORT_AVAILABLE",
            },
            {
                "sample_id": "mixed",
                "reference_id": "NC_004441.1",
                "category": "UNLABELED",
                "locus_id": "LOCUS_ZERO_2",
                "unique_templates": "0",
                "distinct_starts": "0",
                "proper_pair_templates": "0",
                "support_status": "SUPPORT_AVAILABLE",
            },
        ]
        coverage = [
            {
                "reference_id": "NC_003985.1",
                "category": "TARGET_VIRUS",
                "locus_id": "LOCUS_POS_1",
                "breadth_1x": "0.899",
                "breadth_3x": "0.85",
                "median_depth_covered": "12",
                "max_window_depth_fraction": "0.5",
            },
            {
                "reference_id": "NC_004441.1",
                "category": "UNLABELED",
                "locus_id": "LOCUS_ZERO_2",
                "breadth_1x": "0.0",
                "breadth_3x": "0.0",
                "median_depth_covered": "0.0",
                "max_window_depth_fraction": "0.0",
            },
        ]
        doc = classify("mixed", loci, competitive, support, coverage, "CONTROL_BELOW_SAMPLE", "shotgun")
        self.assertEqual(doc["analysis_outcome"], "EVIDENCE_RECOVERED")
        self.assertEqual(doc["evidence_level"], "DETECTED")
        self.assertEqual([a["code"] for a in doc["alerts"]], ["ZERO_REMAPPING_SUPPORT_WITHOUT_COMPETITION"])
        alert = doc["alerts"][0]
        self.assertEqual(alert["locus_ids"], ["LOCUS_ZERO_2"])
        self.assertIn("LOCUS_ZERO_2", alert["message"])
        self.assertIn("300 pb", alert["message"])
        self.assertNotIn("LOCUS_POS_1", alert["message"])

        report = render(doc)
        self.assertIn("| Templates únicos no remapeamento | 152 |", report)
        self.assertIn("| Cobertura por reads a 1× no locus | 89,9% |", report)
        self.assertIn("LOCUS_ZERO_2", report)
        # Positive locus must not carry the zero-support note.
        pos_line = next(line for line in report.splitlines() if line.startswith("- `LOCUS_POS_1`"))
        zero_line = next(line for line in report.splitlines() if line.startswith("- `LOCUS_ZERO_2`"))
        self.assertNotIn("0 templates únicos no remapeamento", pos_line)
        self.assertIn("0 templates únicos no remapeamento", zero_line)

    def test_analytics_summary_forwards_alerts_and_per_candidate_states_without_inferring_zeros(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "config").mkdir(parents=True)
            for name in ("evidence_profiles.json", "evidence_activation.json"):
                (root / "config" / name).write_text((ROOT / "config" / name).read_text(encoding="utf-8"), encoding="utf-8")
            run_id = "s4-summary-test"
            run_dir = root / "results" / "evidence" / "runs" / run_id
            state_dir = root / "results" / "evidence" / "state"
            run_dir.mkdir(parents=True)
            state_dir.mkdir(parents=True)

            doc = classify("s4_01", _s4_loci(), [], _s4_read_support(), _s4_coverage(), "UNCONTROLLED", "shotgun", run_id=run_id)
            write_json_atomic(run_dir / "sample_evidence.json", doc)
            policy = load_public_activation_policy()
            ident = policy_identity(policy)
            state = {
                "run_id": run_id,
                "sample_ids": ["s4_01"],
                "status": "done",
                "execution_status": "done",
                "analysis_outcome": doc["analysis_outcome"],
                "evidence_level": doc["evidence_level"],
                "pipeline_version": PIPELINE_VERSION,
                "schema_version": SCHEMA_VERSION,
                **ident,
            }
            write_json_atomic(state_dir / f"{run_id}.json", state)

            svc = EvidenceAnalyticsService.__new__(EvidenceAnalyticsService)
            from evidence_dashboard import EvidenceDashboardService
            dash = EvidenceDashboardService(root)
            analytics = EvidenceAnalyticsService(dash)

            from unittest.mock import patch
            with patch.object(dash, "inspect_run", return_value={"status": "EVIDENCE_VALID", "valid_alpha2": True, "complete": True, "errors": [], "message": ""}):
                summary = analytics.summary(run_id)
            self.assertEqual([a["code"] for a in summary["alerts"]], ["COMPETITION_NOT_TESTED", "ZERO_REMAPPING_SUPPORT_WITHOUT_COMPETITION"])
            self.assertEqual(summary["specificity"]["status"], "NOT_EVALUATED")
            self.assertEqual(summary["coverage"]["status"], "INSUFFICIENT_COVERAGE")
            self.assertEqual(len(summary["candidates"]), 2)
            self.assertEqual(summary["candidates"][0]["coverage"]["status"], "AVAILABLE")
            self.assertEqual(summary["candidates"][0]["support"]["status"], "SUPPORT_AVAILABLE")
            self.assertEqual(summary["candidates"][0]["covered_reference_bp"], 7108)


if __name__ == "__main__":
    unittest.main()
