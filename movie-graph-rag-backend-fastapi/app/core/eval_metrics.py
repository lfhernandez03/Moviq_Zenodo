"""Round-2 evaluation metrics (CHANGELOG_ROUND2.md, Phase 4).

All definitions are explicit and computed from graph attributes, never from
``bridge:compatibilityScore``:

1. ILD        mean pairwise Jaccard distance over the full ``hasMainGenre`` sets.
2. Novelty    mean self-information −log2 pop(i), pop(i) = fraction of the
              MovieLens users (ml-latest-small, U = 610) who rated i.
3. Coverage   distinct recommended movies over all scenarios / catalogue size.
4. Constraint compliance per explicit constraint and aggregate.
5. GDS        mean shortest-path hops / H_max over pairs in the projected graph
              movie–director, movie–genre, movie–mood (NetworkX), with the
              share of pairs set to H_max by convention (no path).
6. Onto-Recall (unchanged definition, see app/core/metrics.py) + pool size.
7. Narrative fidelity: share of narratives with no unsupported claim.
"""
from __future__ import annotations

import csv
import math
import re
from collections import defaultdict
from dataclasses import asdict, dataclass, field
from itertools import combinations
from pathlib import Path
from typing import Callable, Iterable, Sequence

H_MAX = 3  # hop limit for GDS (unchanged from the thesis)
_MOVIE_ID = re.compile(r"/movie_(\d+)_")


# ---------------------------------------------------------------------------
# 1. ILD
# ---------------------------------------------------------------------------

def jaccard_distance(a: Iterable[str], b: Iterable[str]) -> float:
    """1 − |A∩B|/|A∪B| over lower-cased genre names; 0 if both are empty."""
    sa = {x.strip().lower() for x in a if x}
    sb = {x.strip().lower() for x in b if x}
    union = sa | sb
    if not union:
        return 0.0
    return 1.0 - len(sa & sb) / len(union)


def ild_jaccard(genre_sets: Sequence[Iterable[str]]) -> float:
    """Mean Jaccard distance over the C(n,2) pairs; 0.0 if n < 2."""
    sets = [list(g) for g in genre_sets]
    pairs = list(combinations(range(len(sets)), 2))
    if not pairs:
        return 0.0
    return sum(jaccard_distance(sets[i], sets[j]) for i, j in pairs) / len(pairs)


# ---------------------------------------------------------------------------
# 2. Popularity-based novelty
# ---------------------------------------------------------------------------

def movielens_id(uri: str) -> str | None:
    m = _MOVIE_ID.search(uri or "")
    return m.group(1) if m else None


@dataclass
class PopularityTable:
    """Users per MovieLens movieId and total users U.

    Movies without any rating (none in the catalogue: all 5,000 have >= 2)
    get pop = 1 / (U + 1), i.e. "rated by less than one user" (add-one
    smoothing of the numerator), so their self-information is finite and
    larger than that of any rated movie.
    """
    users_per_movie: dict[str, int]
    n_users: int
    source: str = ""

    @classmethod
    def from_ratings_csv(cls, path: str | Path) -> "PopularityTable":
        users: dict[str, set[str]] = defaultdict(set)
        all_users: set[str] = set()
        with open(path, encoding="utf-8", newline="") as f:
            for row in csv.DictReader(f):
                users[row["movieId"]].add(row["userId"])
                all_users.add(row["userId"])
        return cls({k: len(v) for k, v in users.items()}, len(all_users), str(path))

    def popularity(self, uri: str) -> float:
        mid = movielens_id(uri)
        n = self.users_per_movie.get(mid or "", 0)
        return n / self.n_users if n > 0 else 1.0 / (self.n_users + 1)

    def self_information(self, uri: str) -> float:
        return -math.log2(self.popularity(uri))

    @property
    def max_self_information(self) -> float:
        """−log2(1/U): a movie rated by exactly one user."""
        return math.log2(self.n_users)

    def novelty(self, uris: Sequence[str]) -> float | None:
        """Mean self-information in bits; None for an empty list."""
        if not uris:
            return None
        return sum(self.self_information(u) for u in uris) / len(uris)


# ---------------------------------------------------------------------------
# 3. Aggregate catalogue coverage
# ---------------------------------------------------------------------------

def catalog_coverage(lists: Iterable[Iterable[str]], catalog_size: int) -> float:
    distinct = {u for lst in lists for u in lst if u}
    return len(distinct) / catalog_size if catalog_size else 0.0


# ---------------------------------------------------------------------------
# 4. Explicit-constraint compliance
# ---------------------------------------------------------------------------

_GENRE_ALIASES = {
    "family": "children", "kids": "children", "children's": "children",
    "science fiction": "sci-fi", "sci fi": "sci-fi", "scifi": "sci-fi",
    "music": "musical", "film noir": "film-noir", "noir": "film-noir",
    "animated": "animation", "romantic": "romance", "scary": "horror",
}


def norm_genre(g: str) -> str:
    v = str(g).strip().lower()
    return _GENRE_ALIASES.get(v, v)


CONSTRAINTS = ("runtime_max", "kid_friendly", "excluded_genres", "requested_genre", "year_range")


@dataclass
class ConstraintSpec:
    """Explicit constraints of one query (only those present are evaluated)."""
    runtime_max: int | None = None
    kid_friendly: bool = False
    excluded_genres: tuple[str, ...] = ()
    requested_genres: tuple[str, ...] = ()
    year_range: tuple[int, int] | None = None

    def present(self) -> list[str]:
        out = []
        if self.runtime_max is not None:
            out.append("runtime_max")
        if self.kid_friendly:
            out.append("kid_friendly")
        if self.excluded_genres:
            out.append("excluded_genres")
        if self.requested_genres:
            out.append("requested_genre")
        if self.year_range:
            out.append("year_range")
        return out

    @classmethod
    def from_context(cls, ctx) -> "ConstraintSpec":
        """From a UserContext (extracted by the LLM)."""
        from app.core.conversation_context import requires_kid_filter
        from app.core.ontology_query_builder import split_exclusions

        excluded, _titles = split_exclusions(ctx.exclusions)
        return cls(
            runtime_max=int(ctx.runtime_max) if ctx.runtime_max else None,
            kid_friendly=requires_kid_filter(ctx),
            excluded_genres=tuple(excluded),
            requested_genres=tuple(norm_genre(g) for g in (ctx.genres or [])),
            year_range=tuple(ctx.year_range) if ctx.year_range else None,
        )

    def to_dict(self) -> dict:
        return asdict(self)


def satisfies(attrs, constraint: str, spec: ConstraintSpec) -> bool:
    """Check one constraint against a MovieAttributes. Unknown values fail."""
    genres = {norm_genre(g) for g in (attrs.genres or ())}
    if constraint == "runtime_max":
        return attrs.runtime is not None and attrs.runtime <= spec.runtime_max
    if constraint == "kid_friendly":
        return attrs.kid_friendly is True
    if constraint == "excluded_genres":
        return not (genres & {norm_genre(g) for g in spec.excluded_genres})
    if constraint == "requested_genre":
        return bool(genres & {norm_genre(g) for g in spec.requested_genres})
    if constraint == "year_range":
        lo, hi = spec.year_range
        return attrs.year is not None and lo <= attrs.year <= hi
    raise ValueError(constraint)


@dataclass
class ComplianceResult:
    per_constraint: dict[str, float]          # fraction of recommended movies satisfying it
    aggregate: float | None                   # fraction satisfying ALL present constraints
    hard: dict[str, float] = field(default_factory=dict)      # constraints the system applies as hard filters
    not_hard: dict[str, float] = field(default_factory=dict)  # present constraints it does not filter on
    n_movies: int = 0

    def to_dict(self) -> dict:
        return asdict(self)


def constraint_compliance(attrs_list: Sequence, spec: ConstraintSpec, hard_constraints: Iterable[str] = ()) -> ComplianceResult:
    """Compliance of a recommendation list with the explicit constraints.

    ``hard_constraints`` names the constraints the evaluated system applies as
    hard filters, to report them separately from those it does not apply.
    Constraints not present in the query are not reported.
    """
    present = spec.present()
    n = len(attrs_list)
    if not present or n == 0:
        return ComplianceResult({}, None, n_movies=n)
    per = {c: sum(satisfies(a, c, spec) for a in attrs_list) / n for c in present}
    agg = sum(all(satisfies(a, c, spec) for c in present) for a in attrs_list) / n
    hard_set = set(hard_constraints)
    return ComplianceResult(
        per_constraint=per,
        aggregate=agg,
        hard={c: v for c, v in per.items() if c in hard_set},
        not_hard={c: v for c, v in per.items() if c not in hard_set},
        n_movies=n,
    )


# ---------------------------------------------------------------------------
# 5. Graph Diversity Score on the projected graph
# ---------------------------------------------------------------------------

_PROJECTION_QUERIES = {
    "director": (
        "SELECT ?m ?x WHERE { VALUES ?t { movie:FeatureFilm movie:ShortFilm } ?m a ?t ; movie:hasDirector ?x }"
    ),
    "genre": (
        "SELECT ?m ?x WHERE { VALUES ?t { movie:FeatureFilm movie:ShortFilm } ?m a ?t ; movie:hasMainGenre ?x }"
    ),
    "mood": (
        "SELECT ?m ?x WHERE { VALUES ?t { movie:FeatureFilm movie:ShortFilm } ?m a ?t ; bridge:compatibleMood ?x }"
    ),
}
_PREFIXES = (
    "PREFIX movie: <http://www.semanticweb.org/movierecommendation/ontologies/2025/movie-ontology#>\n"
    "PREFIX bridge: <http://www.semanticweb.org/movierecommendation/ontologies/2025/bridge-ontology#>\n"
)


@dataclass
class GdsResult:
    score: float
    n_pairs: int
    n_convention: int            # pairs without a path within H_MAX (distance set to H_MAX)
    hops: list[int | None]       # per pair, None = by convention
    pct_convention: float

    def to_dict(self) -> dict:
        return asdict(self)


class ProjectedGraph:
    """Bipartite graph movie–{director, genre, mood} built from Fuseki.

    A movie-to-movie hop = 2 edges through a shared director, genre or mood
    value; hops(a, b) = shortest path length / 2. Mood nodes use ALL
    ``bridge:compatibleMood`` values of each movie.
    """

    def __init__(self, edges: Iterable[tuple[str, str, str]]):
        import networkx as nx

        self.g = nx.Graph()
        self.edge_counts: dict[str, int] = defaultdict(int)
        for kind, movie, value in edges:
            self.g.add_edge(("movie", movie), (kind, value))
            self.edge_counts[kind] += 1
        self._cache: dict[tuple[str, str], int | None] = {}

    @classmethod
    def from_fuseki(cls, select: Callable[[str], list[dict]] | None = None) -> "ProjectedGraph":
        if select is None:
            from app.core.fuseki_client import execute_select_query as select
        edges = []
        for kind, q in _PROJECTION_QUERIES.items():
            for row in select(_PREFIXES + q):
                edges.append((kind, row["m"], row["x"]))
        return cls(edges)

    @property
    def n_movies(self) -> int:
        return sum(1 for n in self.g.nodes if n[0] == "movie")

    def hops(self, a: str, b: str, max_hops: int = H_MAX) -> int | None:
        import networkx as nx

        if a == b:
            return 0
        key = (a, b) if a < b else (b, a)
        if key not in self._cache:
            try:
                d = nx.shortest_path_length(self.g, ("movie", a), ("movie", b))
                h = d // 2
                self._cache[key] = h if h <= max_hops else None
            except (nx.NetworkXNoPath, nx.NodeNotFound):
                self._cache[key] = None
        return self._cache[key]

    def gds(self, uris: Sequence[str], max_hops: int = H_MAX) -> GdsResult:
        """GDS = (1/C(n,2)) Σ hops(i,j)/H_max; hops = H_max by convention when
        there is no path within H_max. 1.0 by convention if n < 2."""
        pairs = list(combinations(uris, 2))
        if not pairs:
            return GdsResult(1.0, 0, 0, [], 0.0)
        hop_list = [self.hops(a, b, max_hops) for a, b in pairs]
        conv = sum(1 for h in hop_list if h is None)
        total = sum((h if h is not None else max_hops) / max_hops for h in hop_list)
        return GdsResult(total / len(pairs), len(pairs), conv, hop_list, conv / len(pairs))


# ---------------------------------------------------------------------------
# 7. Narrative fidelity
# ---------------------------------------------------------------------------

def narrative_fidelity(verifications: Iterable[dict | None]) -> float | None:
    """Share of narratives whose verifier found no unsupported claim."""
    vals = [bool(v.get("supported")) for v in verifications if v is not None]
    return sum(vals) / len(vals) if vals else None
