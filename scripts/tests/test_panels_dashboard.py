# SPDX-License-Identifier: GPL-3.0-or-later
"""Dashboard backend and HTTP route tests for competitive panels and 1-click remapping."""
import http.client
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "scripts/lib"), str(ROOT / "scripts/pipeline"), str(ROOT / "scripts/evidence")]

from common import sha256_file, write_json_atomic  # noqa: E402
from dashboard.evidence_options import optional_evidence_inputs  # noqa: E402
from dashboard.handler import DashboardHandler  # noqa: E402
from dashboard.jobs import build_command  # noqa: E402
from dashboard.panels import PanelGateError, resolve_database_remapping_source  # noqa: E402


class PanelsDashboardTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="panels-dash-")
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        (self.root / "config").mkdir(parents=True)
        (self.root / "config/panel_recipes.json").write_text(
            (ROOT / "config/panel_recipes.json").read_text(encoding="utf-8"),
            encoding="utf-8",
        )
        (self.root / "data/ref").mkdir(parents=True)
        (self.root / "bowtie2").mkdir(parents=True)
        (self.root / "data/ref/ptv.fa").write_text(">PTV\nACGTACGTACGT\n", encoding="utf-8")
        for part in ("1", "2", "3", "4", "rev.1", "rev.2"):
            (self.root / "bowtie2" / f"ptv.{part}.bt2").write_bytes(b"bt2")

        self.target_fa = self.root / "virus.fa"
        self.near_fa = self.root / "near.fa"
        self.host_fa = self.root / "host.fa"
        self.target_fa.write_text(">v1\n" + ("ACGT" * 25) + "\n", encoding="utf-8")
        self.near_fa.write_text(">n1\n" + ("TGCA" * 25) + "\n", encoding="utf-8")
        self.host_fa.write_text(">h1\n" + ("AAAA" * 100) + "\n", encoding="utf-8")

        # Create one fake ready panel to verify listing and export.
        panel_dir = self.root / "ref/evidence_panels/panels/painel_pronto"
        (panel_dir / "blast").mkdir(parents=True)
        (panel_dir / "bowtie2").mkdir(parents=True)
        (panel_dir / "panel.fa").write_text(">GI2_TARGET_VIRUS_1_v1\nACGT\n>GI2_HOST_1_h1\nTGCA\n", encoding="utf-8")
        (panel_dir / "labels.tsv").write_text(
            "sseqid\tcategory\ttaxon\tsegment\n"
            "GI2_TARGET_VIRUS_1_v1\tTARGET_VIRUS\tv1\tunsegmented\n"
            "GI2_HOST_1_h1\tHOST\th1\tunsegmented\n",
            encoding="utf-8",
        )
        for ext in ("nhr", "nin", "nsq"):
            (panel_dir / "blast" / f"panel.{ext}").write_bytes(b"blast")
        for part in ("1", "2", "3", "4", "rev.1", "rev.2"):
            (panel_dir / "bowtie2" / f"panel.{part}.bt2").write_bytes(b"bt2")
        blast_files = {
            f"panel.{ext}": {
                "size": (panel_dir / "blast" / f"panel.{ext}").stat().st_size,
                "sha256": sha256_file(panel_dir / "blast" / f"panel.{ext}"),
            }
            for ext in ("nhr", "nin", "nsq")
        }
        write_json_atomic(panel_dir / "blast/panel.db-manifest.json", {"schema_version": "1.0", "produced_files": blast_files})
        all_files = sorted(p for p in panel_dir.rglob("*") if p.is_file())
        write_json_atomic(
            panel_dir / "panel_manifest.json",
            {
                "schema_version": "2.0",
                "panel_id": "painel_pronto",
                "created_at": "2026-12-02T12:00:00Z",
                "sequence_count": 2,
                "total_bases": 8,
                "categories": ["HOST", "TARGET_VIRUS"],
                "index_kind": "bt2",
                "constructors": {},
                "files": {p.relative_to(panel_dir).as_posix(): {"size": p.stat().st_size, "sha256": sha256_file(p)} for p in all_files},
            },
        )
        write_json_atomic(
            panel_dir / "SUCCESS.json",
            {
                "panel_id": "painel_pronto",
                "status": "done",
                "shadow_mode": False,
                "manifest": "panel_manifest.json",
                "manifest_sha256": sha256_file(panel_dir / "panel_manifest.json"),
            },
        )

    def test_preflight_rejects_ready_panel_mismatch_before_index_checks(self):
        panel = self.root / "ref/evidence_panels/panels/painel_pronto"
        other = self.root / "ref/evidence_panels/panels/other"
        effective = {
            "competition_enabled": True, "competition_db": str(other / "blast/panel"),
            "competition_labels": str(other / "labels.tsv"),
            "remapping_enabled": True, "remapping_reference": str(panel / "panel.fa"),
            "remapping_index": str(panel / "bowtie2/panel"), "library_mode": "shotgun",
        }
        with patch("dashboard.evidence_options.resolve_optional_inputs", return_value=({}, {"effective": effective})), \
             patch("dashboard.evidence_options.verify_database") as verify, \
             patch("dashboard.evidence_options.validate_mapping_reference") as inspect:
            with self.assertRaisesRegex(ValueError, "mesmo painel 'painel_pronto'"):
                optional_evidence_inputs({}, root=self.root)
            effective["competition_enabled"] = False
            with self.assertRaisesRegex(ValueError, "mesmo painel 'painel_pronto'"):
                optional_evidence_inputs({}, root=self.root)
        verify.assert_not_called()
        inspect.assert_not_called()

    def test_build_command_panel_gate_and_remapping_source(self):
        rem = resolve_database_remapping_source("teschovirus_a", self.root)
        self.assertTrue(rem["ready"])
        self.assertEqual(rem["db"], "ptv")
        self.assertTrue(rem["reference"].endswith("ptv.fa"))

        with patch("dashboard.jobs.get_repo_root", return_value=self.root), \
             patch("dashboard.config.get_repo_root", return_value=self.root):
            cmd, _ = build_command("build_competitive_panel", {
                "panel_id": "novo_painel",
                "sources": {"TARGET_VIRUS": [str(self.target_fa)], "NEAR_NON_TARGET_VIRUS": [str(self.near_fa)]},
            })
            self.assertIn("competitive_panel_manager.py", cmd[1])
            self.assertIn("--panel-id", cmd)

            with self.assertRaises(PanelGateError) as ctx:
                build_command("build_competitive_panel", {
                    "panel_id": "novo_painel_grande",
                    "sources": {"TARGET_VIRUS": [str(self.target_fa)], "HOST": [str(self.host_fa)]},
                    "host_max_bases": 100,
                })
            self.assertEqual(ctx.exception.gate["code"], "HOST_LIMIT_EXCEEDED")

    def test_http_panel_routes_preflight_list_export_and_import(self):
        with patch("dashboard.handler.REPO_ROOT", self.root), \
             patch("dashboard.config.get_repo_root", return_value=self.root):
            server = ThreadingHTTPServer(("127.0.0.1", 0), DashboardHandler)
            server.dashboard_token = "p" * 64
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                conn = http.client.HTTPConnection(*server.server_address, timeout=5)
                headers = {"Cookie": f"genein_session={server.dashboard_token}", "Content-Type": "application/json"}

                conn.request("GET", "/api/panels", headers={"Cookie": headers["Cookie"]})
                r1 = conn.getresponse()
                d1 = json.loads(r1.read().decode("utf-8"))
                self.assertEqual(r1.status, 200)
                self.assertEqual([p["panel_id"] for p in d1["panels"]], ["painel_pronto"])

                conn.request("GET", "/api/panels/remapping-source?db=ptv", headers={"Cookie": headers["Cookie"]})
                r2 = conn.getresponse()
                d2 = json.loads(r2.read().decode("utf-8"))
                self.assertEqual(r2.status, 200)
                self.assertTrue(d2["ready"])

                conn.request(
                    "POST",
                    "/api/panels/preflight",
                    body=json.dumps({
                        "sources": {"TARGET_VIRUS": [str(self.target_fa)], "HOST": [str(self.host_fa)]},
                        "host_max_bases": 100,
                    }),
                    headers=headers,
                )
                r3 = conn.getresponse()
                d3 = json.loads(r3.read().decode("utf-8"))
                self.assertEqual(r3.status, 200)
                self.assertFalse(d3["ok"])
                self.assertEqual(d3["code"], "HOST_LIMIT_EXCEEDED")

                conn.request("GET", "/api/panels/export?id=painel_pronto", headers={"Cookie": headers["Cookie"]})
                r4 = conn.getresponse()
                archive_bytes = r4.read()
                self.assertEqual(r4.status, 200)
                self.assertGreater(len(archive_bytes), 100)

                conn.request("GET", "/api/panels/remapping-source?db=../../secret", headers={"Cookie": headers["Cookie"]})
                r5 = conn.getresponse()
                r5.read()
                self.assertEqual(r5.status, 400)
                conn.close()
            finally:
                server.shutdown()
                server.server_close()
                thread.join()


if __name__ == "__main__":
    unittest.main()
