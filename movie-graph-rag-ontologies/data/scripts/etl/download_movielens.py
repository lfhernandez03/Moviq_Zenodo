#!/usr/bin/env python3
"""Download MovieLens ml-latest-small and place the CSVs the ETL uses in data/dataset/raw/.

The MovieLens files are not stored in the repository (DATA_LICENSES.md); this
script fetches the official archive and checks that the files are the ones
used to build the graph and to compute the evaluation metrics: SHA-256 after
normalising line endings to LF (below). The zip ships the CSVs with CRLF line
endings; their SHA-256 as distributed (CRLF) are listed in DATA_LICENSES.md.
Checked against the official zip on 2026-11-27. GroupLens states that the
"latest" datasets may change over time; if a checksum differs, the script stops.

Usage (from movie-graph-rag-ontologies/data/scripts/etl):
    python download_movielens.py [--dest ../../dataset/raw] [--force]

TLS certificates are always verified. If the GroupLens certificate is not
trusted by the local machine, download the zip manually from
https://grouplens.org/datasets/movielens/latest/ and pass --zip PATH.
"""
from __future__ import annotations

import argparse
import hashlib
import io
import sys
import urllib.request
import zipfile
from pathlib import Path

URL = "https://files.grouplens.org/datasets/movielens/ml-latest-small.zip"
EXPECTED = {
    # file: (sha256 with LF line endings, data rows) — the versions used in round 2
    # (ml-latest-small, generated 2018-09-26).
    "ratings.csv": ("80da8b3393dae325bbba5a31f291a6ba55d8d4f4396de3c456f2c1635b1b70e8", 100836),
    "movies.csv": ("c47b783f23eb304413307e1bb05335e427737da20ec8d3c0e96335567dd5f3dc", 9742),
    "links.csv": ("028a4a1d17751ca9276e0e0718cfc22356350f224a996e1ec348c23274b9209d", 9742),
}


def sha256(data: bytes) -> str:
    """SHA-256 after normalising CRLF to LF (git on Windows may check files out with CRLF)."""
    return hashlib.sha256(data.replace(b"\r\n", b"\n")).hexdigest()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dest", default=str(Path(__file__).resolve().parents[2] / "dataset" / "raw"))
    ap.add_argument("--zip", help="use a manually downloaded ml-latest-small.zip instead of downloading")
    ap.add_argument("--force", action="store_true", help="overwrite existing files")
    args = ap.parse_args()
    dest = Path(args.dest)
    dest.mkdir(parents=True, exist_ok=True)

    if args.zip:
        blob = Path(args.zip).read_bytes()
    else:
        with urllib.request.urlopen(URL, timeout=120) as resp:  # certificate verification is on
            blob = resp.read()
    with zipfile.ZipFile(io.BytesIO(blob)) as zf:
        for name, (digest, rows) in EXPECTED.items():
            member = f"ml-latest-small/{name}"
            data = zf.read(member)
            got = sha256(data)
            n = data.count(b"\n") - 1
            if got != digest:
                print(f"ERROR {name}: sha256 {got} != expected {digest} ({n} rows, expected {rows}). "
                      "GroupLens may have changed the 'latest' dataset; results would not be reproducible.",
                      file=sys.stderr)
                return 1
            target = dest / name
            if target.exists() and not args.force:
                if sha256(target.read_bytes()) == digest:
                    print(f"{name}: already present and identical")
                    continue
                print(f"{name}: exists with different content; use --force to overwrite", file=sys.stderr)
                return 1
            target.write_bytes(data)
            print(f"{name}: written ({n} rows, sha256 ok)")
        readme = zf.read("ml-latest-small/README.txt")
        (dest / "README.txt").write_bytes(readme)
        print("README.txt (licence and citation terms) written")
    return 0


if __name__ == "__main__":
    sys.exit(main())
