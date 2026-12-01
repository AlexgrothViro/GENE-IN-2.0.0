# SPDX-License-Identifier: GPL-3.0-or-later
"""BLAST -db values and FASTA references cannot carry extra arguments or garbage."""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "evidence"))
from common import blast_db_arg, read_fasta  # noqa: E402


class CommonSecurityTests(unittest.TestCase):
    def test_blast_db_arg_rejects_option_like_and_quoted_values(self):
        for value in ("-malicioso", '/tmp/foo bar"/tmp/evil', "/tmp/a'b", "/tmp/a\nb", "/tmp/a\x00b"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                blast_db_arg(value)
        self.assertEqual(blast_db_arg("/tmp/panel"), "/tmp/panel")
        self.assertEqual(blast_db_arg("/tmp/with space/panel"), '"/tmp/with space/panel"')

    def test_read_fasta_rejects_non_nucleotide_and_unprintable_identifiers(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "ref.fa"
            path.write_text(">ok description\nACGTN\n", encoding="utf-8")
            self.assertEqual(read_fasta(path), {"ok": "ACGTN"})
            for content in (">bad\nACGT<script>\n", ">bad\x07id\nACGT\n", ">\nACGT\n", "ACGT\n"):
                path.write_text(content, encoding="utf-8")
                with self.subTest(content=content), self.assertRaises(ValueError):
                    read_fasta(path)


if __name__ == "__main__":
    unittest.main()
