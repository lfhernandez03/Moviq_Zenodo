#!/usr/bin/env python3
"""Reduce movies_data.ttl to the triples the MOVIQ pipeline and evaluation read.

Used to prepare the public release (see DATA_LICENSES.md): the full graph
produced by the ETL contains TMDb content (synopses, taglines, poster and
backdrop URLs, cast, keywords, companies, budgets...) that is not
redistributed. The reduced graph keeps:

* every movie's rdf:type, hasTitle, hasMainGenre, hasRating, hasVoteCount,
  hasIMDbID, hasTMDbID (MovieLens / links.csv),
* runtime, releaseDate, hasDirector, hasCertification (TMDb facts used by the
  hard constraints, the kid-friendly rule, the narrative fact sheet and the
  faithfulness verifier),
* the genre nodes, the certification nodes, and the type (movie:Director)
  and name of each director.

Usage:
    python reduce_movies_data.py --input movies_data_full.ttl --output movies_data.ttl
"""
from __future__ import annotations

import argparse
from collections import Counter

from rdflib import RDF, Graph, Namespace

MOVIE = Namespace("http://www.semanticweb.org/movierecommendation/ontologies/2025/movie-ontology#")

KEEP_MOVIE_PREDICATES = {
    RDF.type, MOVIE.hasTitle, MOVIE.hasMainGenre, MOVIE.hasRating, MOVIE.hasVoteCount,
    MOVIE.hasIMDbID, MOVIE.hasTMDbID, MOVIE.runtime, MOVIE.releaseDate,
    MOVIE.hasDirector, MOVIE.hasCertification,
}


def reduce_graph(full: Graph) -> Graph:
    movies = set(full.subjects(MOVIE.hasTitle, None))
    directors = set(full.objects(None, MOVIE.hasDirector))
    certifications = set(full.objects(None, MOVIE.hasCertification))
    genres = set(full.objects(None, MOVIE.hasMainGenre))
    out = Graph()
    for prefix, ns in full.namespaces():
        if prefix in ("movie", "moviedata", "genre", "person", "xsd", "rdf", "rdfs", "owl"):
            out.bind(prefix, ns)
    for s, p, o in full:
        if s in movies:
            keep = p in KEEP_MOVIE_PREDICATES
        elif s in directors:
            keep = (p == RDF.type and o == MOVIE.Director) or p == MOVIE.hasName
        else:
            keep = s in certifications or s in genres
        if keep:
            out.add((s, p, o))
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", required=True)
    ap.add_argument("--output", required=True)
    a = ap.parse_args()
    full = Graph()
    full.parse(a.input, format="turtle")
    red = reduce_graph(full)
    red.serialize(a.output, format="turtle", encoding="utf-8")
    kept = Counter(str(p).split("#")[-1] for _, p, _ in red)
    print(f"input {len(full)} triples -> output {len(red)} triples ({len(full) - len(red)} removed)")
    for name, n in sorted(kept.items(), key=lambda x: -x[1]):
        print(f"  {n:>7} {name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
