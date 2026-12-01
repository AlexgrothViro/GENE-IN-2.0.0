# SPDX-License-Identifier: GPL-3.0-or-later
"""SPAdes always gets a -m that fits the memory this machine can give now."""
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HELPER = ROOT / "scripts/lib/memory.sh"


def run(params, available_gib=None, cgroup_gib=None, env_extra=None):
    with tempfile.TemporaryDirectory() as tmp:
        env = {"PATH": "/usr/bin:/bin", "GENEIN_MEMINFO_PATH": str(Path(tmp) / "missing")}
        if available_gib is not None:
            meminfo = Path(tmp) / "meminfo"
            meminfo.write_text(f"MemTotal: 33554432 kB\nMemAvailable: {int(available_gib * 1048576)} kB\n")
            env["GENEIN_MEMINFO_PATH"] = str(meminfo)
        cgroup = Path(tmp) / "memory.max"
        cgroup.write_text("max\n" if cgroup_gib is None else f"{int(cgroup_gib * 1073741824)}\n")
        env["GENEIN_CGROUP_MEMORY_MAX"] = str(cgroup)
        env.update(env_extra or {})
        return subprocess.run(["bash", "-c", 'source "$0"; genein_spades_params_with_memory "$1" Teste', str(HELPER), params],
                              env=env, text=True, capture_output=True)


class MemoryCeilingTests(unittest.TestCase):
    def test_adds_m_from_available_memory_minus_reserve(self):
        result = run("--rnaviral", available_gib=6.5)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), "--rnaviral -m 5")

    def test_lowers_a_request_that_does_not_fit(self):
        result = run("-m 64 --rnaviral", available_gib=8)
        self.assertEqual(result.stdout.strip(), "-m 7 --rnaviral")
        self.assertIn("excede", result.stderr)

    def test_keeps_a_request_that_fits(self):
        self.assertEqual(run("--memory=4", available_gib=16).stdout.strip(), "--memory=4")

    def test_cgroup_limit_wins_over_host_memory(self):
        self.assertEqual(run("", available_gib=60, cgroup_gib=4).stdout.strip(), "-m 3")

    def test_refuses_when_less_than_minimum(self):
        result = run("", available_gib=2.5)
        self.assertEqual(result.returncode, 1)
        self.assertIn("Memória insuficiente", result.stderr)
        self.assertIn(".wslconfig", result.stderr)

    def test_unmeasurable_memory_keeps_parameters(self):
        result = run("-m 8")
        self.assertEqual(result.returncode, 0)
        self.assertEqual(result.stdout.strip(), "-m 8")
        self.assertIn("Não foi possível medir", result.stderr)


if __name__ == "__main__":
    unittest.main()
