"""Automatic faithfulness check of the Stage-5 narrative (CHANGELOG_ROUND2.md, 2.10).

Given the narrative, the fact sheets of the top-5 movies (graph attributes)
and an index of the catalogue, it returns the list of claims that are NOT
supported by the graph:

* ``title_not_in_top5``   a catalogue title is mentioned but is not in the
                          top-5 (and is not quoted from the user's query);
* ``unrecognized_title``  an emphasised span (**bold**, *italic*, "quoted")
                          that looks like a title is neither a top-5 title nor
                          in the user's query;
* ``year_mismatch``       a 4-digit year that is not the release year of the
                          movie(s) the sentence talks about;
* ``runtime_mismatch``    a duration ("102 minutes", "2 hours") that is not the
                          runtime of the movie(s) the sentence talks about;
* ``director_mismatch``   a catalogue director, or a name after "directed by",
                          who is not a director of the movie(s) in scope.

Scope of a fact: the top-5 movies mentioned in the same sentence; if none,
those of the previous sentence (pronoun reference); if none either, any
top-5 movie. Numbers stated in the user's query (e.g. "under 90 minutes",
"from the 90s") are allowed.

Known limits (documented for the article): numbers written in words
("two hours") and paraphrased plot claims are not checked; plot fidelity is
enforced by the prompt (only the given synopsis may be used), not verified.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from typing import Callable, Iterable

# Hours-only statements ("2 hours") are accepted within this tolerance.
HOURS_TOLERANCE_MIN = 15
MIN_CATALOG_TITLE_LEN = 4  # shorter catalogue titles ("It", "Up", "Her") are too ambiguous


# ---------------------------------------------------------------------------
# Title helpers
# ---------------------------------------------------------------------------

_ARTICLE_SUFFIX = re.compile(r"^(?P<body>.+?), (?P<art>The|A|An|Les|La|Le|L'|El|Il|Die|Der|Das)(?P<rest>(?: \(.*\))?)$")
_PAREN = re.compile(r"\s*\([^)]*\)")


def display_title(title: str) -> str:
    """MovieLens "Dark Knight Rises, The" -> "The Dark Knight Rises"."""
    if not title:
        return title
    t = title.strip()
    m = _ARTICLE_SUFFIX.match(t)
    if m:
        art = m.group("art")
        sep = "" if art.endswith("'") else " "
        t = f"{art}{sep}{m.group('body')}{m.group('rest')}"
    return t


_DASHES = re.compile("[‐‑‒–—―−·]")


def _clean(text: str) -> str:
    """Unicode clean-up that PRESERVES case: NFKC, straight quotes, ASCII hyphens.

    LLMs often write non-breaking hyphens (U+2011, "BURN‑E", "10‑minute").
    """
    text = unicodedata.normalize("NFKC", text).replace("­", "")
    text = text.replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"')
    text = _DASHES.sub("-", text)
    return re.sub(r"[ \t ]+", " ", text)


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", _clean(text)).strip().lower()


def title_forms(title: str) -> set[str]:
    """Case-preserving forms under which a title may appear in free text."""
    out: set[str] = set()
    for t in {title, display_title(title)}:
        if not t:
            continue
        out.add(_clean(t).strip())
        stripped = _PAREN.sub("", t).strip()
        if stripped:
            out.add(_clean(stripped).strip())
            out.add(_clean(display_title(stripped)).strip())
    return {v for v in out if v}


def title_variants(title: str) -> set[str]:
    """Lower-cased forms of ``title_forms`` (for case-insensitive matching)."""
    return {v.lower() for v in title_forms(title)}


def _contains(haystack: str, needle: str) -> bool:
    """Whole-phrase match (case as given)."""
    if not needle:
        return False
    return re.search(r"(?<![\w])" + re.escape(needle) + r"(?![\w])", haystack) is not None


def _capitalised_mid_sentence(text: str, word: str) -> bool:
    """True if ``word`` (case-sensitive) occurs NOT at the start of a sentence.

    A capitalised single word at a sentence start ("Together these films...")
    is ordinary prose; mid-sentence ("If you liked Inception, ...") it is a name.
    """
    for m in re.finditer(r"(?<![\w])" + re.escape(word) + r"(?![\w'])", text):
        before = text[:m.start()].rstrip(" *_\"'(")
        if not before or before[-1] in ".!?:\n-•":
            continue
        # Part of a multi-word proper name ("Alfred Hitchcock", "Michael Arias",
        # "Tommy Wirkola"): a capitalised word right before or after it.
        prev_word = re.search(r"([\w'.-]+)\s*$", text[:m.start()])
        next_word = re.match(r"\s+([\w'.-]+)", text[m.end():])
        if (prev_word and prev_word.group(1)[:1].isupper()) or (next_word and next_word.group(1)[:1].isupper()):
            continue
        return True
    return False


# ---------------------------------------------------------------------------
# Data structures
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class FactSheet:
    title: str
    year: int | None = None
    runtime: int | None = None
    directors: tuple[str, ...] = ()
    genres: tuple[str, ...] = ()

    @property
    def variants(self) -> set[str]:
        return title_variants(self.title)


@dataclass
class CatalogIndex:
    titles: list[str] = field(default_factory=list)
    directors: list[str] = field(default_factory=list)

    def __post_init__(self) -> None:
        # (case-preserving form, canonical title, number of words)
        self._title_forms: list[tuple[str, str, int]] = []
        for t in self.titles:
            for v in title_forms(t):
                # Purely numeric titles ("2012", "1917") would match years in the text.
                if len(v) >= MIN_CATALOG_TITLE_LEN and not v.replace(" ", "").isdigit():
                    self._title_forms.append((v, t, len(v.split())))

    @property
    def title_form_triples(self) -> list[tuple[str, str, int]]:
        return self._title_forms


@dataclass
class VerificationResult:
    supported: bool
    unsupported: list[dict]
    titles_mentioned: list[str]
    n_sentences: int

    def to_dict(self) -> dict:
        return {
            "supported": self.supported,
            "unsupportedClaims": self.unsupported,
            "titlesMentioned": self.titles_mentioned,
            "nSentences": self.n_sentences,
        }


_CATALOG: CatalogIndex | None = None


def load_catalog_index(select: Callable[[str], list[dict]] | None = None, refresh: bool = False) -> CatalogIndex:
    """All catalogue titles and director names from Fuseki (cached)."""
    global _CATALOG
    if _CATALOG is not None and not refresh:
        return _CATALOG
    if select is None:
        from app.core.fuseki_client import execute_select_query as select
    prefix = "PREFIX movie: <http://www.semanticweb.org/movierecommendation/ontologies/2025/movie-ontology#>\n"
    titles = [r["title"] for r in select(
        prefix + "SELECT DISTINCT ?title WHERE { VALUES ?t { movie:FeatureFilm movie:ShortFilm } ?m a ?t ; movie:hasTitle ?title }"
    ) if r.get("title")]
    directors = [r["name"] for r in select(
        prefix + "SELECT DISTINCT ?name WHERE { VALUES ?t { movie:FeatureFilm movie:ShortFilm } ?m a ?t ; movie:hasDirector/movie:hasName ?name }"
    ) if r.get("name")]
    _CATALOG = CatalogIndex(titles=sorted(set(titles)), directors=sorted(set(directors)))
    return _CATALOG


# ---------------------------------------------------------------------------
# Verification
# ---------------------------------------------------------------------------

_SENTENCE_SPLIT = re.compile(r"(?<=[.!?])\s+|\n+")
_ABBREVIATIONS = ("Mr.", "Mrs.", "Ms.", "Dr.", "St.", "Jr.", "Sr.", "vs.", "Vol.", "No.", "Mt.", "Lt.", "Capt.", "Prof.")
_DOT = "․"  # ONE DOT LEADER: placeholder for periods that do not end a sentence


def _split_sentences(text: str, protected: Iterable[str] = ()) -> list[str]:
    """Split into sentences without breaking after abbreviations ("Mr.") or
    inside the given phrases (top-5 titles such as "Fantastic Mr. Fox")."""
    masked = text
    for phrase in sorted({p for p in protected if p and "." in p}, key=len, reverse=True):
        masked = re.sub(re.escape(phrase), lambda m: m.group(0).replace(".", _DOT), masked, flags=re.IGNORECASE)
    for abbr in _ABBREVIATIONS:
        masked = re.sub(r"(?<![\w])" + re.escape(abbr), abbr.replace(".", _DOT), masked)
    return [s.replace(_DOT, ".") for s in _SENTENCE_SPLIT.split(masked) if s.strip()]
_YEAR = re.compile(r"(?<![\d'])(18[89]\d|19\d\d|20[0-4]\d)(?!\d|s\b|'s\b)")
_MINUTES = re.compile(r"(?<![\d.])(\d{2,3})\s*-?\s*(?:minutes?|mins?\b|min\b)", re.IGNORECASE)
_HOURS = re.compile(
    r"(?<![\d.])(\d(?:\.\d)?)\s*-?\s*(?:hours?|hrs?\b|h\b)(?:\s*(?:and\s*)?(\d{1,2})\s*(?:minutes?|mins?\b|min\b))?",
    re.IGNORECASE,
)
_DIRECTED_BY = re.compile(r"directed by ([A-Z][\w.'\-]+(?:\s+(?:[A-Z][\w.'\-]+|de|van|von|del|da)){0,4})")
_EMPHASIS = re.compile(r"\*\*([^*\n]{2,80})\*\*|(?<![*\w])\*([^*\n]{2,80})\*(?![*\w])|\"([^\"\n]{2,80})\"|“([^”\n]{2,80})”")


def _looks_like_title(span: str) -> bool:
    words = [w for w in re.split(r"\s+", span.strip()) if w]
    if not words or len(words) > 10 or span.strip().endswith(":"):
        return False
    return span.strip()[0].isupper()


def verify_narrative(
    text: str,
    sheets: list[FactSheet],
    catalog: CatalogIndex | None = None,
    query: str = "",
    allowed_numbers: Iterable[int] = (),
) -> VerificationResult:
    """Return the unsupported claims of ``text`` with respect to ``sheets``."""
    unsupported: list[dict] = []
    text = _clean(text)
    norm_text = _norm(text)
    norm_query = _norm(query)
    allowed = {int(n) for n in allowed_numbers}
    allowed |= {int(y) for y in _YEAR.findall(query)}
    allowed |= {int(m) for m in _MINUTES.findall(query)}

    sheet_variants = [(s, s.variants) for s in sheets]
    top_variants = set().union(*(v for _, v in sheet_variants)) if sheet_variants else set()

    def mentioned_in(fragment: str) -> list[FactSheet]:
        nf = _norm(fragment)
        return [s for s, vs in sheet_variants if any(_contains(nf, v) for v in vs)]

    titles_mentioned = [s.title for s in mentioned_in(text)]

    emphasised = [next((g for g in groups if g), "").strip() for groups in _EMPHASIS.findall(text)]
    emphasised_norm = {_norm(s).strip(" .,:;!?") for s in emphasised if s}

    # 1. Catalogue titles outside the top-5.
    #    Multi-word titles: case-sensitive whole-phrase match ("The Core" but
    #    not "the core request"). Single-word titles ("Together", "Kids",
    #    "Focus") are often ordinary words, so they count only when emphasised
    #    or capitalised in the middle of a sentence ("If you liked Inception").
    if catalog is not None:
        flagged: set[str] = set()
        for form, canonical, n_words in catalog.title_form_triples:
            low = form.lower()
            if canonical in flagged or low in top_variants:
                continue
            if n_words == 1:
                if low not in emphasised_norm and not (form in text and _capitalised_mid_sentence(text, form)):
                    continue
            elif form not in text or not _contains(text, form):
                continue
            # Part of a top-5 title ("Toy Story" inside "Toy Story 2") or quoted from the query
            if any(low in tv for tv in top_variants) or _contains(norm_query, low):
                continue
            flagged.add(canonical)
            unsupported.append({"type": "title_not_in_top5", "claim": display_title(canonical),
                                "sentence": _sentence_of(text, form)})

    # 2. Emphasised spans that look like titles
    catalog_flagged = {c["claim"].lower() for c in unsupported}
    for span in emphasised:
        if not span or not _looks_like_title(span):
            continue
        ns = _norm(span).strip(" .,:;!?")
        if any(ns == tv or ns in tv or tv in ns for tv in top_variants):
            continue
        if _contains(norm_query, ns) or ns in catalog_flagged:
            continue
        unsupported.append({"type": "unrecognized_title", "claim": span, "sentence": _sentence_of(text, span)})

    # 3-5. Facts per sentence
    protected = [f for s in sheets for f in title_forms(s.title)]
    sentences = _split_sentences(text, protected)
    previous_scope: list[FactSheet] = []
    for sentence in sentences:
        here = mentioned_in(sentence)
        scope = here or previous_scope or list(sheets)
        if here:
            previous_scope = here

        for y in _YEAR.findall(sentence):
            year = int(y)
            if year in allowed or any(s.year == year for s in scope):
                continue
            unsupported.append({"type": "year_mismatch", "claim": y, "sentence": sentence.strip()})

        hour_spans = []
        for m in _HOURS.finditer(sentence):
            hour_spans.append(m.span())
            hours = float(m.group(1))
            minutes = int(round(hours * 60)) + (int(m.group(2)) if m.group(2) else 0)
            exact = m.group(2) is not None
            ok = minutes in allowed or any(
                s.runtime is not None and (s.runtime == minutes if exact else abs(s.runtime - minutes) <= HOURS_TOLERANCE_MIN)
                for s in scope
            )
            if not ok:
                unsupported.append({"type": "runtime_mismatch", "claim": m.group(0), "sentence": sentence.strip()})
        for m in _MINUTES.finditer(sentence):
            if any(a <= m.start() < b for a, b in hour_spans):
                continue
            minutes = int(m.group(1))
            if minutes in allowed or any(s.runtime == minutes for s in scope):
                continue
            unsupported.append({"type": "runtime_mismatch", "claim": m.group(0), "sentence": sentence.strip()})

        scope_directors = {_norm(d) for s in scope for d in s.directors}
        all_top_directors = {_norm(d) for s in sheets for d in s.directors}
        seen_names: set[str] = set()
        for name in _DIRECTED_BY.findall(sentence):
            name = name.rstrip(".'-")
            nn = _norm(name)
            seen_names.add(nn)
            if nn in scope_directors or any(nn in d or d in nn for d in scope_directors):
                continue
            unsupported.append({"type": "director_mismatch", "claim": name, "sentence": sentence.strip()})
        if catalog is not None:
            ns = _norm(sentence)
            for director in catalog.directors:
                nd = _norm(director)
                if len(nd) < 6 or nd in seen_names or nd not in ns or not _contains(ns, nd):
                    continue
                if nd in scope_directors or (not here and nd in all_top_directors):
                    continue
                unsupported.append({"type": "director_mismatch", "claim": director, "sentence": sentence.strip()})

    return VerificationResult(
        supported=not unsupported,
        unsupported=unsupported,
        titles_mentioned=titles_mentioned,
        n_sentences=len(sentences),
    )


def _sentence_of(text: str, fragment: str) -> str:
    nf = _norm(fragment)
    for s in _split_sentences(text):
        if nf in _norm(s):
            return s.strip()
    return ""
