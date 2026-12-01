# SPDX-License-Identifier: GPL-3.0-or-later
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "scripts" / "evidence"))
sys.path.insert(0, str(ROOT / "scripts" / "lib" / "validation"))

from activation_policy import (
    load_experimental_activation_policy,
    load_public_activation_policy,
)
from experimental_policy import (
    apply_parameters,
    baseline_thresholds,
    load_experimental_policy,
    materialize_experimental_policy,
)


class ExperimentalParamOverrideTests(unittest.TestCase):
    def test_apply_parameters_covers_all_seven_sections(self):
        base = baseline_thresholds(ROOT)
        updated = apply_parameters(
            base,
            {
                "blast.explicit_dust": False,
                "locus.gap_bp": 50,
                "support.minimum_base_quality": 25,
                "specificity.minimum_delta_bitscore": 20,
                "sample_evidence.multi_locus_total_bp": 200,
                "controls.provisional_sample_to_negative_ratio": 5,
                "phylogeny.minimum_informative_sites": 15,
            },
        )
        self.assertFalse(updated["blast"]["explicit_dust"])
        self.assertEqual(updated["locus"]["gap_bp"], 50)
        self.assertEqual(updated["support"]["minimum_base_quality"], 25)
        self.assertEqual(updated["specificity"]["minimum_delta_bitscore"], 20)
        self.assertEqual(updated["sample_evidence"]["multi_locus_total_bp"], 200)
        self.assertEqual(updated["controls"]["provisional_sample_to_negative_ratio"], 5)
        self.assertEqual(updated["phylogeny"]["minimum_informative_sites"], 15)

    def test_apply_parameters_rejects_unknown_key(self):
        base = baseline_thresholds(ROOT)
        with self.assertRaises(ValueError):
            apply_parameters(base, {"nonexistent.key": 1})

    def test_experimental_loader_allows_modified_params_only_when_opted_in(self):
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp)
            paths = materialize_experimental_policy(
                parameters={"specificity.minimum_delta_bitscore": 5},
                parameter_set_id="sweep-5",
                out_dir=out_dir,
            )
            policy = load_experimental_policy(paths)
            self.assertEqual(policy["thresholds"]["specificity"]["minimum_delta_bitscore"], 5)
            self.assertEqual(policy["activation_context"], "GENERAL")

            # Manually modify profile without updating expected_profile_sha256
            profiles_doc = json.loads(paths["profiles"].read_text(encoding="utf-8"))
            profiles_doc["profiles"]["validation-analysis"]["thresholds"]["controls"][
                "provisional_sample_to_negative_ratio"
            ] = 15
            paths["profiles"].write_text(json.dumps(profiles_doc), encoding="utf-8")

            with self.assertRaises(ValueError):
                load_experimental_activation_policy(paths["activation"], profiles_path=paths["profiles"])

            relaxed = load_experimental_activation_policy(
                paths["activation"],
                profiles_path=paths["profiles"],
                allow_unverified_test_profile=True,
            )
            self.assertEqual(relaxed["activation_context"], "EXPERIMENTAL_UNFROZEN_TEST")
            self.assertTrue(relaxed["profile_hash_override"])
            self.assertEqual(relaxed["thresholds"]["controls"]["provisional_sample_to_negative_ratio"], 15)

            # Public loader stays strict regardless
            with self.assertRaises(ValueError):
                load_public_activation_policy(paths["activation"], profiles_path=paths["profiles"])

    def test_env_var_enables_experimental_override(self):
        import os

        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp)
            paths = materialize_experimental_policy(
                parameters={"phylogeny.minimum_informative_sites": 10},
                parameter_set_id="env-test",
                out_dir=out_dir,
            )
            profiles_doc = json.loads(paths["profiles"].read_text(encoding="utf-8"))
            profiles_doc["profiles"]["validation-analysis"]["thresholds"]["phylogeny"][
                "minimum_informative_sites"
            ] = 8
            paths["profiles"].write_text(json.dumps(profiles_doc), encoding="utf-8")

            prev = os.environ.get("GENEIN_ALLOW_TEST_PARAMS")
            os.environ["GENEIN_ALLOW_TEST_PARAMS"] = "1"
            try:
                relaxed = load_experimental_activation_policy(
                    paths["activation"], profiles_path=paths["profiles"]
                )
                self.assertTrue(relaxed["profile_hash_override"])
                self.assertEqual(relaxed["thresholds"]["phylogeny"]["minimum_informative_sites"], 8)
            finally:
                if prev is None:
                    os.environ.pop("GENEIN_ALLOW_TEST_PARAMS", None)
                else:
                    os.environ["GENEIN_ALLOW_TEST_PARAMS"] = prev


if __name__ == "__main__":
    unittest.main()
