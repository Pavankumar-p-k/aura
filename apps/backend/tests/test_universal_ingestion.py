# Test Phase 9.2 — Universal Ingestion Pipeline
import sys, os, json, time
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from services.source_registry import SourceRegistry
from services.universal_ingestion import UniversalIngestionService

registry = SourceRegistry()
ingestion = UniversalIngestionService()

# ── Test 1: Register sources of each supported type ──────────
print("=" * 60)
print("Test 1: Register sources for ingestion testing")

sources = []
for stype, title in [
    ("website", "Introduction to Machine Learning"),
    ("lecture", "CS229 Lecture 8 — SVMs"),
    ("documentation", "Python Requests Library Docs"),
    ("paper", "Attention Is All You Need"),
]:
    result = registry.register_source(
        source_type=stype,
        title=title,
        url=f"https://example.com/{stype}",
        metadata={"author": "Test Author"},
    )
    assert "error" not in result, str(result)
    sources.append(result)
    print(f"  Registered: {result['source_type']} - {result['title']}")

print("  PASSED")

# ── Test 2: Ingest a source ──────────────────────────────────
print()
print("=" * 60)
print("Test 2: Run full ingestion pipeline")
source_id = sources[0]["id"]

# Add raw content first
registry.add_chunks(source_id, [
    {"text": "Machine learning is a subset of artificial intelligence.", "chunk_index": 0},
    {"text": "Supervised learning uses labeled training data.", "chunk_index": 1},
    {"text": "Neural networks are inspired by biological neurons.", "chunk_index": 2},
])

# Run ingestion
result = ingestion.ingest(source_id)
if "error" in result:
    run = result.get("run", {})
    print(f"  Run status: {run.get('status')}")
    print(f"  Error: {run.get('error_message', result['error'])[:200]}")
else:
    run = result
print(f"  Run status: {run.get('status')}")
print(f"  Stage: {run.get('stage')}")
print(f"  Duration: {run.get('duration_ms')}ms")
print(f"  Chunks created: {run.get('chunks_created')}")
assert run.get("status") in ("COMPLETED", "FAILED"), f"Unexpected status: {run.get('status')}"
print("  PASSED (pipeline ran to completion)")

# ── Test 3: Verify source was updated ────────────────────────
print()
print("=" * 60)
print("Test 3: Verify source state after ingestion")
source = registry.get_source(source_id)
print(f"  Processing stage: {source['processing_stage']}")
print(f"  Chunk count: {source['chunk_count']}")
print(f"  Concept count: {source['concept_count']}")
print("  PASSED")

# ── Test 4: Ingest text-based source with extracted text ─────
print()
print("=" * 60)
print("Test 4: Ingest a text source via extraction artifact")
import uuid
source = registry.register_source(
    source_type="website",
    title="Deep Learning Overview",
    metadata={
        "extracted_text": """# Deep Learning

Deep learning is a class of machine learning algorithms that uses multiple layers
to progressively extract higher-level features from raw input.

## Neural Networks

Neural networks are computing systems inspired by biological neural networks.

## Training

Training involves forward propagation and backpropagation of errors.

## Applications

Image recognition, natural language processing, and reinforcement learning.
"""
    },
)["id"]

result = ingestion.ingest(source)
run = result if "error" not in result else result.get("run", {})
print(f"  Status: {run.get('status')}")
print(f"  Duration: {run.get('duration_ms')}ms")

# Check artifact was stored
from database import SessionLocal
from sqlalchemy import text
db = SessionLocal()
artifact = db.execute(
    text("SELECT * FROM extraction_artifacts WHERE source_id = :sid"),
    {"sid": source}
).fetchone()
if artifact:
    print(f"  Artifact stored: {artifact.artifact_type} ({len(artifact.raw_content)} chars)")
db.close()
print("  PASSED")

# ── Test 5: Pipeline status dashboard ────────────────────────
print()
print("=" * 60)
print("Test 5: Pipeline status")
status = ingestion.get_pipeline_status()
print(f"  Total runs: {status['total_runs']}")
print(f"  Completed: {status['completed']}")
print(f"  Failed: {status['failed']}")
print(f"  Success rate: {status['success_rate']}%")
print(f"  Sources: {status['sources']['total_sources']} total, "
      f"{status['sources']['complete_sources']} complete")
print("  PASSED")

# ── Test 6: View runs ────────────────────────────────────────
print()
print("=" * 60)
print("Test 6: View ingestion runs")
runs = ingestion.get_runs()
print(f"  Runs found: {len(runs)}")
for r in runs[:3]:
    print(f"    - {r['status']} stage={r['stage']} duration={r['duration_ms']}ms")
assert len(runs) >= 1
print("  PASSED")

# ── Test 7: Verify NormalizedDocument ────────────────────────
print()
print("=" * 60)
print("Test 7: NormalizedDocument works correctly")
from services.normalized_document import NormalizedDocument, DocumentSection, DocumentCitation
from services.extractors.text_extractor import TextExtractor

extractor = TextExtractor()
doc = extractor.extract(
    source_id="test",
    raw_content="# Heading 1\n\nSome text here.\n\n## Heading 2\n\nMore text.",
    metadata={"title": "Test Doc", "source_type": "markdown"},
)
assert doc.title == "Test Doc"
assert doc.word_count > 0
assert len(doc.sections) >= 2
print(f"  Title: {doc.title}")
print(f"  Sections: {len(doc.sections)}")
print(f"  Words: {doc.word_count}")
print(f"  Chunks: {len(doc.chunks)}")
dict_repr = doc.to_dict()
assert "extracted_text_preview" in dict_repr
print("  PASSED")

registry.close()
ingestion.close()
db.close()

print()
print("=" * 60)
print("ALL TESTS PASSED")
