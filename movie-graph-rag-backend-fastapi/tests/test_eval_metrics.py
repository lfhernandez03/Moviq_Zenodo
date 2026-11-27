"""Unit tests for the round-2 evaluation metrics (Phase 4). No Fuseki."""
from __future__ import annotations

import math

import pytest

from app.core.eval_metrics import (
    ConstraintSpec,
    PopularityTable,
    ProjectedGraph,
    catalog_coverage,
    constraint_compliance,
    ild_jaccard,
    jaccard_distance,
    narrative_fidelity,
)
from app.core.graph_attributes import MovieAttributes
from app.core.metrics import compute_onto_recall, semantic_pool
from app.domain.entities.recommendation_models import Movie, UserContext

U = "http://www.semanticweb.org/movierecommendation/data/movie/movie_{}_X"


def test_jaccard_and_ild():
    assert jaccard_distance(["Action", "Thriller"], ["action", "Drama"]) == pytest.approx(1 - 1 / 3)
    assert jaccard_distance([], []) == 0.0
    assert ild_jaccard([["A"], ["A"], ["B"]]) == pytest.approx((0 + 1 + 1) / 3)
    assert ild_jaccard([["A"]]) == 0.0


def test_popularity_novelty(tmp_path):
    csv = tmp_path / "ratings.csv"
    csv.write_text("userId,movieId,rating,timestamp\n1,10,4,0\n2,10,5,0\n3,10,3,0\n4,20,4,0\n",
                   encoding="utf-8")
    p = PopularityTable.from_ratings_csv(csv)
    assert p.n_users == 4
    assert p.popularity(U.format(10)) == pytest.approx(3 / 4)
    assert p.self_information(U.format(20)) == pytest.approx(2.0)
    # unrated movie: pop = 1/(U+1)
    assert p.self_information(U.format(99)) == pytest.approx(math.log2(5))
    assert p.novelty([U.format(10), U.format(20)]) == pytest.approx((-math.log2(0.75) + 2) / 2)
    assert p.novelty([]) is None


def test_catalog_coverage():
    assert catalog_coverage([["a", "b"], ["b", "c"]], 10) == pytest.approx(0.3)


def _a(uri, **kw):
    return MovieAttributes(uri=uri, **kw)


def test_constraint_compliance_split_hard_and_not_hard():
    spec = ConstraintSpec(runtime_max=90, kid_friendly=True, requested_genres=("animation",),
                          year_range=(1990, 1999), excluded_genres=("horror",))
    movies = [
        _a("1", runtime=85, kid_friendly=True, genres=("Animation",), year=1995),
        _a("2", runtime=95, kid_friendly=True, genres=("Children",), year=1995),
        _a("3", runtime=None, kid_friendly=False, genres=("Animation", "Horror"), year=None),
    ]
    r = constraint_compliance(movies, spec, hard_constraints={"runtime_max", "kid_friendly",
                                                              "year_range", "excluded_genres"})
    assert r.per_constraint == pytest.approx({"runtime_max": 1 / 3, "kid_friendly": 2 / 3,
                                              "excluded_genres": 2 / 3, "requested_genre": 2 / 3,
                                              "year_range": 2 / 3})
    assert r.aggregate == pytest.approx(1 / 3)
    assert set(r.hard) == {"runtime_max", "kid_friendly", "year_range", "excluded_genres"}
    assert set(r.not_hard) == {"requested_genre"}


def test_constraint_spec_from_context_normalises_genres():
    ctx = UserContext(genres=["Animation", "Family"], has_children=True, exclusions=["Horror", "titanic"],
                      runtime_max=90, year_range=(1990, 1999))
    spec = ConstraintSpec.from_context(ctx)
    assert spec.requested_genres == ("animation", "children")
    assert spec.kid_friendly and spec.excluded_genres == ("horror",)
    assert spec.present() == ["runtime_max", "kid_friendly", "excluded_genres", "requested_genre", "year_range"]
    assert constraint_compliance([_a("x", genres=("Children",), kid_friendly=True, runtime=80, year=1994)],
                                 spec).aggregate == 1.0


def test_no_constraints_reports_nothing():
    r = constraint_compliance([_a("x")], ConstraintSpec())
    assert r.per_constraint == {} and r.aggregate is None


def test_projected_graph_gds_and_convention():
    edges = [
        ("director", "m1", "d1"), ("director", "m2", "d1"),   # m1-m2: 1 hop
        ("genre", "m2", "g1"), ("genre", "m3", "g1"),         # m1-m3: 2 hops
        ("mood", "m3", "happy"), ("mood", "m4", "happy"),     # m1-m4: 3 hops
        ("genre", "m5", "g9"), ("genre", "m6", "g9"),
        ("genre", "m6", "g8"), ("genre", "m7", "g8"),         # m5 island
    ]
    g = ProjectedGraph(edges)
    assert g.hops("m1", "m2") == 1 and g.hops("m1", "m3") == 2 and g.hops("m1", "m4") == 3
    assert g.hops("m1", "m5") is None            # no path: by convention
    r = g.gds(["m1", "m2", "m5"])
    assert r.n_pairs == 3 and r.n_convention == 2
    assert r.score == pytest.approx((1 / 3 + 1 + 1) / 3)
    assert r.pct_convention == pytest.approx(2 / 3)
    assert g.gds(["m1"]).score == 1.0


def test_projected_graph_hops_beyond_limit_are_convention():
    edges = [("genre", f"m{i}", f"g{i}") for i in range(5)] + [("genre", f"m{i+1}", f"g{i}") for i in range(4)]
    g = ProjectedGraph(edges)                    # chain m0-m1-m2-m3-m4
    assert g.hops("m0", "m3") == 3
    assert g.hops("m0", "m4") is None            # 4 hops > H_max = 3


def test_onto_recall_and_pool():
    cands = [{"movie": "a", "compatibilityScore": "0.9"}, {"movie": "b", "compatibilityScore": "0.9"},
             {"movie": "c", "compatibilityScore": "0"}]
    assert semantic_pool(cands) == {"a", "b"}
    assert compute_onto_recall([Movie(uri="a", title="a")], cands) == pytest.approx(0.5)


def test_narrative_fidelity():
    assert narrative_fidelity([{"supported": True}, {"supported": False}, None]) == 0.5
    assert narrative_fidelity([None]) is None
