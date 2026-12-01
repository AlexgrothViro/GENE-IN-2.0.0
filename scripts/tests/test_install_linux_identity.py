# SPDX-License-Identifier: GPL-3.0-or-later
"""The global install keeps what genein --version and the citation need."""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


class InstallLinuxIdentityTests(unittest.TestCase):
    def test_copies_commit_and_citation(self):
        script = (ROOT / "install_linux.sh").read_text(encoding="utf-8")
        includes = set(re.findall(r"--include '([^']+)'", script))
        for required in ("/SOURCE_COMMIT", "/CITATION.cff", "/RELEASE.json", "/LICENSE", "/src/***"):
            self.assertIn(required, includes)

    def test_placeholder_is_replaced_by_the_real_commit(self):
        script = (ROOT / "install_linux.sh").read_text(encoding="utf-8")
        self.assertIn('git -c safe.directory="$ROOT" -C "$ROOT" rev-parse HEAD', script)
        self.assertIn('> "$INSTALL_DIR/SOURCE_COMMIT"', script)


if __name__ == "__main__":
    unittest.main()
