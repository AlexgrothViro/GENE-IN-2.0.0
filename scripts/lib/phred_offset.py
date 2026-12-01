#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Print the Phred quality offset (33 or 64) of a FASTQ, read from its first records.

SPAdes stops with "Failed to determine offset!" when every quality character is the
same (synthetic data, binned qualities), and the dashboard then fell back to another
assembler. Any character below '@' (64) proves offset 33. Offset 64 is only chosen when
all qualities sit in the Phred+64 range and some go above 'J' (74), the Phred+33 maximum
of current Illumina data; everything else, constant qualities included, is 33.
"""
from __future__ import annotations

import gzip
import sys
from pathlib import Path

RECORDS = 10_000


def offset(path: Path, records: int = RECORDS) -> int:
    opener = gzip.open if path.suffix == ".gz" else open
    lowest, highest = 255, 0
    try:
        with opener(path, "rt", encoding="ascii", errors="replace") as handle:
            for number, line in enumerate(handle):
                if number >= 4 * records:
                    break
                if number % 4 == 3:
                    text = line.rstrip("\r\n")
                    if text:
                        lowest = min(lowest, min(map(ord, text)))
                        highest = max(highest, max(map(ord, text)))
    except (OSError, EOFError):
        return 33
    return 64 if lowest >= 64 and highest > 74 else 33


if __name__ == "__main__":
    print(offset(Path(sys.argv[1])))
