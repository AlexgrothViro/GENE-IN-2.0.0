# SPDX-License-Identifier: GPL-3.0-or-later
"""Regression tests for the concrete failures from the academic review."""
import copy
import json
import sys
import unittest
from unittest.mock import patch
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "scripts/evidence"))
from classify_sample import classify
from competitive_hits import evaluate
from evidence_contract import validate_document
from export_evidence import render
sys.path.insert(0, str(ROOT / "scripts/lib"))
from evidence_analytics import EvidenceAnalyticsService


def hit(subject, taxon, score, category="TARGET_VIRUS", task="blastn"):
    return dict(qseqid="q", sseqid=subject, taxon=taxon, best_bitscore=str(score),
                query_coverage="1.0", low_complexity_status="ACCEPTABLE", category=category, task=task)


def locus(subject="A", intervals="1-20", orientation="+", task="blastn", number=1, bp=20, length=100):
    return dict(locus_id=f"L{number}", sseqid=subject, taxon=f"taxon-{subject}",
                query_ids="q", category="TARGET_VIRUS", reference_intervals=intervals,
                reference_length=str(length), covered_reference_bp=str(bp), max_query_length=str(bp),
                max_query_covered_bp=str(bp), orientation=orientation, task=task)


def long_locus(subject="A", intervals="1-200", number=1, **kwargs):
    """A locus long enough to count toward the 2.1.0 verdict (>= 150 bp)."""
    return locus(subject, intervals, number=number, bp=200, length=1000, **kwargs)


def run(loci, competitive):
    return classify("sample", loci, competitive, [], [], "UNCONTROLLED", "shotgun")


class ScientificCorrectionsTests(unittest.TestCase):
    def test_host_best_hits_stay_exploratory_and_out_of_the_verdict(self):
        # 2.1.0: a hit whose best match is the host never makes a sample
        # "recovered" (audit: a dirty negative control was DETECTED before).
        competitive = evaluate([hit("A", "taxon-A", 20), hit("host", "host", 40, "HOST")])
        value = run([long_locus()], competitive)
        self.assertEqual(value["analysis_outcome"], "NO_EVIDENCE_RECOVERED")
        self.assertEqual(value["evidence_level"], "NO_SIGNAL")
        self.assertEqual(value["evidence_label"], "Nenhum candidato recuperado")
        self.assertEqual(value["candidates"], [])
        self.assertEqual(value["metrics"]["total_nonredundant_reference_bp"], 0)
        self.assertEqual(value["metrics"]["reference_coverage_status"], "NO_ELIGIBLE_REFERENCE")
        self.assertEqual(value["metrics"]["qualification_status"], "NOT_QUALIFIED")
        [kept] = value["exploratory_candidates"]
        self.assertEqual(kept["exploratory_reason"], "NON_TARGET_BEST")
        self.assertEqual(kept["specificity_status"], "NON_TARGET_BEST")
        self.assertEqual(value["exploratory_reference_coverage"]["by_reference"][0]["aligned_reference_bp"], 200)
        self.assertFalse(value["exploratory_reference_coverage"]["counted_in_verdict"])
        report = render(value)
        self.assertIn("SEM_CANDIDATOS_PARA_REVISAO", report)

    def test_qualified_sample_without_validated_control_stays_at_review(self):
        competitive = evaluate([hit("A", "taxon-A", 100), hit("host", "host", 40, "HOST")])
        value = run([long_locus()], competitive)
        self.assertEqual(value["analysis_outcome"], "CANDIDATES_FOR_REVIEW")
        self.assertEqual(value["evidence_level"], "REVIEW")
        self.assertEqual(value["metrics"]["qualification_rule"], "SINGLE_SPECIFIC_LOCUS")
        self.assertEqual(value["candidates"][0]["qualification_status"], "QUALIFIED")
        controlled = classify("sample", [long_locus()], competitive, [], [], "CONTROL_BELOW_SAMPLE", "shotgun")
        self.assertEqual(controlled["evidence_level"], "DETECTED")
        not_applicable = classify("sample", [long_locus()], competitive, [], [], "CONTROL_NOT_APPLICABLE", "shotgun")
        self.assertEqual(not_applicable["evidence_level"], "REVIEW")
        report = render(value)
        self.assertIn("CANDIDATOS_PARA_REVISAO", report)
        self.assertIn("não representa confirmação viral", report)
        self.assertIn("Suporte por reads não foi medido", report)

    def test_reference_union_ignores_strand_task_and_overlapping_loci(self):
        # Four loci on one reference qualify by the multi-locus rule.
        loci = [long_locus(intervals="1-200"), long_locus(intervals="1-200", orientation="-", number=2),
                long_locus(intervals="100-300", task="blastn-short", number=3),
                long_locus(intervals="400-500", number=4)]
        value = run(loci, [])
        self.assertEqual(value["metrics"]["qualification_rule"], "MULTI_LOCUS")
        self.assertEqual(value["metrics"]["total_nonredundant_reference_bp"], 401)
        self.assertEqual(value["reference_coverage"]["by_reference"][0]["reference_intervals"], "1-300;400-500")
        self.assertEqual(len(value["candidates"]), 4)

    def test_union_separates_references_and_segments(self):
        second = locus(subject="B", intervals="1-10", number=2)
        segment = dict(locus(intervals="1-10", number=3), segment="segment2")
        value = run([locus(), second, segment], [])
        # Loci from 20 bp are candidates for review even when the sample does not qualify.
        self.assertEqual(value["evidence_level"], "REVIEW")
        self.assertEqual(value["metrics"]["qualification_status"], "NOT_QUALIFIED")
        self.assertEqual(value["metrics"]["total_nonredundant_reference_bp"], 40)
        self.assertEqual(len(value["reference_coverage"]["by_reference"]), 3)

    def test_missing_coordinates_are_not_invented_from_covered_count(self):
        value = run([locus(intervals="")], [])
        self.assertIsNone(value["metrics"]["total_nonredundant_reference_bp"])  # coordenadas ausentes = não medido (null)
        self.assertIsNone(value["reference_coverage"]["by_reference"][0]["aligned_reference_bp"])
        self.assertEqual(value["metrics"]["reference_coverage_status"], "NOT_EVALUATED")
        self.assertEqual(value["reference_coverage"]["by_reference"][0]["status"], "NOT_EVALUATED")
        validate_document(value)
        from report_details import render_details
        with tempfile.TemporaryDirectory() as directory:
            self.assertIn("| não avaliado | NOT_EVALUATED |", render_details(directory, value))

    def test_unmeasured_coverage_written_as_zero_is_rejected_only_in_new_documents(self):
        value = run([locus(intervals="")], [])
        zero = copy.deepcopy(value)
        zero["metrics"]["total_nonredundant_reference_bp"] = 0
        with self.assertRaisesRegex(ValueError, "must be null"):
            validate_document(zero)
        zero["reference_coverage"]["by_reference"][0]["aligned_reference_bp"] = 0
        with self.assertRaisesRegex(ValueError, "must be null"):
            validate_document(zero)
        # A 2.0.x document (scientific_revision v1) wrote 0 there and stays readable.
        from evidence_contract import _accept_unmeasured
        _accept_unmeasured(0, "x", legacy_zero=True)
        with self.assertRaises(ValueError):
            _accept_unmeasured(0, "x", legacy_zero=False)

    def test_invalid_coordinates_or_inconsistent_reference_lengths_fail(self):
        for interval in ("0-20", "20-10", "90-110"):
            with self.subTest(interval=interval), self.assertRaises(ValueError):
                run([locus(intervals=interval)], [])
        with self.assertRaisesRegex(ValueError, "inconsistent reference length"):
            run([locus(), dict(locus(number=2), reference_length="200")], [])

    def test_weaker_reference_does_not_borrow_best_reference_specificity(self):
        comp = evaluate([hit("A", "taxon-A", 100), hit("B", "taxon-B", 50), hit("host", "host", 80, "HOST")])
        value = run([long_locus("A"), long_locus("B", number=2)], comp)
        [a] = value["candidates"]
        [b] = value["exploratory_candidates"]
        self.assertEqual(a["specificity_status"], "TARGET_SPECIFIC")
        self.assertEqual(a["taxonomic_status"], "PANEL_TAXON_PREFERRED")
        self.assertEqual(b["specificity_status"], "NON_TARGET_BEST")
        self.assertEqual(b["taxonomic_status"], "NON_TARGET_BEST")

    def test_tied_target_species_remain_taxonomically_ambiguous(self):
        comp = evaluate([hit("A", "taxon-A", 100), hit("B", "taxon-B", 100), hit("host", "host", 80, "HOST")])
        value = run([long_locus("A"), long_locus("B", number=2)], comp)
        self.assertEqual(len(value["candidates"]), 2)
        self.assertTrue(all(c["specificity_status"] == "TARGET_SPECIFIC" for c in value["candidates"]))
        self.assertTrue(all(c["taxonomic_status"] == "AMBIGUOUS" for c in value["candidates"]))

    def test_no_other_taxon_or_unlabelled_competitor_is_not_species_confirmation(self):
        for hits in ([hit("A", "taxon-A", 100), hit("host", "host", 80, "HOST")],
                     [hit("A", "taxon-A", 100), hit("host", "host", 80, "HOST"), hit("unknown", "", 10, "UNLABELED")]):
            with self.subTest(hits=hits):
                value = run([long_locus()], evaluate(hits))
                result = (value["candidates"] or value["exploratory_candidates"])[0]
                self.assertNotEqual(result["taxonomic_status"], "PANEL_TAXON_PREFERRED")

    def test_reference_binding_and_task_binding_for_existing_competitive_tables(self):
        comp = [dict(qseqid="q", task="blastn", target_sseqid="A", specificity_status="TARGET_SPECIFIC")]
        value = run([long_locus("A"), long_locus("B", number=2), long_locus("A", task="blastn-short", number=3)], comp)
        self.assertEqual([c["specificity_status"] for c in value["candidates"]], ["TARGET_SPECIFIC", "NOT_EVALUATED", "NOT_EVALUATED"])
        self.assertTrue(all(c["taxonomic_status"] == "NOT_EVALUATED" for c in value["candidates"]))

    def test_unknown_query_only_status_cannot_qualify_a_reference(self):
        value = run([locus()], [dict(qseqid="q", task="blastn", specificity_status="TARGET_SPECIFIC")])
        self.assertEqual(value["specificity_status"], "NOT_EVALUATED")

    def test_contract_rejects_reintroduced_double_count_or_false_qualification(self):
        base = run([locus()], [])
        for metric, number in (("total_nonredundant_reference_bp", 40), ("qualifying_loci", 1), ("promotion_eligible_candidate_count", 1)):
            value = copy.deepcopy(base)
            value["metrics"][metric] = number
            with self.subTest(metric=metric), self.assertRaises(ValueError):
                validate_document(value)

    def test_duplicate_query_task_or_reference_evidence_fails(self):
        comp = evaluate([hit("A", "taxon-A", 100)])
        with self.assertRaisesRegex(ValueError, "duplicate competitive query/task"):
            run([locus()], [*comp, *comp])
        value = json.loads(comp[0]["target_evidence_json"])
        comp[0]["target_evidence_json"] = json.dumps(value * 2)
        with self.assertRaisesRegex(ValueError, "duplicate competitive reference_id"):
            run([locus()], comp)

    def test_analytics_api_keeps_availability_separate_and_exposes_reference_evidence(self):
        value = run([long_locus()], evaluate([hit("A", "taxon-A", 100), hit("host", "host", 40, "HOST")]))
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary)
            (directory/'sample_evidence.json').write_text(json.dumps(value), encoding='utf-8')
            service = EvidenceAnalyticsService(None)
            with patch.object(service, '_run', return_value=('id', directory, {}, {'valid_alpha2': True}, {})):
                response = service.summary('id')
            self.assertEqual(response['metadata']['evidence_label'], 'Candidatos para revisão')
            self.assertEqual(response['promotion_summary']['eligible'], 0)
            self.assertEqual(response['availability_summary']['available'], 1)
            self.assertEqual(response['availability_summary']['qualification_status'], 'QUALIFIED')
            self.assertEqual(response['candidates'][0]['specificity_status'], 'TARGET_SPECIFIC')
            self.assertEqual(response['candidates'][0]['taxonomic_status'], 'NOT_EVALUATED')


if __name__ == "__main__":
    unittest.main()
