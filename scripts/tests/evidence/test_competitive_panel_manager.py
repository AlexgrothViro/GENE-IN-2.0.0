# SPDX-License-Identifier: GPL-3.0-or-later
"""Tests for competitive_panel_manager, base/disk gates, .tar.gz export/import, and recipes."""
import gzip
import hashlib
import json
from pathlib import Path
import random
import shutil
import sys
import tarfile
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "scripts/evidence"))

from competitive_panel_manager import (  # noqa: E402
    build_panel,
    count_fasta_bases,
    export_panel_archive,
    import_panel_archive,
    inspect_sources_and_gate,
    list_panels,
    load_panel_recipes,
    verify_panel_ready,
)
from verify_blast_database_manifest import verify as verify_blast_manifest  # noqa: E402


class PanelGateAndRecipeTests(unittest.TestCase):
    def test_counts_plain_and_gzip_bases_and_blocks_split_host_over_limit(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            target = root / "target.fa"
            host1 = root / "host1.fa.gz"
            host2 = root / "host2.fa.gz"
            target.write_text(">vir1\n" + ("ACGT" * 50) + "\n", encoding="utf-8")
            with gzip.open(host1, "wt", encoding="utf-8") as h1:
                h1.write(">h1\n" + ("A" * 600) + "\n")
            with gzip.open(host2, "wt", encoding="utf-8") as h2:
                h2.write(">h2\n" + ("C" * 500) + "\n")

            self.assertEqual(count_fasta_bases(target), (1, 200))
            self.assertEqual(count_fasta_bases(host1), (1, 600))

            # Splitting 1,100 bases across two .gz files still hits a 1,000-base HOST limit.
            blocked = inspect_sources_and_gate(
                {"TARGET_VIRUS": [target], "HOST": [host1, host2]},
                root / "panels_out",
                host_max_bases=1000,
                free_bytes_override=10**12,
            )
            self.assertFalse(blocked["ok"])
            self.assertEqual(blocked["code"], "HOST_LIMIT_EXCEEDED")
            self.assertEqual(blocked["host_bases"], 1100)
            self.assertEqual(blocked["actions"], ["revise_host", "open_builder"])

            # A complete small viral genome passes cleanly when under limit,
            # while low free disk triggers INSUFFICIENT_DISK_SPACE across total_bases.
            allowed = inspect_sources_and_gate(
                {"TARGET_VIRUS": [target], "HOST": [host1]},
                root / "panels_out",
                host_max_bases=1000,
                free_bytes_override=10**12,
            )
            self.assertTrue(allowed["ok"])

            no_disk = inspect_sources_and_gate(
                {"TARGET_VIRUS": [target], "HOST": [host1]},
                root / "panels_out",
                host_max_bases=1000,
                free_bytes_override=1024,
            )
            self.assertFalse(no_disk["ok"])
            self.assertEqual(no_disk["code"], "INSUFFICIENT_DISK_SPACE")

    def test_recipes_catalog_structure_and_inline_oligo_hashes(self):
        recipes_doc = load_panel_recipes(ROOT)
        self.assertEqual(recipes_doc.get("schema"), "genein.panel_recipes.v1")
        recipes = recipes_doc.get("recipes") or []
        self.assertGreaterEqual(len(recipes), 2)
        for recipe in recipes:
            if recipe["recipe_id"] == "technical_controls_v1":
                for oligo in recipe["categories"]["VECTOR_ADAPTER"]:
                    self.assertEqual(
                        hashlib.sha256(oligo["inline_sequence"].encode("utf-8")).hexdigest(),
                        oligo["sha256"],
                    )


@unittest.skipUnless(shutil.which("makeblastdb") and shutil.which("bowtie2-build"), "makeblastdb and bowtie2-build required")
class RealPanelBuildExportImportTests(unittest.TestCase):
    def test_build_export_and_offline_import_with_integrity_guards(self):
        rng = random.Random(20261203)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            viral = root / "viral.fa"
            near = root / "near.fa.gz"
            viral_seq = "".join(rng.choice("ACGT") for _ in range(400))
            near_seq = "".join(rng.choice("ACGT") for _ in range(400))
            viral.write_text(f">PTV_ref\n{viral_seq}\n", encoding="utf-8")
            with gzip.open(near, "wt", encoding="utf-8") as handle:
                handle.write(f">PSV_near\n{near_seq}\n")

            out_root_a = root / "lab_a"
            created = build_panel(
                "painel_teste_v1",
                {"TARGET_VIRUS": [viral], "NEAR_NON_TARGET_VIRUS": [near]},
                out_root_a,
                threads=1,
            )
            self.assertTrue(created["ready"])
            self.assertEqual(created["sequence_count"], 2)
            self.assertEqual(created["total_bases"], 800)
            self.assertEqual(len(list_panels(out_root_a)), 1)
            verify_blast_manifest(Path(created["competition_db"]))

            archive = root / "painel_teste_v1.tar.gz"
            export_panel_archive("painel_teste_v1", out_root_a, archive)
            self.assertTrue(archive.is_file())

            # Offline import into another lab root validates hashes and constructors cleanly.
            out_root_b = root / "lab_b"
            imported = import_panel_archive(archive, out_root_b)
            self.assertTrue(imported["ready"])
            self.assertEqual(imported["panel_id"], "painel_teste_v1")
            self.assertEqual(imported["sequence_count"], 2)
            verify_blast_manifest(Path(imported["competition_db"]))

            # Tampered file inside archive must be rejected before promotion.
            bad_hash_tar = root / "tampered.tar.gz"
            extract_tmp = root / "tamper_stage"
            with tarfile.open(archive, "r:gz") as tar:
                tar.extractall(extract_tmp)
            labels_file = extract_tmp / "painel_teste_v1" / "labels.tsv"
            labels_file.write_text(labels_file.read_text(encoding="utf-8") + "fake\tHOST\tx\tu\n", encoding="utf-8")
            with tarfile.open(bad_hash_tar, "w:gz") as tar:
                tar.add(extract_tmp / "painel_teste_v1", arcname="painel_teste_v1")
            with self.assertRaises(ValueError):
                import_panel_archive(bad_hash_tar, root / "lab_c")

            # Path traversal member inside archive must be rejected immediately.
            traversal_tar = root / "traversal.tar.gz"
            evil = root / "evil.txt"
            evil.write_text("x", encoding="utf-8")
            with tarfile.open(traversal_tar, "w:gz") as tar:
                tar.add(evil, arcname="../escape.txt")
            with self.assertRaises(ValueError):
                import_panel_archive(traversal_tar, root / "lab_d")

            # Long IDs (>50 chars) + recipe oligos + RNA U->T must index cleanly without makeblastdb local-id error.
            long_viral = root / "long_viral.fa"
            long_adapters = root / "adapters.fa"
            long_rna_seq = "".join(rng.choice("ACGU") for _ in range(300))
            long_viral.write_text(
                f">VERY_LONG_VIRAL_ACCESSION_STRAIN_IDENTIFIER_OVER_60_CHARS_2026\n{long_rna_seq}\n",
                encoding="utf-8",
            )
            recipes_doc = load_panel_recipes(ROOT)
            tech = next(r for r in recipes_doc["recipes"] if r["recipe_id"] == "technical_controls_v1")
            long_adapters.write_text(
                "".join(f">{o['id']}\n{o['inline_sequence']}\n" for o in tech["categories"]["VECTOR_ADAPTER"]),
                encoding="utf-8",
            )
            long_out = root / "lab_long"
            long_panel = build_panel(
                "painel_ids_longos_v1",
                {"TARGET_VIRUS": [long_viral], "VECTOR_ADAPTER": [long_adapters]},
                long_out,
                threads=1,
            )
            self.assertTrue(long_panel["ready"])
            panel_fa_text = Path(long_panel["remapping_reference"]).read_text(encoding="utf-8")
            seq_lines = "".join(line for line in panel_fa_text.splitlines() if not line.startswith(">"))
            self.assertNotIn("U", seq_lines)

            # Unlisted file (e.g. rogue .bt2l hijack) inside panel dir or archive must fail readiness.
            rogue_file = Path(long_panel["panel_dir"]) / "bowtie2" / "panel.1.bt2l"
            rogue_file.write_bytes(b"rogue-bt2l")
            self.assertFalse(verify_panel_ready(long_panel["panel_dir"])["ready"])
            rogue_file.unlink()

            # Duplicate member path inside .tar.gz must be rejected by import_panel_archive.
            dup_tar = root / "dup.tar.gz"
            with tarfile.open(dup_tar, "w:gz") as tar:
                with tarfile.open(archive, "r:gz") as src_tar:
                    for member in src_tar.getmembers():
                        extracted = src_tar.extractfile(member) if member.isreg() else None
                        tar.addfile(member, extracted)
                        if member.name.endswith("labels.tsv"):
                            extracted2 = src_tar.extractfile(member)
                            tar.addfile(member, extracted2)
            with self.assertRaises(ValueError):
                import_panel_archive(dup_tar, root / "lab_dup")


if __name__ == "__main__":
    unittest.main()
