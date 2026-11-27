#!/usr/bin/env python3
"""
Generate bridge_data.ttl for the whole catalogue from movies_data.ttl.

Round 2 (see CHANGELOG_ROUND2.md, 2.3 and 2.7):

* Covers every ``movie:FeatureFilm`` in movies_data.ttl (5,000), not 1,000.
* Uses the same genre rules as the previous generator, translated to the
  English vocabulary the backend queries (``happy``, ``partner``,
  ``family_with_kids``...). With ``--no-genre-aliases`` the output for the
  1,000 previously covered movies is identical to the old bridge_data.ttl
  (verified: 1,000/1,000 on mood, companion, energy, time and isKidFriendly).
* By default it maps the ABox genre names that never matched the rule tables
  (``Sci-Fi`` -> ``Science Fiction``, ``Children`` -> ``Family``,
  ``Musical`` -> ``Music``).
* It no longer copies ``movie:hasTitle`` / ``movie:runtime`` into the bridge.
  The old regex cut titles at the first apostrophe and created a second,
  truncated ``hasTitle`` for 50 movies. Titles and runtimes live only in
  movies_data.ttl.
* Parsing uses rdflib, not regular expressions, and the output is
  deterministic (sorted subjects and values).

``bridge:compatibilityScore`` and the ``*MatchScore`` values are still
written for backward compatibility, but they are static (0.9 when the movie
has at least one value in the dimension, 0.5 otherwise) and the scorer no
longer uses them: the contextual score is computed per query in
``app/core/context_compatibility.py``.

Usage:
    python regenerate_bridge_data.py --movies ../../ontologies/instances/movies_data.ttl \
        --output ../../ontologies/instances/bridge_data.ttl
"""

from __future__ import annotations

import argparse
from collections import Counter
from pathlib import Path

from rdflib import Graph, Namespace, RDF

MOVIE = Namespace("http://www.semanticweb.org/movierecommendation/ontologies/2025/movie-ontology#")

# ---------------------------------------------------------------------------
# Rule tables (identical to the previous generator, values in English).
# Previous Spanish value -> English value used in the graph:
#   feliz->happy, relajado->relaxed, aburrido->bored, emocionado->excited,
#   estresado->stressed, nervioso->nervous, curioso->curious,
#   concentrado->focused, triste->sad, romantico->romantic,
#   nostalgico->nostalgic, aventurero->adventurous; solo->alone,
#   pareja->partner, familia->family, "familia con ninos"->family_with_kids,
#   amigos->friends; alto->high, medio->medium, bajo->low.
# ---------------------------------------------------------------------------

MOOD_TO_TIME = {
    "happy": ["morning", "afternoon"],
    "relaxed": ["morning", "afternoon"],
    "bored": ["morning", "afternoon"],
    "excited": ["afternoon", "evening"],
    "stressed": ["evening", "night"],
    "nervous": ["evening", "night"],
    "curious": ["afternoon", "evening"],
    "focused": ["evening"],
    "sad": ["evening", "night"],
    "romantic": ["evening", "night"],
    "nostalgic": ["afternoon", "evening"],
    "adventurous": ["afternoon", "evening"],
}

COMPANION_TO_TIME = {
    "alone": ["afternoon", "evening", "night"],
    "partner": ["evening", "night"],
    "family": ["morning", "afternoon"],
    "family_with_kids": ["morning", "afternoon"],
    "friends": ["afternoon", "evening"],
}

TIME_ORDER = ["morning", "afternoon", "evening", "night"]

GENRE_TO_MOODS = {
    "Comedy": ["happy", "relaxed", "bored"],
    "Romance": ["romantic", "happy", "excited"],
    "Drama": ["focused", "sad", "curious"],
    "Action": ["excited", "stressed", "adventurous"],
    "Thriller": ["stressed", "excited", "curious"],
    "Horror": ["nervous", "excited", "adventurous"],
    "Science Fiction": ["curious", "focused", "adventurous"],
    "Fantasy": ["adventurous", "curious", "nostalgic"],
    "Animation": ["happy", "nostalgic", "relaxed"],
    "Documentary": ["curious", "focused", "bored"],
    "Crime": ["curious", "stressed", "focused"],
    "Mystery": ["curious", "focused", "excited"],
    "Adventure": ["adventurous", "excited", "happy"],
    "War": ["focused", "stressed", "curious"],
    "History": ["curious", "focused", "nostalgic"],
    "Music": ["happy", "excited", "nostalgic"],
    "Family": ["happy", "relaxed", "nostalgic"],
}

GENRE_TO_COMPANIONS = {
    "Romance": ["partner", "alone"],
    "Comedy": ["friends", "family", "partner"],
    "Horror": ["friends", "partner", "alone"],
    "Action": ["friends", "alone"],
    "Drama": ["alone", "partner"],
    "Animation": ["family", "family_with_kids"],
    "Family": ["family", "family_with_kids"],
    "Documentary": ["alone", "partner"],
    "Science Fiction": ["friends", "alone"],
    "Fantasy": ["friends", "family"],
    "Adventure": ["friends", "family"],
    "Thriller": ["friends", "partner", "alone"],
    "Crime": ["alone", "friends"],
    "Mystery": ["alone", "partner"],
}

GENRE_TO_ENERGY = {
    "Horror": ["high"],
    "Thriller": ["high", "medium"],
    "Romance": ["low", "medium"],
    "Comedy": ["medium"],
    "Action": ["high"],
    "Drama": ["low", "medium"],
    "Documentary": ["low"],
    "Animation": ["medium", "low"],
    "Family": ["medium"],
    "Science Fiction": ["medium", "high"],
    "Fantasy": ["medium", "high"],
    "Adventure": ["high", "medium"],
    "Crime": ["medium"],
    "Mystery": ["medium", "low"],
    "War": ["medium", "high"],
    "Music": ["medium", "high"],
}

# ABox genre names (MovieLens) that never matched the rule tables before
# round 2. Applied only to the mood/companion/energy tables, never to the
# kid-friendly logic (which already uses the ABox names).
GENRE_ALIASES = {
    "Sci-Fi": "Science Fiction",
    "Children": "Family",
    "Musical": "Music",
}

# --- Kid-friendliness (round 2, 2.16) ---------------------------------------
# Rule for young children (variant chosen by the author):
#   * no movie with a Horror, War or Thriller genre is kid-friendly;
#   * certification G -> kid-friendly;
#   * certification PG -> kid-friendly only with Children, Animation or Family;
#   * PG-13, R, NC-17 -> not kid-friendly;
#   * no certification (including "NR", Not Rated) -> requires Children or
#     Family. Animation alone is not enough.
NO_CERTIFICATION = {None, "", "NR"}
KID_REQUIRED_GENRES = {"Children", "Family"}
PG_KID_GENRES = {"Children", "Animation", "Family"}
KID_FORBIDDEN_GENRES = {"Horror", "War", "Thriller"}


def _is_kid_friendly(genres: list[str], certification: str | None) -> bool:
    gs = set(genres)
    if gs & KID_FORBIDDEN_GENRES:
        return False
    if certification in NO_CERTIFICATION:
        return bool(gs & KID_REQUIRED_GENRES)
    if certification == "G":
        return True
    if certification == "PG":
        return bool(gs & PG_KID_GENRES)
    return False


# Pre-round-2 rule, kept only to reproduce the old bridge (--legacy-kid-rule).
def _is_kid_friendly_legacy(genres: list[str], certification: str | None) -> bool:
    """G -> True; PG + Animation/Children -> True; PG-13/R/NC-17 -> False;
    otherwise True if Animation, Children or Family."""
    if certification == "G":
        return True
    if certification == "PG":
        return bool(set(genres) & {"Animation", "Children"})
    if certification in {"R", "NC-17", "PG-13"}:
        return False
    return bool(set(genres) & {"Animation", "Children", "Family"})


def infer_times_of_day(moods: list[str], companions: list[str]) -> list[str]:
    times: set[str] = set()
    for mood in moods:
        times.update(MOOD_TO_TIME.get(mood, []))
    for companion in companions:
        times.update(COMPANION_TO_TIME.get(companion, []))
    if not times:
        times = set(TIME_ORDER)
    return sorted(times, key=TIME_ORDER.index)


def enrich(genres: list[str], certification: str | None, use_aliases: bool = True,
           legacy_kid_rule: bool = False) -> dict:
    """Bridge values for one movie, derived only from its genres and certification."""
    rule_genres = [GENRE_ALIASES.get(g, g) for g in genres] if use_aliases else list(genres)
    moods: set[str] = set()
    companions: set[str] = set()
    energy: set[str] = set()
    for g in rule_genres:
        moods.update(GENRE_TO_MOODS.get(g, []))
        companions.update(GENRE_TO_COMPANIONS.get(g, []))
        energy.update(GENRE_TO_ENERGY.get(g, []))
    moods_l, comps_l, energy_l = sorted(moods), sorted(companions), sorted(energy)
    return {
        "moods": moods_l,
        "companions": comps_l,
        "energy": energy_l,
        "times": infer_times_of_day(moods_l, comps_l),
        "is_kid_friendly": (_is_kid_friendly_legacy if legacy_kid_rule else _is_kid_friendly)(genres, certification),
    }


def load_movies(path: Path) -> dict[str, dict]:
    """{movie_uri: {"genres": [...], "certification": str|None}} for every
    FeatureFilm and ShortFilm (short films are reclassified in round 2, 2.17)."""
    g = Graph()
    g.parse(path, format="turtle")
    movies: dict[str, dict] = {}
    subjects = set(g.subjects(RDF.type, MOVIE.FeatureFilm)) | set(g.subjects(RDF.type, MOVIE.ShortFilm))
    for m in sorted(subjects):
        genres = sorted({str(g.value(genre, MOVIE.genreName)) for genre in g.objects(m, MOVIE.hasMainGenre)
                         if g.value(genre, MOVIE.genreName) is not None})
        cert_uri = g.value(m, MOVIE.hasCertification)
        cert = str(cert_uri).rsplit("certification_", 1)[-1] if cert_uri is not None else None
        movies[str(m)] = {"genres": genres, "certification": cert}
    return movies


def _lit(value: str) -> str:
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'


def to_ttl(uri: str, e: dict) -> str:
    lines = [f"<{uri}> a movie:Movie ;"]
    lines += [f"    bridge:compatibleMood {_lit(v)} ;" for v in e["moods"]]
    lines += [f"    bridge:compatibleCompanion {_lit(v)} ;" for v in e["companions"]]
    lines += [f"    bridge:compatibleEnergyLevel {_lit(v)} ;" for v in e["energy"]]
    lines += [f"    bridge:compatibleTimeOfDay {_lit(v)} ;" for v in e["times"]]
    # Static, legacy scores (not used by the round-2 scorer).
    mood_score = 0.9 if e["moods"] else 0.5
    social_score = 0.9 if e["companions"] else 0.5
    energy_score = 0.9 if e["energy"] else 0.5
    overall = round((mood_score + social_score + energy_score) / 3.0, 2)
    time_score = round(len(e["times"]) / 4.0, 2)
    lines.append(f'    bridge:isKidFriendly {"true" if e["is_kid_friendly"] else "false"} ;')
    lines.append(f'    bridge:compatibilityScore "{overall}"^^xsd:float ;')
    lines.append(f'    bridge:moodMatchScore "{mood_score}"^^xsd:float ;')
    lines.append(f'    bridge:socialMatchScore "{social_score}"^^xsd:float ;')
    lines.append(f'    bridge:energyMatchScore "{energy_score}"^^xsd:float ;')
    lines.append(f'    bridge:timeMatchScore "{time_score}"^^xsd:float .')
    return "\n".join(lines)


HEADER = (
    "@prefix bridge: <http://www.semanticweb.org/movierecommendation/ontologies/2025/bridge-ontology#> .\n"
    "@prefix movie: <http://www.semanticweb.org/movierecommendation/ontologies/2025/movie-ontology#> .\n"
    "@prefix xsd: <http://www.w3.org/2001/XMLSchema#> .\n"
)


def build(movies: dict[str, dict], use_aliases: bool = True, legacy_kid_rule: bool = False) -> tuple[str, dict]:
    blocks: list[str] = []
    stats: Counter = Counter()
    value_counts: Counter = Counter()
    for uri in sorted(movies):
        info = movies[uri]
        e = enrich(info["genres"], info["certification"], use_aliases=use_aliases, legacy_kid_rule=legacy_kid_rule)
        stats["with_certification"] += int(info["certification"] not in (None, "", "NR"))
        stats["kid_friendly_with_certification"] += int(e["is_kid_friendly"] and info["certification"] not in (None, "", "NR"))
        blocks.append(to_ttl(uri, e))
        stats["movies"] += 1
        stats["kid_friendly"] += int(e["is_kid_friendly"])
        for dim in ("moods", "companions", "energy"):
            if not e[dim]:
                stats[f"empty_{dim}"] += 1
        for v in e["companions"]:
            value_counts[f"companion:{v}"] += 1
        for v in e["moods"]:
            value_counts[f"mood:{v}"] += 1
    return HEADER + "\n" + "\n\n".join(blocks) + "\n", {"stats": dict(stats), "values": dict(sorted(value_counts.items()))}


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate bridge_data.ttl for the whole catalogue")
    parser.add_argument("--movies", required=True, help="Path to movies_data.ttl")
    parser.add_argument("--output", required=True, help="Path to output bridge_data.ttl")
    parser.add_argument("--no-genre-aliases", action="store_true",
                        help="Reproduce the pre-round-2 rules (Sci-Fi/Children/Musical unmapped)")
    parser.add_argument("--legacy-kid-rule", action="store_true",
                        help="Use the pre-round-2 isKidFriendly rule (Animation alone was enough)")
    parser.add_argument("--dry-run", action="store_true", help="Print statistics without writing")
    args = parser.parse_args()

    movies = load_movies(Path(args.movies))
    content, report = build(movies, use_aliases=not args.no_genre_aliases, legacy_kid_rule=args.legacy_kid_rule)
    print(f"Movies read (FeatureFilm + ShortFilm): {len(movies)}")
    for k, v in report["stats"].items():
        print(f"  {k}: {v}")
    for k, v in report["values"].items():
        print(f"  {k}: {v}")
    if args.dry_run:
        print("[DRY RUN] no file written")
        return
    Path(args.output).write_text(content, encoding="utf-8", newline="\n")
    print(f"Written: {args.output}")


if __name__ == "__main__":
    main()
