# SPDX-License-Identifier: GPL-3.0-or-later
"""Rules changed by the pre-release audit of 02/12/2026 (version 2.1.0)."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "scripts/evidence"))

from build_loci import build_loci, build_loci_disk, load_competitive_statuses  # noqa: E402
from classify_sample import classify, only_unsupported_read_level_evidence  # noqa: E402
from common import write_tsv_atomic  # noqa: E402
from competitive_hits import FIELDS as COMPETITIVE_FIELDS, background_from_labels, evaluate  # noqa: E402
from evidence_contract import CONTROL_PASS, labels_for_control  # noqa: E402


def hit(subject, category, score, qcov="1.0", query="q", task="blastn"):
    return dict(qseqid=query, sseqid=subject, taxon=subject, category=category, task=task,
                best_bitscore=str(score), query_coverage=qcov, low_complexity_status="ACCEPTABLE")


def fragment(query, subject, category, reference, query_intervals, task="blastn"):
    return dict(qseqid=query, sseqid=subject, category=category, task=task, orientation="+",
                segment="unsegmented", reference_intervals=reference, query_intervals=query_intervals,
                slen="3000", best_bitscore="100", sum_bitscore="100", adj_identity="0.95",
                best_evalue="1e-10", qlen="600", hsp_count="1", taxon=subject, low_complexity_status="ACCEPTABLE")


class SpecificityTests(unittest.TestCase):
    def test_target_covering_much_more_than_an_accidental_competitor_is_specific(self):
        # 1b: target 100% of the query, a 12 bp contaminant hit 1.5%.
        row = evaluate([hit("virus", "TARGET_VIRUS", 900), hit("bacterium", "KNOWN_CONTAMINANT", 24, "0.015")])[0]
        self.assertEqual(row["specificity_status"], "TARGET_SPECIFIC")
        self.assertAlmostEqual(float(row["qcov_difference_abs_pp"]), 98.5)

    def test_competitor_covering_more_than_the_target_is_not_specific(self):
        # Bitscore for the target, query coverage for the competitor: the two
        # criteria disagree, so the status is not evaluated, with its own flag.
        row = evaluate([hit("virus", "TARGET_VIRUS", 900, "0.40"), hit("host", "HOST", 200, "0.90")])[0]
        self.assertEqual(row["specificity_status"], "NOT_EVALUATED")
        self.assertIn("SCORE_COVERAGE_CRITERIA_NOT_MET", row["specificity_flags"])

    def test_competitor_slightly_ahead_is_a_tie_not_a_better_non_target_hit(self):
        row = evaluate([hit("virus", "TARGET_VIRUS", 100), hit("host", "HOST", 102)])[0]
        self.assertEqual(row["specificity_status"], "AMBIGUOUS")
        row = evaluate([hit("virus", "TARGET_VIRUS", 100), hit("host", "HOST", 200)])[0]
        self.assertEqual(row["specificity_status"], "NON_TARGET_BEST")

    def test_no_competitor_is_specific_only_when_the_database_has_a_background(self):
        # 1a
        alone = [hit("virus", "TARGET_VIRUS", 900)]
        self.assertEqual(evaluate(alone)[0]["specificity_status"], "NOT_EVALUATED")
        self.assertIn("NO_NON_TARGET_COMPETITOR", evaluate(alone)[0]["specificity_flags"])
        row = evaluate(alone, background_present=True)[0]
        self.assertEqual(row["specificity_status"], "TARGET_SPECIFIC")
        self.assertEqual(row["specificity_flags"], "NO_COMPETITOR_HIT_WITH_BACKGROUND")
        details = json.loads(row["target_evidence_json"])
        self.assertEqual(details[0]["specificity_status"], "TARGET_SPECIFIC")
        # An incomplete search never becomes specific.
        unverified = evaluate(alone, search_complete=False, background_present=True)[0]
        self.assertEqual(unverified["specificity_status"], "NOT_EVALUATED")

    def test_only_host_contaminant_neighbour_or_vector_labels_count_as_background(self):
        with tempfile.TemporaryDirectory() as directory:
            labels = Path(directory) / "labels.tsv"
            labels.write_text("sseqid\tcategory\nv\tTARGET_VIRUS\nu\tUNLABELED\ns\tSYNTHETIC_SEQUENCE\n")
            self.assertFalse(background_from_labels(labels))
            for category in ("HOST", "KNOWN_CONTAMINANT", "NEAR_NON_TARGET_VIRUS", "VECTOR_ADAPTER"):
                labels.write_text(f"sseqid\tcategory\nv\tTARGET_VIRUS\nb\t{category}\n")
                self.assertTrue(background_from_labels(labels), category)
        self.assertFalse(background_from_labels(None))


class LocusClassTests(unittest.TestCase):
    def competitive(self, rows):
        directory = Path(tempfile.mkdtemp())
        path = directory / "competitive.tsv"
        write_tsv_atomic(path, rows, COMPETITIVE_FIELDS)
        return load_competitive_statuses(path)

    def test_short_hits_of_other_queries_do_not_join_a_long_target_locus(self):
        # Bug 3: a 1,389 bp viral contig and 12 bp bacterial hits on the same stretch.
        rows = [fragment("viral", "virus", "TARGET_VIRUS", "1001-2389", "1-1389")]
        rows += [fragment(f"bac{i}", "virus", "TARGET_VIRUS", f"{1100 + 40 * i}-{1111 + 40 * i}", "5-16")
                 for i in range(5)]
        competitive = evaluate([hit("virus", "TARGET_VIRUS", 900, query="viral")]
                               + [hit("bacterium", "KNOWN_CONTAMINANT", 800, query=f"bac{i}") for i in range(5)]
                               + [hit("virus", "TARGET_VIRUS", 24, "0.02", query=f"bac{i}") for i in range(5)],
                               background_present=True)
        statuses = self.competitive(competitive)
        loci = build_loci(rows, 100, statuses=statuses, minimum_candidate_bp=50)
        by_class = {locus["locus_class"]: locus for locus in loci}
        self.assertEqual(by_class["ELIGIBLE"]["query_ids"], "viral")
        self.assertNotIn("viral", by_class["EXPLORATORY"]["query_ids"])
        value = classify("s", loci, competitive, [], [], "CONTROL_BELOW_SAMPLE", "shotgun")
        [candidate] = value["candidates"]
        self.assertEqual(candidate["specificity_status"], "TARGET_SPECIFIC")
        self.assertEqual(value["evidence_level"], "DETECTED")
        self.assertTrue(all(item["exploratory_reason"] == "SHORT_ALIGNMENT"
                            for item in value["exploratory_candidates"]))

    def test_one_query_with_a_long_and_a_short_row_stays_in_one_class(self):
        rows = [fragment("q", "virus", "TARGET_VIRUS", "16-65", "1-50"),
                fragment("q", "virus", "TARGET_VIRUS", "517-523", "44-50")]
        loci = build_loci(rows, 100, minimum_candidate_bp=50)
        self.assertEqual({locus["locus_class"] for locus in loci}, {"ELIGIBLE"})

    def test_disk_and_memory_builders_agree(self):
        rows = [fragment("a", "virus", "TARGET_VIRUS", "1-300", "1-300"),
                fragment("b", "virus", "TARGET_VIRUS", "100-112", "1-12")]
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "fragments.tsv"
            write_tsv_atomic(source, rows, list(rows[0]))
            disk = list(build_loci_disk(source, 100, minimum_candidate_bp=50, work_dir=directory,
                                        output_dir=directory))
        memory = build_loci(rows, 100, minimum_candidate_bp=50)
        self.assertEqual(sorted(l["locus_id"] for l in disk), sorted(l["locus_id"] for l in memory))


class VerdictTests(unittest.TestCase):
    def long_locus(self, number=1, intervals="1-600", query="q"):
        return dict(locus_id=f"L{number}", sseqid="virus", category="TARGET_VIRUS", query_ids=query,
                    orientation="+", task="blastn", reference_intervals=intervals, reference_length="3000",
                    covered_reference_bp="600", max_query_covered_bp="600", max_query_length="600",
                    locus_class="ELIGIBLE", query_intervals=f"{query}:1-600")

    def specific(self, query="q"):
        return evaluate([hit("virus", "TARGET_VIRUS", 900, query=query)], background_present=True)

    def test_control_not_applicable_is_not_a_validated_control(self):
        self.assertNotIn("CONTROL_NOT_APPLICABLE", CONTROL_PASS)
        self.assertEqual(labels_for_control("CONTROL_NOT_APPLICABLE", has_candidates=True), ("CANDIDATES_FOR_REVIEW", "REVIEW"))
        self.assertEqual(labels_for_control("CONTROL_BELOW_SAMPLE", has_candidates=True), ("EVIDENCE_RECOVERED", "DETECTED"))
        self.assertEqual(labels_for_control("CONTROL_BELOW_SAMPLE", has_candidates=True, qualified=False),
                         ("CANDIDATES_FOR_REVIEW", "REVIEW"))
        self.assertEqual(labels_for_control("UNCONTROLLED", has_candidates=False), ("NO_EVIDENCE_RECOVERED", "NO_SIGNAL"))

    def test_single_unassembled_read_without_support_stays_review(self):
        fragments = [{"qseqid": "q", "assembly_method": "read_level"}]
        lonely = classify("s", [self.long_locus()], self.specific(), [], [], "CONTROL_BELOW_SAMPLE", "shotgun",
                          fragments=fragments)
        self.assertEqual(lonely["evidence_level"], "REVIEW")
        self.assertTrue(any("leituras não montadas" in caveat for caveat in lonely["caveats"]))
        support = [{"reference_id": "virus", "category": "TARGET_VIRUS", "locus_id": "L1",
                    "support_status": "SUPPORT_AVAILABLE", "unique_templates": "2", "distinct_starts": "2"}]
        supported = classify("s", [self.long_locus()], self.specific(), support, [], "CONTROL_BELOW_SAMPLE",
                             "shotgun", fragments=fragments)
        self.assertEqual(supported["evidence_level"], "DETECTED")
        # The profile now asks for 2 templates (2.1.0), the same number the Desktop uses.
        self.assertFalse(only_unsupported_read_level_evidence(supported["candidates"], fragments, 2, 2))

    def test_assembled_contig_is_not_held_by_the_read_level_guard(self):
        fragments = [{"qseqid": "q", "assembly_method": "velvet"}]
        value = classify("s", [self.long_locus()], self.specific(), [], [], "CONTROL_BELOW_SAMPLE", "shotgun",
                         fragments=fragments)
        self.assertEqual(value["evidence_level"], "DETECTED")

    def test_two_short_loci_on_one_reference_qualify_and_one_does_not(self):
        def short(number, start):
            return dict(self.long_locus(number, f"{start}-{start + 79}", f"q{number}"),
                        covered_reference_bp="80", max_query_covered_bp="80", max_query_length="80",
                        query_intervals=f"q{number}:1-80")
        one = classify("s", [short(1, 1)], [], [], [], "CONTROL_BELOW_SAMPLE", "shotgun")
        self.assertEqual((one["evidence_level"], one["metrics"]["qualification_status"]), ("REVIEW", "NOT_QUALIFIED"))
        two = classify("s", [short(1, 1), short(2, 1001)], [], [], [], "CONTROL_BELOW_SAMPLE", "shotgun")
        self.assertEqual((two["evidence_level"], two["metrics"]["qualification_rule"]), ("DETECTED", "MULTI_LOCUS"))

    def test_hits_below_twenty_bp_never_reach_review(self):
        tiny = dict(self.long_locus(), covered_reference_bp="12", max_query_covered_bp="12", max_query_length="12",
                    reference_intervals="1-12", locus_class="EXPLORATORY", query_intervals="q:1-12")
        value = classify("s", [tiny], [], [], [], "UNCONTROLLED", "shotgun")
        self.assertEqual(value["evidence_level"], "NO_SIGNAL")
        self.assertEqual(value["exploratory_candidates"][0]["exploratory_reason"], "SHORT_ALIGNMENT")


class AlertTests(unittest.TestCase):
    def test_untested_competition_is_flagged_at_the_top_of_the_report(self):
        from export_evidence import render
        locus = VerdictTests.long_locus(VerdictTests())
        untested = classify("s", [locus], [], [], [], "UNCONTROLLED", "shotgun")
        self.assertEqual([item["code"] for item in untested["alerts"]], ["COMPETITION_NOT_TESTED"])
        report = render(untested)
        self.assertIn("não para diagnóstico", report.split("## Estado público")[0])
        self.assertIn("COMPETITION_NOT_TESTED", report.split("## Estado público")[0])
        tested = classify("s", [locus], VerdictTests.specific(VerdictTests()), [], [], "UNCONTROLLED", "shotgun")
        self.assertEqual(tested["alerts"], [])

    def test_oversized_upload_points_to_the_local_path_import(self):
        handler = (ROOT / "scripts/dashboard/handler.py").read_text(encoding="utf-8")
        self.assertEqual(handler.count("FASTQ acima de 500 MB: use Importar por caminho"), 1)
        self.assertEqual(handler.count("Para arquivos grandes use Importar por caminho"), 2)
        page = (ROOT / "dashboard/js/operational.js").read_text(encoding="utf-8")
        self.assertIn("500 * 1024 * 1024", page)


class BatchReclassificationTests(unittest.TestCase):
    def test_batch_reclassification_reads_the_fragment_table(self):
        source = (ROOT / "scripts/evidence/apply_control_status.py").read_text(encoding="utf-8")
        self.assertIn('fragments=compact_fragments(iter_tsv(directory / "fragment_evidence.tsv"))', source)
        run = (ROOT / "scripts/evidence/run.sh").read_text(encoding="utf-8")
        self.assertIn('--fragments "$OUTDIR/fragment_evidence.tsv"', run)
        self.assertLess(run.index("competitive_hits.py"), run.index("build_loci.py"))


class LegacyIdentityTests(unittest.TestCase):
    def test_only_a_v1_document_with_the_previous_public_identity_uses_it(self):
        from activation_policy import load_public_activation_policy, policy_identity
        from evidence_contract import (PREVIOUS_POLICY_IDENTITIES, SCIENCE_REVISION, SCIENCE_REVISION_V1,
                                       expected_policy_identity)
        active = load_public_activation_policy()
        previous = PREVIOUS_POLICY_IDENTITIES[SCIENCE_REVISION_V1]
        legacy = dict(previous, scientific_revision=SCIENCE_REVISION_V1)
        self.assertEqual(expected_policy_identity(legacy, active), previous)
        # A new revision, or an explicitly requested policy, needs the active identity.
        self.assertEqual(expected_policy_identity(dict(legacy, scientific_revision=SCIENCE_REVISION), active),
                         policy_identity(active))
        self.assertEqual(expected_policy_identity(legacy, active, explicit=True), policy_identity(active))
        self.assertNotEqual(previous, policy_identity(active))


class CompactFragmentsTests(unittest.TestCase):
    def test_one_row_per_query_read_level_only_when_every_row_is(self):
        from classify_sample import compact_fragments
        rows = [dict(qseqid="r1", assembly_method="read_level"), dict(qseqid="r1", assembly_method="read_level"),
                dict(qseqid="c1", assembly_method="megahit"), dict(qseqid="m", assembly_method="read_level"),
                dict(qseqid="m", assembly_method="spades")]
        self.assertEqual({row["qseqid"]: row["assembly_method"] for row in compact_fragments(iter(rows))},
                         {"r1": "read_level", "c1": "assembled", "m": "assembled"})


if __name__ == "__main__":
    unittest.main()
