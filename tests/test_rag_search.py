"""Chunking and hybrid search over a tiny synthetic corpus; no network."""
import numpy as np

from vayurag import search, text

DOCS = [
    {"id": "a", "title": "Guide", "page": 1, "text": "Ozone is highest on hot sunny afternoons, so exercise in the morning."},
    {"id": "b", "title": "Guide", "page": 2, "text": "Fine particles from smoke harm the heart and lungs of older adults."},
    {"id": "c", "title": "Plan", "page": 3, "text": "Stage III bans non essential construction when the index is severe."},
]


def test_long_pages_are_split_into_overlapping_windows():
    page = " ".join(f"word{i}" for i in range(500))
    chunks = text.windows(page, size=200, overlap=40)
    assert [len(c.split()) for c in chunks] == [200, 200, 180]
    assert chunks[1].split()[0] == "word160"


def test_a_short_tail_joins_the_previous_window():
    page = " ".join(f"word{i}" for i in range(230))
    assert [len(c.split()) for c in text.windows(page, size=200, overlap=40)] == [230]


def test_reference_lists_and_number_tables_are_not_passages():
    prose = "Children breathe faster than adults and so take in more polluted air for their size. " * 3
    references = "Smith J et al. 2019. Lancet. doi:10.1 Jones K et al. 2018. doi:10.2 Wu L et al. 2017. " * 3
    table = "12 45 9 8 NAC 33 21 5 5 5 7 19 40 41 " * 6
    assert text.is_passage(prose)
    assert not text.is_passage(references)
    assert not text.is_passage(table)


def test_keyword_search_ranks_the_matching_passage_first():
    index = search.Index(DOCS)
    assert index.search("construction ban severe", k=2)[0]["id"] == "c"


def test_dense_search_finds_what_shares_no_words():
    vectors = np.eye(3)
    index = search.Index(DOCS, vectors, embed=lambda q: np.array([0.0, 1.0, 0.0]))
    assert index.search("cardiac risk in the elderly", k=1, mode="dense")[0]["id"] == "b"


def test_hybrid_combines_both_rankings():
    vectors = np.eye(3)
    index = search.Index(DOCS, vectors, embed=lambda q: np.array([0.1, 1.0, 0.0]))
    top = [d["id"] for d in index.search("ozone afternoons", k=2, mode="hybrid")]
    assert set(top) == {"a", "b"}


def test_search_falls_back_to_keywords_when_embedding_fails():
    def broken(_):
        raise RuntimeError("quota")
    index = search.Index(DOCS, np.eye(3), embed=broken)
    assert index.search("ozone", k=1, mode="hybrid")[0]["id"] == "a"


def test_a_query_with_no_matching_words_returns_nothing_by_keyword():
    assert search.Index(DOCS).search("zebra", k=3) == []


def test_dense_search_falls_back_to_keywords_when_embedding_fails():
    def broken(_):
        raise RuntimeError("quota")
    index = search.Index(DOCS, np.eye(3), embed=broken)
    assert index.search("ozone", k=1)[0]["id"] == "a"
