# Test Phase 9.1 — Source Registry
import sys, os, json
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from services.source_registry import SourceRegistry

registry = SourceRegistry()

# ── Test 1: Register sources ─────────────────────────────────
print("=" * 60)
print("Test 1: Register sources of different types")

sources = []
for stype, title in [
    ("pdf", "Computer Networks - Tanenbaum"),
    ("paper", "Deep Learning for NLP - A Survey"),
    ("website", "Operating Systems Tutorial"),
    ("video", "MIT 6.004 - Lecture 12"),
    ("code", "Linux Kernel Scheduler Implementation"),
    ("notebook", "Python Data Science Cookbook"),
]:
    result = registry.register_source(
        source_type=stype,
        title=title,
        author="Author",
        url=f"https://example.com/{stype}",
    )
    assert "error" not in result, str(result)
    sources.append(result)
    print(f"  Registered: {result['source_type']} - {result['title']}")

assert len(sources) == 6
print("  PASSED")

# ── Test 2: Add chunks to a source ───────────────────────────
print()
print("=" * 60)
print("Test 2: Add chunks to a source")
source_id = sources[0]["id"]
chunk_result = registry.add_chunks(source_id, [
    {"text": "Computer networks connect devices for data exchange.", "chunk_index": 0, "page_number": 1},
    {"text": "The OSI model has 7 layers: physical to application.", "chunk_index": 1, "page_number": 2},
    {"text": "TCP/IP is the foundational protocol of the internet.", "chunk_index": 2, "page_number": 3},
])
assert "error" not in chunk_result, str(chunk_result)
print(f"  Chunks added: {chunk_result}")
assert chunk_result["chunks_added"] == 3
print("  PASSED")

# ── Test 3: Advance processing stage ─────────────────────────
print()
print("=" * 60)
print("Test 3: Advance through processing stages")
stages = ["EXTRACTING", "CHUNKING", "EMBEDDING", "CONCEPT_ROUTING", "GRAPH_UPDATE", "CURRICULUM_UPDATE", "COMPLETE"]
for target in stages:
    result = registry.advance_stage(source_id)
    assert "error" not in result, str(result)
    assert result["current_stage"] == target
print("  All stages advanced to COMPLETE")

# Verify
source = registry.get_source(source_id)
assert source["processing_stage"] == "COMPLETE"
print("  PASSED")

# ── Test 4: Link chunk to concept ────────────────────────────
print()
print("=" * 60)
print("Test 4: Link chunk to concept")
chunks = registry.get_chunks(source_id)
if chunks:
    concept_id = "00000000-0000-0000-0000-000000000001"
    # Get a real concept ID
    from database import SessionLocal
    from sqlalchemy import text
    db = SessionLocal()
    row = db.execute(text("SELECT id FROM concepts LIMIT 1")).fetchone()
    if row:
        concept_id = str(row[0])
    db.close()

    result = registry.link_chunk_to_concept(chunks[0]["id"], concept_id)
    assert "error" not in result, str(result)
    print(f"  Linked chunk to concept: {concept_id}")

    source = registry.get_source(source_id)
    print(f"  Source concept count: {source['concept_count']}")
    print("  PASSED")

# ── Test 5: Source relationships ─────────────────────────────
print()
print("=" * 60)
print("Test 5: Source relationships")
rel = registry.add_relationship(
    source_id=sources[0]["id"],
    related_source_id=sources[1]["id"],
    relationship_type="extends",
    strength=0.8,
    evidence="Paper covers deeper topics than the textbook",
)
assert "error" not in rel, str(rel)
print(f"  Relationship: {rel}")

rels = registry.get_relationships(sources[0]["id"])
print(f"  Relationships found: {len(rels)}")
for r in rels:
    print(f"    - {r['relationship_type']} -> {r['related_title']} ({r['direction']})")
print("  PASSED")

# ── Test 6: Search sources ───────────────────────────────────
print()
print("=" * 60)
print("Test 6: Search sources")
results = registry.search_sources(query="Computer")
print(f"  Search 'Computer': {len(results)} results")
assert len(results) >= 1

results = registry.search_sources(source_type="video")
print(f"  Filter video: {len(results)} results")
assert len(results) >= 1

results = registry.search_sources(source_type="paper")
print(f"  Filter paper: {len(results)} results")
assert len(results) >= 1
print("  PASSED")

# ── Test 7: Overview ─────────────────────────────────────────
print()
print("=" * 60)
print("Test 7: Knowledge source overview")
overview = registry.source_overview()
print(f"  Total sources: {overview['total_sources']}")
print(f"  Total chunks: {overview['total_chunks']}")
print(f"  Complete: {overview['complete_sources']}")
print(f"  Chunks/source: {overview['chunks_per_source']}")
assert overview["total_sources"] >= 6
print("  PASSED")

registry.close()
print()
print("=" * 60)
print("ALL TESTS PASSED")
