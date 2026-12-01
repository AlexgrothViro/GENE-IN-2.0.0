"""Own source files carry the GPL-3.0-or-later SPDX header.

The exceptions are files whose bytes are pinned by the scientific contract or by
byte-parity tests; their license is the repository LICENSE all the same.
"""
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TAG = "SPDX-License-Identifier: GPL-3.0-or-later"
PINNED = {
    "scripts/evidence/aggregate_hsps.py", "scripts/evidence/build_loci.py",
    "scripts/evidence/build_hsp_evidence.py", "scripts/evidence/competitive_hits.py",
    "bundle/install_wsl.sh", "scripts/lib/common.sh",
}


class SpdxHeaderTests(unittest.TestCase):
    def test_tracked_sources_have_the_header(self):
        try:
            listed = subprocess.run(["git", "-C", str(ROOT), "ls-files", "src", "scripts", "bundle", "dashboard/js"],
                                    capture_output=True, text=True, check=True).stdout.split()
        except (OSError, subprocess.CalledProcessError):
            self.skipTest("not a git checkout")
        missing = [rel for rel in listed
                   if Path(rel).suffix in {".py", ".sh", ".js", ".mjs"} and rel not in PINNED
                   and "/fixtures/" not in rel and "/vendor/" not in rel
                   and (ROOT / rel).is_file()
                   and TAG not in (ROOT / rel).read_text(encoding="utf-8")[:400]]
        self.assertEqual(missing, [])


if __name__ == "__main__":
    unittest.main()
