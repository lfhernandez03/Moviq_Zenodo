#!/usr/bin/env python3
"""Replace the DEFAULT graph of a Fuseki dataset with the repository files (round 2).

Order (the first request is a PUT, which replaces the default graph; the
following POSTs add to the graph that the PUT has just emptied):

  1. PUT  movie-ontology.ttl      (base TBox)
  2. POST context-ontology.ttl    (base TBox)
  3. POST bridge-ontology.ttl     (bridge TBox)
  4. POST movies_data.ttl         (movie ABox, 5,000 FeatureFilm)
  5. POST bridge_data.ttl         (bridge ABox, 5,000 movies)
  6. POST network_metrics.nt      (Phase-6 network metrics, exported from Fuseki)

Named graphs (``http://users/{id}/history``) are not touched.

After loading, it verifies:
  * default-graph triple count == size of the rdflib union of the six files;
  * FeatureFilm + ShortFilm = 5,000 (ShortFilm iff runtime < 40), 5,000 with bridge data;
  * no movie with more than one movie:hasTitle;
  * movie:hasRating within [0, 5];
  * every releaseDate typed xsd:dateTime.

Usage (from movie-graph-rag-backend-fastapi/):
    python scripts/round2_reload_fuseki.py --fuseki http://localhost:3030 --dataset Cine
    python scripts/round2_reload_fuseki.py --verify-only
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path
from urllib import parse, request

ROOT = Path(__file__).resolve().parents[2] / "movie-graph-rag-ontologies" / "data" / "ontologies"
FILES = [
    ROOT / "base" / "movie-ontology.ttl",
    ROOT / "base" / "context-ontology.ttl",
    ROOT / "bridge" / "bridge-ontology.ttl",
    ROOT / "instances" / "movies_data.ttl",
    ROOT / "instances" / "bridge_data.ttl",
    ROOT / "instances" / "network_metrics.nt",
]
CONTENT_TYPES = {".ttl": "text/turtle; charset=utf-8", ".nt": "application/n-triples; charset=utf-8"}
PREFIXES = (
    "PREFIX movie: <http://www.semanticweb.org/movierecommendation/ontologies/2025/movie-ontology#>\n"
    "PREFIX bridge: <http://www.semanticweb.org/movierecommendation/ontologies/2025/bridge-ontology#>\n"
    "PREFIX xsd: <http://www.w3.org/2001/XMLSchema#>\n"
)

CHECKS = {
    "default_graph_triples": "SELECT (COUNT(*) AS ?n) WHERE { ?s ?p ?o }",
    "feature_films": "SELECT (COUNT(DISTINCT ?m) AS ?n) WHERE { ?m a movie:FeatureFilm }",
    "short_films": "SELECT (COUNT(DISTINCT ?m) AS ?n) WHERE { ?m a movie:ShortFilm }",
    "feature_films_with_runtime_lt_40": (
        "SELECT (COUNT(DISTINCT ?m) AS ?n) WHERE { ?m a movie:FeatureFilm ; movie:runtime ?r FILTER(?r < 40) }"
    ),
    "short_films_with_runtime_ge_40": (
        "SELECT (COUNT(DISTINCT ?m) AS ?n) WHERE { ?m a movie:ShortFilm ; movie:runtime ?r FILTER(?r >= 40) }"
    ),
    "kid_friendly_with_certification": (
        "SELECT (COUNT(DISTINCT ?m) AS ?n) WHERE { ?m bridge:isKidFriendly true ; movie:hasCertification ?c "
        "FILTER(!STRENDS(STR(?c), \"certification_NR\")) }"
    ),
    "movies_with_bridge": "SELECT (COUNT(DISTINCT ?m) AS ?n) WHERE { ?m bridge:compatibilityScore ?c }",
    "movies_with_more_than_one_title": (
        "SELECT (COUNT(*) AS ?n) WHERE { SELECT ?m WHERE { ?m movie:hasTitle ?t } GROUP BY ?m HAVING (COUNT(?t) > 1) }"
    ),
    "hasTitle_total": "SELECT (COUNT(*) AS ?n) WHERE { ?m movie:hasTitle ?t }",
    "rating_min": "SELECT (MIN(?r) AS ?n) WHERE { ?m movie:hasRating ?r }",
    "rating_max": "SELECT (MAX(?r) AS ?n) WHERE { ?m movie:hasRating ?r }",
    "releaseDate_not_dateTime": (
        "SELECT (COUNT(*) AS ?n) WHERE { ?m movie:releaseDate ?d FILTER(DATATYPE(?d) != xsd:dateTime) }"
    ),
    "releaseDate_total": "SELECT (COUNT(*) AS ?n) WHERE { ?m movie:releaseDate ?d }",
    "kid_friendly_true": "SELECT (COUNT(DISTINCT ?m) AS ?n) WHERE { ?m bridge:isKidFriendly true }",
    "bridge_predicate_triples": (
        "SELECT (COUNT(*) AS ?n) WHERE { ?s ?p ?o FILTER(STRSTARTS(STR(?p), "
        "\"http://www.semanticweb.org/movierecommendation/ontologies/2025/bridge-ontology#\")) }"
    ),
    "named_graphs": "SELECT (COUNT(DISTINCT ?g) AS ?n) WHERE { GRAPH ?g { ?s ?p ?o } }",
}


def _auth_headers() -> dict[str, str]:
    """Basic auth from FUSEKI_ADMIN_USER / FUSEKI_ADMIN_PASSWORD (writes need it in fuseki-dev)."""
    import base64
    import os

    user = os.environ.get("FUSEKI_ADMIN_USER", "")
    password = os.environ.get("FUSEKI_ADMIN_PASSWORD", "")
    if not user:
        return {}
    token = base64.b64encode(f"{user}:{password}".encode()).decode("ascii")
    return {"Authorization": f"Basic {token}"}


def _send(url: str, method: str, path: Path) -> None:
    data = path.read_bytes()
    req = request.Request(url, data=data, method=method,
                          headers={"Content-Type": CONTENT_TYPES[path.suffix], **_auth_headers()})
    t0 = time.time()
    with request.urlopen(req, timeout=1800) as resp:
        body = resp.read().decode("utf-8", "replace")
    print(f"  {method:<4} {path.name:<22} HTTP {resp.status} in {time.time() - t0:.1f}s {body.strip()[:160]}")


def select_value(endpoint: str, sparql: str) -> str:
    payload = parse.urlencode({"query": PREFIXES + sparql}).encode()
    req = request.Request(endpoint, data=payload, method="POST",
                          headers={"Accept": "application/sparql-results+json",
                                   "Content-Type": "application/x-www-form-urlencoded"})
    with request.urlopen(req, timeout=600) as resp:
        rows = json.loads(resp.read())["results"]["bindings"]
    return rows[0]["n"]["value"] if rows and "n" in rows[0] else ""


def expected_union_size() -> int:
    from rdflib import Graph

    g = Graph()
    for f in FILES:
        g.parse(f, format="nt" if f.suffix == ".nt" else "turtle")
    return len(g)


def verify(fuseki: str, dataset: str, expected: int | None) -> dict:
    endpoint = f"{fuseki.rstrip('/')}/{dataset}/query"
    results = {name: select_value(endpoint, q) for name, q in CHECKS.items()}
    results["expected_union_triples"] = expected
    failures = []
    if expected is not None and int(results["default_graph_triples"]) != expected:
        failures.append("default graph size != union of files")
    if int(results["feature_films"]) + int(results["short_films"]) != 5000:
        failures.append("FeatureFilm + ShortFilm != 5000")
    if int(results["short_films_with_runtime_ge_40"]) != 0 or int(results["feature_films_with_runtime_lt_40"]) != 0:
        failures.append("short-film reclassification inconsistent with runtime < 40")
    if int(results["movies_with_bridge"]) != 5000:
        failures.append("movies_with_bridge != 5000")
    if int(results["movies_with_more_than_one_title"]) != 0:
        failures.append("some movie has more than one hasTitle")
    if not (0.0 <= float(results["rating_min"]) and float(results["rating_max"]) <= 5.0):
        failures.append("hasRating outside [0, 5]")
    if int(results["releaseDate_not_dateTime"]) != 0:
        failures.append("releaseDate not typed xsd:dateTime")
    results["failures"] = failures
    return results


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--fuseki", default="http://localhost:3030")
    ap.add_argument("--dataset", default="Cine")
    ap.add_argument("--verify-only", action="store_true")
    ap.add_argument("--no-expected", action="store_true", help="skip the rdflib union count")
    ap.add_argument("--report", help="write the verification JSON here")
    args = ap.parse_args()

    for f in FILES:
        if not f.exists():
            print(f"missing file: {f}", file=sys.stderr)
            return 2

    if not args.verify_only:
        gsp = f"{args.fuseki.rstrip('/')}/{args.dataset}/data?default"
        print(f"Loading into {gsp}")
        _send(gsp, "PUT", FILES[0])
        for f in FILES[1:]:
            _send(gsp, "POST", f)

    expected = None if args.no_expected else expected_union_size()
    results = verify(args.fuseki, args.dataset, expected)
    print(json.dumps(results, indent=2))
    if args.report:
        Path(args.report).write_text(json.dumps(results, indent=2), encoding="utf-8")
    return 1 if results["failures"] else 0


if __name__ == "__main__":
    sys.exit(main())
