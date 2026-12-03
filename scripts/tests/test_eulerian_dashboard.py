# SPDX-License-Identifier: GPL-3.0-or-later
"""Dashboard backend and HTTP route tests for Eulerian decoy evaluations (2.2.0)."""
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

from dashboard import eulerian as dash_eulerian  # noqa: E402
from dashboard.handler import DashboardHandler  # noqa: E402
from dashboard.jobs import build_command  # noqa: E402


class EulerianDashboardTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="eulerian-dash-")
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        (self.root / "data/ref").mkdir(parents=True)
        (self.root / "data/ref/ptv.fa").write_text(">PTV_REF\nACGTACGTACGTACGTACGTACGT\n", encoding="utf-8")
        (self.root / "queries.fa").write_text(">q1\nACGTACGTACGTACGTACGT\n", encoding="utf-8")

        ev_run = self.root / "results/evidence/runs/run-sealed-1"
        ev_run.mkdir(parents=True)
        (ev_run / "candidate_sequences.fa").write_text(">cand1\nACGTACGTACGTACGTACGT\n", encoding="utf-8")
        (ev_run / "sample_evidence.json").write_text('{"run_id":"run-sealed-1"}\n', encoding="utf-8")
        (ev_run / "SUCCESS.json").write_text('{"status":"done","run_id":"run-sealed-1"}\n', encoding="utf-8")
        (self.root / "results/runs/run-sealed-1").mkdir(parents=True)
        (self.root / "results/runs/run-sealed-1/metadata.json").write_text(
            json.dumps({"run_id": "run-sealed-1", "params": {"db": "ptv"}}),
            encoding="utf-8",
        )

    def test_build_command_eulerian_standalone_and_pipeline_env(self):
        with patch("dashboard.jobs.get_repo_root", return_value=self.root), \
             patch("dashboard.config.get_repo_root", return_value=self.root):
            cmd, _ = build_command("eulerian_decoy", {
                "eval_id": "eval-job-1",
                "source_run_id": "run-sealed-1",
                "replicates": 5,
                "seed": 42,
            })
            self.assertIn("scripts/evidence/eulerian_decoy.py", cmd[1])
            self.assertIn(str((self.root / "results/evidence/runs/run-sealed-1/candidate_sequences.fa").resolve()), cmd)
            self.assertIn(str((self.root / "data/ref/ptv.fa").resolve()), cmd)
            self.assertEqual(cmd[cmd.index("--replicates") + 1], "5")
            self.assertEqual(cmd[cmd.index("--seed") + 1], "42")

            with patch.dict(os.environ, {"BLAST_DB": str(self.root / "blastdb/ptv")}):
                (self.root / "data/raw").mkdir(parents=True, exist_ok=True)
                (self.root / "config").mkdir(exist_ok=True)
                cfg = self.root / "picornavirus.env"
                cfg.write_text('DB="ptv"\n', encoding="utf-8")
                with patch("dashboard.jobs.get_config_env_path", return_value=cfg):
                    _, env = build_command("evidence_pipeline", {
                        "sample": "amostra_a",
                        "db": "ptv",
                        "eulerian_decoy": True,
                        "eulerian_replicates": 3,
                        "eulerian_seed": 999,
                    })
                    self.assertEqual(env["EVIDENCE_EULERIAN_DECOY"], "true")
                    self.assertEqual(env["EVIDENCE_EULERIAN_REPLICATES"], "3")
                    self.assertEqual(env["EVIDENCE_EULERIAN_SEED"], "999")

    def test_replay_uses_sealed_reference_seed_and_routing_record(self):
        run_id = "run-sealed-1"
        run_dir = self.root / "results/evidence/runs" / run_id
        reference = run_dir / dash_eulerian.REFERENCE_SNAPSHOT
        reference.write_text(">saved\nACGTACGT\n", encoding="utf-8")
        integrated = run_dir / "eulerian_decoy_report.json"
        report = {"schema": "genein.eulerian_decoy.v1", "verdict_modified": False}
        integrated.write_text(json.dumps(report), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "insumos e parâmetros preservados"):
            dash_eulerian.resolve_eulerian_inputs({"source_run_id": run_id}, self.root)

        report["provenance"] = {
            "base_seed": 73,
            "coverage_scope": dash_eulerian.COVERAGE_SCOPE,
            "routing_config": {"blast": {"short_max_bp": 45}},
            "input_snapshots": {"queries": "candidate_sequences.fa", "reference": reference.name},
        }
        integrated.write_text(json.dumps(report), encoding="utf-8")
        params = {"source_run_id": run_id, "replicates": 5}
        resolved = dash_eulerian.resolve_eulerian_inputs(params, self.root)
        self.assertEqual(resolved["reference_fasta"], reference)
        self.assertEqual(resolved["seed"], 73)
        self.assertEqual(resolved["evaluation_mode"], "replay")
        with patch("dashboard.jobs.get_repo_root", return_value=self.root):
            cmd, _ = build_command("eulerian_decoy", params)
        self.assertEqual(cmd[cmd.index("--replay-report") + 1], str(integrated))
        self.assertEqual(cmd[cmd.index("--replay-sha256") + 1], resolved["replay_sha256"])

        alternative = dash_eulerian.resolve_eulerian_inputs({**params, "db": "ptv"}, self.root)
        self.assertEqual(alternative["evaluation_mode"], "alternative")
        self.assertNotEqual(alternative["reference_fasta"], reference)
        self.assertIsNone(alternative["replay_path"])

        eval_dir = self.root / "results/eulerian_decoy/alternative-1"
        dash_eulerian.write_eulerian_metadata(eval_dir, {"source_run_id": run_id, "evaluation_mode": "alternative"})
        (eval_dir / integrated.name).write_text(json.dumps(report), encoding="utf-8")
        displayed = dash_eulerian.load_eulerian_result(run_id=run_id, repo_root=self.root)
        self.assertEqual(displayed["source"], "run")
        dash_eulerian.write_eulerian_metadata(eval_dir, {
            "source_run_id": run_id, "evaluation_mode": "replay", "replay_sha256": resolved["replay_sha256"],
        })
        displayed = dash_eulerian.load_eulerian_result(run_id=run_id, repo_root=self.root)
        self.assertEqual(displayed["source"], "posthoc")

    def test_posthoc_storage_and_get_endpoints_do_not_mutate_sealed_run(self):
        eval_dir = self.root / "results/eulerian_decoy/eval-abc"
        eval_dir.mkdir(parents=True)
        (eval_dir / "metadata.json").write_text(json.dumps({
            "eval_id": "eval-abc",
            "source_run_id": "run-sealed-1",
            "db": "ptv",
            "replicates": 1,
            "seed": 20261202,
            "created_at": "2026-12-02T12:00:00Z",
        }), encoding="utf-8")
        report_payload = {
            "schema": "genein.eulerian_decoy.v1",
            "verdict_modified": False,
            "provenance": {"method": "altschul_erickson_dinuc_v1", "base_seed": 20261202, "replicates": 1},
            "summary": {"total_queries": 1, "original_hit_candidates": 1, "alert_candidates": 0, "replicates": 1},
            "by_length_bin": [],
            "candidates": [],
        }
        (eval_dir / "eulerian_decoy_report.json").write_text(json.dumps(report_payload), encoding="utf-8")
        (eval_dir / "eulerian_decoy_report.md").write_text("# Relatorio\n", encoding="utf-8")
        (eval_dir / "eulerian_decoy_queries.tsv").write_text("qseqid\talert\nq1\tFalse\n", encoding="utf-8")

        loaded = dash_eulerian.load_eulerian_result(run_id="run-sealed-1", repo_root=self.root)
        self.assertTrue(loaded["found"])
        self.assertEqual(loaded["source"], "posthoc")
        self.assertEqual(loaded["eval_id"], "eval-abc")
        self.assertFalse((self.root / "results/evidence/runs/run-sealed-1/eulerian_decoy_report.json").exists())

        with patch("dashboard.handler.REPO_ROOT", self.root), \
             patch("dashboard.config.get_repo_root", return_value=self.root):
            server = ThreadingHTTPServer(("127.0.0.1", 0), DashboardHandler)
            server.dashboard_token = "t" * 64
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                conn = http.client.HTTPConnection(*server.server_address, timeout=5)
                headers = {"Cookie": f"genein_session={server.dashboard_token}"}
                conn.request("GET", "/api/eulerian-decoy/runs?source_run=run-sealed-1", headers=headers)
                r1 = conn.getresponse()
                d1 = json.loads(r1.read().decode("utf-8"))
                self.assertEqual(r1.status, 200)
                self.assertEqual(len(d1["evaluations"]), 1)

                conn.request("GET", "/api/eulerian-decoy/result?run=run-sealed-1", headers=headers)
                r2 = conn.getresponse()
                d2 = json.loads(r2.read().decode("utf-8"))
                self.assertEqual(r2.status, 200)
                self.assertTrue(d2["found"])

                conn.request("GET", "/api/eulerian-decoy/artifact?id=eval-abc&type=tsv", headers=headers)
                r3 = conn.getresponse()
                d3 = r3.read().decode("utf-8")
                self.assertEqual(r3.status, 200)
                self.assertIn("qseqid\talert", d3)
                conn.close()
            finally:
                server.shutdown()
                server.server_close()
                thread.join()

        with self.assertRaises(ValueError):
            dash_eulerian._db_fasta_for_name("../../secret", self.root)


if __name__ == "__main__":
    unittest.main()
