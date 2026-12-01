# SPDX-License-Identifier: GPL-3.0-or-later
"""The Phred offset passed to SPAdes comes from the reads, constant qualities included."""
import gzip
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lib"))
from phred_offset import offset  # noqa: E402


def fastq(path, quality):
    with (gzip.open(path, "wt") if path.suffix == ".gz" else open(path, "w")) as handle:
        for i in range(20):
            handle.write(f"@r{i}\n{'A' * len(quality)}\n+\n{quality}\n")
    return path


class PhredOffsetTests(unittest.TestCase):
    def test_cases(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.assertEqual(offset(fastq(root / "const.fq.gz", "IIII")), 33)        # SPAdes cannot decide this one
            self.assertEqual(offset(fastq(root / "illumina.fq", "#,:FFFFF")), 33)
            self.assertEqual(offset(fastq(root / "old64.fq", "hhhh@@BB")), 64)
            self.assertEqual(offset(root / "missing.fq"), 33)


if __name__ == "__main__":
    unittest.main()
