from plantpilot.rag import KnowledgeBase


def test_corpus_and_index(kb: KnowledgeBase):
    assert 5 <= len(kb.documents) <= 10
    assert len(kb.index.chunks) > 20
    assert kb.index.backend in ("faiss", "numpy")
    assert {d.source_type for d in kb.documents} <= {"synthetic", "public_reference"}


def test_retrieval_finds_the_right_sop(kb: KnowledgeBase):
    results = kb.search("HPC blade fouling compressor pressure ratio s3 s7 s11", k=5)
    assert any(r.doc_id == "SOP-HPC-01" for r in results)

    bearing = kb.search("bearing vibration chip detector oil analysis", k=5)
    assert any(r.doc_id in ("REF-BEARING-FAULTS", "SOP-FAN-02") for r in bearing)


def test_hybrid_arms(kb: KnowledgeBase):
    query = "combustor liner T50 hot section"
    assert kb.search(query, k=3, alpha=1.0)   # dense only
    assert kb.search(query, k=3, alpha=0.0)   # BM25 only
    fused = kb.search(query, k=3)
    assert fused and all(r.citation for r in fused)


def test_citation_validation(kb: KnowledgeBase):
    retrieved = kb.search("fan bearing wear", k=3)
    retrieved_ids = {r.chunk_id for r in retrieved}
    valid_id = retrieved[0].chunk_id
    not_retrieved = next(
        c.chunk_id for c in kb.index.chunks if c.chunk_id not in retrieved_ids
    )
    check = kb.validate_citations([valid_id, not_retrieved, "NOPE#1"], retrieved)
    assert check.valid == [valid_id]
    assert check.invalid == [not_retrieved]
    assert check.unknown == ["NOPE#1"]
    assert not check.ok
