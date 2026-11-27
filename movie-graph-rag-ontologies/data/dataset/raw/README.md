# MovieLens ml-latest-small (not distributed here)

The MovieLens CSV files are not included in this repository. Download them with:

```bash
cd movie-graph-rag-ontologies/data/scripts/etl
python download_movielens.py            # downloads ml-latest-small.zip, checks SHA-256, writes the CSVs and README.txt here
python download_movielens.py --zip PATH # use a zip you downloaded yourself
```

The script stops if any checksum differs (GroupLens may update the "latest" datasets).
Expected SHA-256 after normalising line endings to LF (the zip ships CRLF files):

| File | Rows | SHA-256 (LF) |
|---|---:|---|
| `ratings.csv` | 100,836 | `80da8b3393dae325bbba5a31f291a6ba55d8d4f4396de3c456f2c1635b1b70e8` |
| `movies.csv` | 9,742 | `c47b783f23eb304413307e1bb05335e427737da20ec8d3c0e96335567dd5f3dc` |
| `links.csv` | 9,742 | `028a4a1d17751ca9276e0e0718cfc22356350f224a996e1ec348c23274b9209d` |

MovieLens is distributed by GroupLens under its own usage license (research use, no commercial use,
acknowledgement required). Cite: F. Maxwell Harper and Joseph A. Konstan. 2015. The MovieLens Datasets:
History and Context. ACM TiiS 5, 4: 19:1–19:19. https://doi.org/10.1145/2827872
