"""Unit tests for the round-2 changes (CHANGELOG_ROUND2.md, Phase 2).

No Fuseki and no Groq: graph attributes are injected, SPARQL is inspected as text.
"""
from __future__ import annotations

import random

import pytest

from app.core.context_compatibility import context_dimensions, contextual_compatibility
from app.core.conversation_context import infer_children_age_hint, requires_kid_filter
from app.core.graph_attributes import MovieAttributes
from app.core.narrative_verifier import CatalogIndex, FactSheet, display_title, verify_narrative
from app.core.ontology_query_builder import hard_constraint_filters, split_exclusions, translate_companion
from app.core.query_strategy import build_strategy
from app.core import scorer
from app.core.scorer import (
    RatingScaleError,
    _mmr_select,
    _norm_rating,
    _similarity,
    check_rating_scale,
    score_and_select,
)
from app.domain.entities.recommendation_models import Movie, UserContext, UserProfile


@pytest.fixture(autouse=True)
def _no_network(monkeypatch):
    """Keep the scorer away from Fuseki (network metrics / clusters)."""
    monkeypatch.setattr(scorer, "_bulk_fetch_network_scores", lambda uris: None)
    monkeypatch.setattr(scorer, "_bulk_fetch_cluster_ids", lambda uris: None)


def _cold() -> UserProfile:
    return UserProfile.cold_start("u")


def _attrs(uri, genres=(), moods=(), companions=(), energy=(), times=(), rating=None, year=None,
           runtime=None, directors=(), title=None, kid=None):
    return MovieAttributes(
        uri=uri, title=title or uri, n_titles=1, year=year, runtime=runtime, rating=rating,
        genres=tuple(genres), directors=tuple(directors), moods=frozenset(moods),
        companions=frozenset(companions), energy=frozenset(energy), times=frozenset(times),
        has_bridge=True, kid_friendly=kid,
    )


def _row(uri, rating=4.0, genre=None, title=None):
    return {"movie": uri, "title": title or uri, "rating": str(rating), "genreName": genre,
            "compatibilityScore": "0.9"}


# ── 2.1 Children filter ─────────────────────────────────────────────────────

class TestChildrenFilter:
    @pytest.mark.parametrize("query", [
        "An animated movie to watch with young children",
        "Something for my kids",
        "a film for toddlers",
        "movie night with the little ones",
        "something for my baby and me",
        "película para ver con niños pequeños",
    ])
    def test_young_english_and_spanish(self, query):
        assert infer_children_age_hint(query) == "young"

    def test_teen_wins_over_generic_children(self):
        assert infer_children_age_hint("a movie with my teenage kids") == "teen"

    def test_no_children(self):
        assert infer_children_age_hint("A suspense thriller to watch alone late at night") is None
        assert infer_children_age_hint("An adventure movie for the whole family this weekend") is None

    def test_llm_has_children_triggers_hard_filter(self):
        ctx = UserContext(companion="family", has_children=True, children_age_hint=None)
        assert requires_kid_filter(ctx)

    def test_teen_children_no_hard_filter(self):
        ctx = UserContext(companion="family", has_children=True, children_age_hint="teen")
        assert not requires_kid_filter(ctx)

    def test_every_strategy_has_kid_filter(self):
        ctx = UserContext(mood="happy", companion="family", has_children=True, genres=["Animation"])
        attempts = build_strategy(ctx, _cold())
        assert attempts
        for name, sparql in attempts:
            assert "bridge:isKidFriendly true" in sparql, name

    def test_family_with_children_maps_to_family_with_kids(self):
        assert translate_companion("family", True) == "family_with_kids"


# ── 2.2 Rating scale ────────────────────────────────────────────────────────

class TestRatingScale:
    def test_normalisation_is_over_five(self):
        assert _norm_rating(5.0) == pytest.approx(1.0)
        assert _norm_rating(2.5) == pytest.approx(0.5)
        assert _norm_rating(None) == 0.0

    def test_out_of_scale_rating_fails(self):
        with pytest.raises(RatingScaleError):
            check_rating_scale([4.2, 8.4])
        with pytest.raises(RatingScaleError):
            _norm_rating(7.5)

    def test_score_and_select_fails_on_wrong_scale(self):
        rows = [_row("m1", rating=9.0)]
        attrs = {"m1": _attrs("m1", genres=["Drama"], rating=9.0)}
        with pytest.raises(RatingScaleError):
            score_and_select(rows, UserContext(), _cold(), attributes=attrs)


# ── 2.4 Companion "solo" ───────────────────────────────────────────────────

def test_solo_maps_to_alone():
    assert translate_companion("solo") == "alone"
    assert translate_companion("alone") == "alone"


# ── 2.5 year_range ──────────────────────────────────────────────────────────

class TestYearRange:
    def test_filter_clause(self):
        clause = hard_constraint_filters(kid_filter=False, year_range=(1990, 1999), exclusions=[])
        assert "YEAR(?releaseDate) >= 1990" in clause
        assert "YEAR(?releaseDate) <= 1999" in clause
        assert "BOUND(?releaseDate)" in clause

    def test_every_strategy_has_year_filter(self):
        ctx = UserContext(genres=["Drama"], year_range=(1990, 1999))
        attempts = build_strategy(ctx, _cold())
        names = [n for n, _ in attempts]
        assert "genre_filter" in names and "broad" in names
        for name, sparql in attempts:
            assert "YEAR(?releaseDate) >= 1990" in sparql, name

    def test_cold_start_no_signal_also_filtered_and_seeded(self):
        ctx = UserContext(year_range=(2000, 2009))
        a1 = build_strategy(ctx, _cold(), rng=random.Random(7))
        a2 = build_strategy(ctx, _cold(), rng=random.Random(7))
        assert [n for n, _ in a1] == [n for n, _ in a2]
        for name, sparql in a1:
            assert "YEAR(?releaseDate) >= 2000" in sparql, name


# ── 2.13 Exclusions by genre ────────────────────────────────────────────────

class TestExclusions:
    def test_split(self):
        genres, titles = split_exclusions(["Action", "science fiction", "the matrix"])
        assert genres == ["action", "sci-fi"]
        assert titles == ["the matrix"]

    def test_genre_exclusion_clause(self):
        clause = hard_constraint_filters(kid_filter=False, year_range=None, exclusions=["Horror"])
        assert "FILTER NOT EXISTS" in clause and '"horror"' in clause
        assert "CONTAINS(LCASE(STR(?title))" not in clause


# ── 2.6 Query-time contextual compatibility ─────────────────────────────────

class TestContextCompatibility:
    def test_dimensions_only_when_present(self):
        assert context_dimensions(UserContext()) == {}
        dims = context_dimensions(UserContext(mood="happy", companion="family", has_children=True,
                                              energy="high", time_of_day_query="evening",
                                              time_of_day="morning"))
        assert dims == {"mood": "happy", "companion": "family_with_kids", "energy": "high", "time": "evening"}

    def test_server_clock_is_not_a_dimension(self):
        assert "time" not in context_dimensions(UserContext(mood="happy", time_of_day="night"))

    def test_fraction_of_matched_dimensions(self):
        dims = {"mood": "happy", "companion": "partner", "energy": "high"}
        values = {"mood": {"happy", "relaxed"}, "companion": {"friends"}, "energy": {"high"}}
        m = contextual_compatibility(dims, values)
        assert m.score == pytest.approx(2 / 3)
        assert m.matched == ("mood", "energy")
        assert m.present == ("mood", "companion", "energy")

    def test_no_dimensions_is_undefined(self):
        assert contextual_compatibility({}, {"mood": {"happy"}}).score is None

    def test_scorer_uses_query_time_score_not_static(self):
        ctx = UserContext(mood="sad")
        rows = [_row("a", rating=4.0), _row("b", rating=4.0)]
        attrs = {
            "a": _attrs("a", genres=["Drama"], moods=["sad"], rating=4.0, year=2000),
            "b": _attrs("b", genres=["Drama"], moods=["happy"], rating=4.0, year=2000),
        }
        movies = score_and_select(rows, ctx, _cold(), n=2, attributes=attrs)
        by_uri = {m.uri: m for m in movies}
        assert by_uri["a"].context_score == 1.0 and by_uri["b"].context_score == 0.0
        assert by_uri["a"].score_branch == by_uri["b"].score_branch == "C_semantic"
        assert by_uri["a"].score - by_uri["b"].score == pytest.approx(0.25)
        assert movies[0].uri == "a"

    def test_no_context_uses_fallback_branch(self):
        rows = [_row("a")]
        attrs = {"a": _attrs("a", genres=["Drama"], moods=["sad"], rating=4.0)}
        movie = score_and_select(rows, UserContext(genres=["Drama"]), _cold(), attributes=attrs)[0]
        assert movie.context_score is None and movie.score_branch == "D_fallback"


# ── 2.8 MMR with Jaccard over full genre sets ──────────────────────────────

class TestMmrJaccard:
    def test_jaccard(self):
        a = Movie(uri="a", title="a", genres=("Action", "Adventure", "Sci-Fi"))
        b = Movie(uri="b", title="b", genres=("Action", "Thriller"))
        assert _similarity(a, b) == pytest.approx(1 / 4)
        assert _similarity(a, a) == pytest.approx(1.0)
        assert _similarity(Movie(uri="x", title="x"), Movie(uri="y", title="y")) == 0.0

    def test_lambda_changes_selection(self):
        # Three near-identical action movies and one slightly weaker drama.
        def mv(uri, genres):
            return Movie(uri=uri, title=uri, genres=tuple(genres))
        scored = [
            (mv("a1", ["Action", "Thriller"]), 0.80),
            (mv("a2", ["Action", "Thriller"]), 0.79),
            (mv("a3", ["Action", "Thriller"]), 0.78),
            (mv("d1", ["Drama", "Romance"]), 0.70),
        ]
        relevant = [m.uri for m in _mmr_select(scored, 2, lam=1.0)]
        diverse = [m.uri for m in _mmr_select(scored, 2, lam=0.5)]
        assert relevant == ["a1", "a2"]
        assert diverse == ["a1", "d1"]

    def test_dedup_by_uri_independent_of_row_genre(self):
        ctx = UserContext(genres=["Action"])
        rows = [_row("m", genre="Drama"), _row("m", genre="Action")]
        attrs = {"m": _attrs("m", genres=["Action", "Drama"], rating=4.0)}
        movies = score_and_select(rows, ctx, _cold(), attributes=attrs)
        assert len(movies) == 1
        assert movies[0].genres == ("Action", "Drama")
        assert movies[0].score_components["genre_match"] == 1.0


# ── 2.10 Narrative faithfulness verifier ────────────────────────────────────

SHEETS = [
    FactSheet(title="Dark Knight Rises, The", year=2012, runtime=164, directors=("Christopher Nolan",)),
    FactSheet(title="Toy Story", year=1995, runtime=81, directors=("John Lasseter",)),
]
CATALOG = CatalogIndex(
    titles=["Dark Knight Rises, The", "Toy Story", "Toy Story 2", "Inception", "Interstellar", "It", "2012"],
    directors=["Christopher Nolan", "John Lasseter", "Steven Spielberg"],
)


class TestNarrativeVerifier:
    def test_display_title(self):
        assert display_title("Dark Knight Rises, The") == "The Dark Knight Rises"
        assert display_title("Toy Story") == "Toy Story"

    def test_supported_narrative(self):
        text = ("**The Dark Knight Rises** (2012) is a 164-minute film directed by Christopher Nolan. "
                "**Toy Story** came out in 1995 and runs 81 minutes. It is directed by John Lasseter.")
        r = verify_narrative(text, SHEETS, CATALOG)
        assert r.supported, r.unsupported
        assert set(r.titles_mentioned) == {"Dark Knight Rises, The", "Toy Story"}

    def test_title_outside_top5(self):
        r = verify_narrative("If you liked Inception, **Toy Story** is great.", SHEETS, CATALOG)
        assert [c["type"] for c in r.unsupported] == ["title_not_in_top5"]

    def test_title_from_query_is_allowed(self):
        r = verify_narrative("Like Interstellar, **The Dark Knight Rises** is epic.", SHEETS, CATALOG,
                             query="Epic science fiction, something like Interstellar")
        assert r.supported, r.unsupported

    def test_prefix_of_top5_title_not_flagged(self):
        sheets = [FactSheet(title="Toy Story 2", year=1999, runtime=92)]
        r = verify_narrative("**Toy Story 2** is a sequel.", sheets, CATALOG)
        assert r.supported, r.unsupported

    def test_wrong_year_runtime_director(self):
        text = ("**Toy Story** (1997) runs 95 minutes and was directed by Steven Spielberg.")
        r = verify_narrative(text, SHEETS, CATALOG)
        types = sorted(c["type"] for c in r.unsupported)
        assert types == ["director_mismatch", "runtime_mismatch", "year_mismatch"]

    def test_unrecognized_emphasised_title(self):
        r = verify_narrative("**Toy Story** pairs well with **The Secret Garden**.", SHEETS, CATALOG)
        assert [c["type"] for c in r.unsupported] == ["unrecognized_title"]

    def test_query_numbers_and_decades_allowed(self):
        text = "Both are under 90 minutes? No: **Toy Story** runs 81 minutes, a 1990s classic."
        r = verify_narrative(text, SHEETS, CATALOG, allowed_numbers=[90])
        assert r.supported, r.unsupported

    def test_hours_tolerance(self):
        # 164 min vs "2.5 hours" = 150 min: within the 15-minute tolerance
        r = verify_narrative("**The Dark Knight Rises** lasts over 2.5 hours.", SHEETS, CATALOG)
        assert r.supported, r.unsupported
        # 164 min vs "3 hours" = 180 min: 16 minutes off, flagged
        r = verify_narrative("**The Dark Knight Rises** lasts 3 hours.", SHEETS, CATALOG)
        assert [c["type"] for c in r.unsupported] == ["runtime_mismatch"]
        r = verify_narrative("**Toy Story** lasts 2 hours.", SHEETS, CATALOG)
        assert [c["type"] for c in r.unsupported] == ["runtime_mismatch"]

    def test_common_words_that_are_titles_are_not_flagged(self):
        # Regression from the phase-2 smoke run: "Kids", "Together (Tillsammans)",
        # "Focus", "Life", "Storytelling" and "The Core" are catalogue titles.
        catalog = CatalogIndex(titles=["Kids", "Together (Tillsammans)", "Focus", "Life", "Storytelling",
                                       "Core, The", "Toy Story"], directors=[])
        text = ("Together these films appeal to kids' curiosity. Its focus on real-life storytelling "
                "matches the core request. **Toy Story** is fun.")
        r = verify_narrative(text, SHEETS, catalog)
        assert r.supported, r.unsupported

    def test_single_word_title_flagged_when_emphasised(self):
        catalog = CatalogIndex(titles=["Kids", "Toy Story"], directors=[])
        r = verify_narrative("**Toy Story** and **Kids** are both good.", SHEETS, catalog)
        assert [c["type"] for c in r.unsupported] == ["title_not_in_top5"]

    def test_multiword_title_needs_title_case(self):
        catalog = CatalogIndex(titles=["Core, The", "Toy Story"], directors=[])
        assert verify_narrative("**Toy Story** is the core of it.", SHEETS, catalog).supported
        assert not verify_narrative("**Toy Story** is better than The Core.", SHEETS, catalog).supported

    def test_non_breaking_hyphen_in_title_and_runtime(self):
        sheets = [FactSheet(title="BURN-E", year=2008, runtime=10)]
        text = "**BURN‑E** (2008) is a 10‑minute short."
        r = verify_narrative(text, sheets, CatalogIndex(titles=["BURN-E"], directors=[]))
        assert r.supported, r.unsupported
        assert r.titles_mentioned == ["BURN-E"]
        r = verify_narrative("**BURN‑E** is a 12‑minute short.", sheets, None)
        assert [c["type"] for c in r.unsupported] == ["runtime_mismatch"]

    def test_single_word_title_inside_person_name_not_flagged(self):
        # Regression from the Phase-6 run: "Michael", "Tommy" and "Hitchcock" are
        # catalogue titles but appeared as parts of director names.
        sheets = [FactSheet(title="Dead Snow", year=2009, directors=("Tommy Wirkola",)),
                  FactSheet(title="To Catch a Thief", year=1955, runtime=106, directors=("Alfred Hitchcock",))]
        catalog = CatalogIndex(titles=["Dead Snow", "To Catch a Thief", "Michael", "Tommy", "Hitchcock"],
                               directors=["Tommy Wirkola", "Alfred Hitchcock"])
        text = ("**Dead Snow** (2009), directed by Tommy Wirkola, is wild. "
                "**To Catch a Thief** is a 1955 Alfred Hitchcock classic that runs 106 minutes.")
        r = verify_narrative(text, sheets, catalog)
        assert r.supported, r.unsupported
        # A real mid-sentence title mention is still caught
        r = verify_narrative("If you liked Hitchcock, try **Dead Snow**.", sheets, catalog)
        assert [c["type"] for c in r.unsupported] == ["title_not_in_top5"]

    def test_abbreviation_in_title_does_not_split_sentence(self):
        # Regression from smoke v2: "**Fantastic Mr. Fox** (2009), directed by Wes Anderson"
        sheets = [FactSheet(title="Spirited Away", year=2001, directors=("Hayao Miyazaki",)),
                  FactSheet(title="Fantastic Mr. Fox", year=2009, directors=("Wes Anderson",))]
        catalog = CatalogIndex(titles=["Spirited Away", "Fantastic Mr. Fox"],
                               directors=["Hayao Miyazaki", "Wes Anderson"])
        text = ("**Spirited Away** (2001) is by Hayao Miyazaki. "
                "**Fantastic Mr. Fox** (2009), directed by Wes Anderson, is witty.")
        r = verify_narrative(text, sheets, catalog)
        assert r.supported, r.unsupported
        assert r.n_sentences == 2

    def test_pronoun_scope_uses_previous_sentence(self):
        text = "**Toy Story** is a classic. It was released in 1995."
        assert verify_narrative(text, SHEETS, CATALOG).supported
        text = "**Toy Story** is a classic. It was released in 2012."
        assert not verify_narrative(text, SHEETS, CATALOG).supported


# ── 2.16 isKidFriendly rule (bridge generator) ─────────────────────────────

def _bridge_module():
    import importlib.util
    from pathlib import Path
    path = (Path(__file__).resolve().parents[2] / "movie-graph-rag-ontologies" / "data" / "scripts"
            / "rdf" / "regenerate_bridge_data.py")
    spec = importlib.util.spec_from_file_location("regenerate_bridge_data", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class TestKidFriendlyRule:
    @pytest.mark.parametrize("genres,cert,expected", [
        (["Animation", "Children"], "G", True),
        (["Drama"], "G", True),
        (["Animation", "Comedy"], "PG", True),
        (["Action", "Adventure"], "PG", False),          # Raiders of the Lost Ark
        (["Comedy", "Horror"], "PG", False),             # Gremlins
        (["Children", "Comedy"], "PG-13", False),
        (["Animation", "Drama", "War"], "NR", False),    # Grave of the Fireflies
        (["Action", "Animation", "Drama", "Fantasy", "Sci-Fi"], "NR", False),  # End of Evangelion
        (["Animation", "Comedy"], None, False),          # Animation alone is not enough
        (["Children", "Comedy"], None, True),
        (["Children", "Thriller"], None, False),
        (["Animation", "Horror"], "G", False),           # forbidden genre wins
    ])
    def test_rule(self, genres, cert, expected):
        assert _bridge_module()._is_kid_friendly(genres, cert) is expected


# ── 2.17 Short films only on explicit request ──────────────────────────────

class TestShortFilms:
    def test_default_feature_films_only(self):
        for _, sparql in build_strategy(UserContext(mood="happy", genres=["Comedy"], raw_query="something short and fun"), _cold()):
            assert "movie:ShortFilm" not in sparql
            assert "?movie rdf:type movie:FeatureFilm" in sparql

    @pytest.mark.parametrize("ctx", [
        UserContext(mood="happy", raw_query="some animated short films for tonight"),
        UserContext(mood="happy", raw_query="Pixar shorts"),
        UserContext(mood="happy", raw_query="algo para ver", runtime_max=30),
    ])
    def test_explicit_request_includes_shorts(self, ctx):
        from app.core.conversation_context import wants_short_films
        assert wants_short_films(ctx)
        for name, sparql in build_strategy(ctx, _cold()):
            assert "VALUES ?_mtype { movie:FeatureFilm movie:ShortFilm }" in sparql, name
            assert "?movie rdf:type ?_mtype" in sparql, name


# ── 2.18 Runtime is a hard constraint everywhere ────────────────────────────

class TestRuntimeHard:
    def test_every_strategy_has_runtime_filter(self):
        ctx = UserContext(mood="happy", companion="friends", genres=["Comedy"], runtime_max=90)
        attempts = build_strategy(ctx, _cold())
        names = [n for n, _ in attempts]
        for required in ("ontology_full", "ontology_mood_companion", "ontology_mood_only",
                         "ontology_companion_only", "genre_filter", "centrality_ranking", "broad"):
            assert required in names
        for name, sparql in attempts:
            assert "FILTER(BOUND(?runtime) && ?runtime <= 90)" in sparql, name

    def test_cold_start_no_signal_has_runtime_filter(self):
        for name, sparql in build_strategy(UserContext(runtime_max=100), _cold(), rng=random.Random(1)):
            assert "?runtime <= 100" in sparql, name


# ── 2.19 Bayesian rating ────────────────────────────────────────────────────

class TestBayesianRating:
    def test_prior_and_formula(self):
        from app.core.graph_attributes import bayesian_rating, compute_rating_prior
        prior = compute_rating_prior([(4.0, 2), (3.0, 8), (5.0, 10)])
        assert prior.C == pytest.approx((8 + 24 + 50) / 20)
        assert prior.m == 8.0
        assert bayesian_rating(5.0, 2, prior) == pytest.approx((2 * 5.0 + 8 * prior.C) / 10)
        assert bayesian_rating(5.0, None, prior) == 5.0

    def test_few_votes_are_shrunk_in_ranking(self):
        from app.core.graph_attributes import RatingPrior
        prior = RatingPrior(C=3.5, m=8.0, n_movies=2, n_ratings=0)
        rows = [_row("short", rating=4.6), _row("classic", rating=4.3)]
        attrs = {
            "short": MovieAttributes(uri="short", genres=("Drama",), rating=4.6, vote_count=3, has_bridge=True),
            "classic": MovieAttributes(uri="classic", genres=("Drama",), rating=4.3, vote_count=300, has_bridge=True),
        }
        movies = score_and_select(rows, UserContext(genres=["Drama"]), _cold(), n=2, attributes=attrs, prior=prior)
        assert [m.uri for m in movies] == ["classic", "short"]
        short = next(m for m in movies if m.uri == "short")
        assert short.rating_bayes == pytest.approx((3 * 4.6 + 8 * 3.5) / 11)
        assert short.score_components["rating"] == pytest.approx(short.rating_bayes / 5)
        assert short.score_components["rating_raw"] == pytest.approx(4.6 / 5)


# ── C(m,q) pool statistics ──────────────────────────────────────────────────

def test_context_pool_stats():
    from app.core.scorer import context_pool_stats, score_candidates
    ctx = UserContext(mood="sad", companion="alone")
    rows = [_row("a"), _row("b"), _row("c")]
    attrs = {
        "a": _attrs("a", moods=["sad"], companions=["alone"], rating=4.0),
        "b": _attrs("b", moods=["sad"], companions=["friends"], rating=4.0),
        "c": _attrs("c", moods=["happy"], companions=["friends"], rating=4.0),
    }
    stats = context_pool_stats(score_candidates(rows, ctx, _cold(), attributes=attrs))
    assert stats["pool_size"] == 3
    assert stats["dimensions_present"] == ["mood", "companion"]
    assert stats["n_c_below_1"] == 2 and stats["n_c_zero"] == 1
    assert stats["unmatched_by_dimension"] == {"companion": 2, "mood": 1}


# ── 2.24 Mood vocabulary: extractor enum -> bridge:compatibleMood ───────────

BRIDGE_MOODS = {"adventurous", "bored", "curious", "excited", "focused", "happy", "nervous", "nostalgic",
                "relaxed", "romantic", "sad", "stressed"}


@pytest.mark.parametrize("extracted,expected", [
    ("relaxed", "relaxed"), ("excited", "excited"), ("sad", "sad"), ("happy", "happy"),
    ("neutral", None), ("stressed", "stressed"), ("anxious", "nervous"), ("bored", "bored"),
    ("curious", "curious"), ("romantic", "romantic"), ("nostalgic", "nostalgic"),
    ("adventurous", "adventurous"), ("nervous", "nervous"),
])
def test_mood_enum_maps_to_bridge_vocabulary(extracted, expected):
    from app.core.ontology_query_builder import translate_mood
    assert translate_mood(extracted) == expected
    assert expected is None or expected in BRIDGE_MOODS


def test_every_mood_map_target_exists_in_bridge():
    from app.core.ontology_query_builder import MOOD_MAP
    assert {v for v in MOOD_MAP.values() if v is not None} <= BRIDGE_MOODS
    # and the bridge generator only emits these values
    mod = _bridge_module()
    assert {m for ms in mod.GENRE_TO_MOODS.values() for m in ms} == BRIDGE_MOODS


# ── 2.25 Own retries after 429 (SDK retries disabled), every attempt logged ─

class _FakeStatusError(Exception):
    def __init__(self, status, msg="", headers=None):
        super().__init__(msg)
        self.status_code = status
        self.response = type("R", (), {"headers": headers or {}})()


class TestRetries:
    def test_wait_from_message_and_header(self):
        from app.adapters.llm.groq_recommendation_llm_adapter import _retry_wait_seconds
        assert _retry_wait_seconds(_FakeStatusError(429, "Please try again in 60ms.")) == 1.0
        assert _retry_wait_seconds(_FakeStatusError(429, "Please try again in 2.5s.")) == pytest.approx(3.0)
        assert _retry_wait_seconds(_FakeStatusError(429, "try again in 1m5.3s")) == 65.0
        assert _retry_wait_seconds(_FakeStatusError(429, "x", {"retry-after": "7"})) == pytest.approx(7.5)
        assert _retry_wait_seconds(_FakeStatusError(503, "busy")) == pytest.approx(20.5)
        assert _retry_wait_seconds(_FakeStatusError(400, "bad request")) is None
        assert _retry_wait_seconds(ValueError("no status")) is None

    def test_retry_loop_logs_every_attempt(self, monkeypatch):
        import app.adapters.llm.groq_recommendation_llm_adapter as A
        from app.adapters.llm.llm_call_log import record_llm_calls

        attempts = {"n": 0}

        class FakeCompletions:
            def create(self, **kw):
                attempts["n"] += 1
                if attempts["n"] == 1:
                    raise _FakeStatusError(429, "Rate limit. Please try again in 1.2s.")
                msg = type("M", (), {"content": '{"ok": true}'})()
                choice = type("C", (), {"message": msg, "finish_reason": "stop"})()
                return type("Resp", (), {"choices": [choice], "usage": None})()

        class FakeGroq:
            def __init__(self, **kw):
                assert kw.get("max_retries") == 0
                self.chat = type("Chat", (), {"completions": FakeCompletions()})()

        slept = []
        monkeypatch.setattr(A, "Groq", FakeGroq)
        monkeypatch.setattr(A.time, "sleep", lambda s: slept.append(s))
        with record_llm_calls() as rec:
            out = A.GroqRecommendationLlmAdapter()._chat("extraction", [], 0.1, 10, json_mode=True)
        assert out == '{"ok": true}'
        assert [(c.attempt, c.ok) for c in rec.calls] == [(1, False), (2, True)]
        assert rec.calls[0].retry_wait_s == pytest.approx(1.7) and slept == [pytest.approx(1.7)]
        assert rec.summary()["rateLimited"] == 1 and rec.summary()["retries"] == 1


# ── 2.11 Judge failure does not approve ─────────────────────────────────────

def test_judge_unparseable_returns_none():
    from app.adapters.llm.explanation_evaluator import parse_judge_score
    assert parse_judge_score("not json") is None
    assert parse_judge_score("") is None
    assert parse_judge_score('{"reason": "x"}') is None
    assert parse_judge_score('{"score": 7}') == pytest.approx(0.7)
