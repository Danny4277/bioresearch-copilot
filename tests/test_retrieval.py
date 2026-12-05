"""Europe PMC client, embeddings, vector store and citations, all offline.

The API records are synthetic but shaped like real ``resultType=core`` responses.
"""

import numpy as np
import pytest

from src.models.embeddings import HashingEmbedder, get_embedder, l2_normalize
from src.retrieval import europe_pmc
from src.retrieval.europe_pmc import Paper, clean_html, parse_result
from src.retrieval.vector_store import VectorStore
from src.utils.citations import format_citation, format_references, short_authors


def record(i, title, abstract="<h4>Background</h4>Some text.", **extra):
    r = {
        "id": str(i),
        "source": "MED",
        "pmid": str(i),
        "title": title,
        "authorString": "Doe J, Roe R, Poe P.",
        "journalInfo": {"journal": {"title": "Test Journal", "isoabbreviation": "Test J"}},
        "pubYear": "2025",
        "abstractText": abstract,
        "isOpenAccess": "Y",
        "citedByCount": 3,
    }
    r.update(extra)
    return r


class FakeResponse:
    def __init__(self, payload, status=200):
        self.payload, self.status_code = payload, status

    def json(self):
        return self.payload

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")


class FakeSession:
    """Serves canned pages in order and records the cursor each request used."""

    def __init__(self, responses):
        self.responses = list(responses)
        self.headers = {}
        self.cursors = []

    def get(self, url, params, timeout):
        self.cursors.append(params["cursorMark"])
        return self.responses.pop(0)

    def close(self):
        pass


def page(results, next_cursor):
    return FakeResponse({"resultList": {"result": results}, "nextCursorMark": next_cursor})


# --- Europe PMC -----------------------------------------------------------------------


def test_clean_html_keeps_headings_and_entities():
    raw = "<h4>Background</h4>MYC &amp; <i>GATA1</i>  levels.<h4>Results</h4>Up."
    assert clean_html(raw) == "Background: MYC & GATA1 levels. Results: Up."
    assert clean_html(None) == ""


def test_parse_result_fields():
    p = parse_result(record(42, "A <i>title</i>.", doi="10.1/x", pmcid="PMC1"))
    assert p.key == "MED:42" and p.url == "https://europepmc.org/article/MED/42"
    assert p.title == "A title ." and p.abstract == "Background: Some text."
    assert (p.journal, p.year, p.doi, p.pmcid) == ("Test Journal", 2025, "10.1/x", "PMC1")
    assert p.is_open_access and p.cited_by == 3
    assert Paper.from_dict(p.to_dict()) == p


def test_search_pages_with_cursor_skips_missing_abstracts_and_duplicates():
    session = FakeSession(
        [
            page([record(1, "one"), record(2, "two", abstract=None)], "c1"),
            page([record(1, "one again"), record(3, "three")], "c2"),
            page([record(4, "four")], "c3"),
        ]
    )
    papers = europe_pmc.search("q", max_results=3, session=session)
    assert [p.id for p in papers] == ["1", "3", "4"]
    assert session.cursors == ["*", "c1", "c2"]
    assert "bioresearch-copilot" in session.headers["User-Agent"]


def test_search_stops_when_cursor_does_not_advance():
    session = FakeSession([page([record(1, "one")], "*")])
    assert len(europe_pmc.search("q", max_results=10, session=session)) == 1


def test_search_retries_rate_limit(monkeypatch):
    monkeypatch.setattr(europe_pmc.time, "sleep", lambda s: None)
    session = FakeSession([FakeResponse({}, status=429), page([record(1, "one")], None)])
    assert [p.id for p in europe_pmc.search("q", max_results=5, session=session)] == ["1"]


def test_search_raises_after_retries(monkeypatch):
    monkeypatch.setattr(europe_pmc.time, "sleep", lambda s: None)
    session = FakeSession([FakeResponse({}, status=503)] * 2)
    with pytest.raises(RuntimeError, match="503"):
        europe_pmc.search("q", session=session, retries=1)


# --- Embeddings and vector store ------------------------------------------------------


def paper(i, title, abstract):
    return Paper(id=str(i), source="MED", title=title, abstract=abstract, pmid=str(i))


PAPERS = [
    paper(1, "MYC knockdown in K562", "MYC loss induces erythroid differentiation genes."),
    paper(2, "Hemoglobin switching", "Fetal hemoglobin HBG1 and HBG2 regulation."),
    paper(3, "Ribosome biogenesis", "Nucleolar proteins NOP56 and NOLC1 in growth."),
]


def test_hashing_embedder_is_deterministic_and_normalized():
    e = HashingEmbedder(64)
    a = e.embed_documents(["MYC K562", "other text"])
    assert a.shape == (2, 64) and a.dtype == np.float32
    np.testing.assert_allclose(np.linalg.norm(a, axis=1), 1.0, rtol=1e-6)
    np.testing.assert_array_equal(a[0], e.embed_query("MYC K562"))
    assert get_embedder("hashing-64").model_id == "hashing-64"


def test_l2_normalize_leaves_zero_rows():
    np.testing.assert_array_equal(l2_normalize(np.zeros((1, 3))), np.zeros((1, 3)))


def test_store_ranks_relevant_paper_first_and_dedupes():
    e = HashingEmbedder(256)
    store = VectorStore(e.model_id, e.dim)
    assert store.add_papers(PAPERS, e) == 3
    assert store.add_papers(PAPERS[:1] + PAPERS[:1], e) == 0
    hits = store.search_text("MYC knockdown erythroid differentiation", e, k=2)
    assert [h.paper.id for h in hits] == ["1", hits[1].paper.id]
    assert hits[0].score > hits[1].score


def test_store_save_load_roundtrip(tmp_path):
    e = HashingEmbedder(128)
    store = VectorStore(e.model_id, e.dim)
    store.add_papers(PAPERS, e)
    store.save(tmp_path)
    loaded = VectorStore.load(tmp_path)
    assert len(loaded) == 3 and loaded.papers == store.papers
    q = e.embed_query("hemoglobin")
    assert [h.paper.id for h in loaded.search(q, 3)] == [h.paper.id for h in store.search(q, 3)]


def test_store_rejects_wrong_embedder_and_shapes():
    store = VectorStore("hashing-128", 128)
    with pytest.raises(ValueError, match="built with"):
        store.add_papers(PAPERS, HashingEmbedder(64))
    with pytest.raises(ValueError, match="shape"):
        store.add(PAPERS, np.zeros((2, 128)))
    assert store.search(np.ones(128)) == []


# --- Citations ------------------------------------------------------------------------


def test_short_authors():
    assert short_authors("Wu X, Lu M, Jia W.") == "Wu X et al."
    assert short_authors("Wu X, Lu M.") == "Wu X & Lu M"
    assert short_authors("") == "Anonymous"


def test_format_citation_and_references():
    p = parse_result(record(42, "A study."))
    assert format_citation(p) == (
        "Doe J et al. (2025). A study. Test Journal. PMID:42. https://europepmc.org/article/MED/42"
    )
    refs = format_references([p, PAPERS[0]]).splitlines()
    assert refs[0].startswith("[1] Doe J et al.") and refs[1].startswith("[2] Anonymous.")
