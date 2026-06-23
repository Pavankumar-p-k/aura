# Test Phase 9.5 — Research Validation Agent
import sys, os, json, uuid as uuid_mod
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from services.research_validation import ResearchValidationAgent
from services.source_registry import SourceRegistry
from services.evidence_engine import EvidenceEngine
from database import SessionLocal
from sqlalchemy import text

agent = ResearchValidationAgent()
registry = SourceRegistry()
evidence_engine = EvidenceEngine()
db = SessionLocal()

# ── Setup: Create multi-source concept ───────────────────────
print("=" * 60)
print("Setup: Create multi-source evidence for a concept")

concept = db.execute(text("SELECT id, name FROM concepts LIMIT 1")).fetchone()
concept_id = str(concept[0])
concept_name = concept[1]
print(f"  Concept: {concept_name} ({concept_id[:12]}...)")

# Create sources of different types
sources = {}
for stype, title in [
    ("paper", "Authoritative Operating Systems Research"),
    ("textbook", "Operating Systems: Design and Implementation"),
    ("lecture", "MIT OpenCourseWare Lecture Notes"),
    ("website", "OSDev.org Community Wiki"),
]:
    src = registry.register_source(stype, title, author="Test")
    sources[stype] = src["id"]

    # Add supporting chunks
    registry.add_chunks(src["id"], [
        {"text": f"According to {title}, {concept_name} is fundamental to operating system design."
                 f" This concept appears in every major textbook and is essential for understanding.",
         "chunk_index": 0},
        {"text": f"The {title} describes {concept_name} as a core principle that all "
                 f"students must understand before proceeding to advanced topics.",
         "chunk_index": 1},
    ])

    # Add evidence for each chunk
    for c in db.execute(text(
        "SELECT id, text FROM knowledge_source_chunks WHERE source_id = :sid AND concept_id IS NULL LIMIT 2",
    ), {"sid": src["id"]}).fetchall():
        evidence_engine.add_evidence(
            concept_id=concept_id,
            source_id=src["id"],
            chunk_id=str(c[0]),
            claim_text=c[1],
            relation_type="support",
            confidence_score=0.5,
        )

# Add a contradicting source
contra_src = registry.register_source("website", "Unpopular OS Opinions Blog")
sources["blog"] = contra_src["id"]
registry.add_chunks(contra_src["id"], [
    {"text": f"However, {concept_name} is actually an outdated concept that modern "
             f"systems have moved away from. Newer approaches are more efficient.",
     "chunk_index": 0},
])
c = db.execute(text(
    "SELECT id, text FROM knowledge_source_chunks WHERE source_id = :sid LIMIT 1",
), {"sid": contra_src["id"]}).fetchone()
if c:
    evidence_engine.add_evidence(
        concept_id=concept_id,
        source_id=contra_src["id"],
        chunk_id=str(c[0]),
        claim_text=c[1],
        relation_type="contradict",
        confidence_score=0.5,
    )

print(f"  Sources: paper, textbook, lecture, website, blog")
print(f"  Evidence: 4 support + 1 contradict")

# ── Test 1: v2 confidence computation ───────────────────────
print()
print("=" * 60)
print("Test 1: v2 confidence computation")
conf = agent.compute_v2_confidence(concept_id)
print(f"  Confidence score: {conf['confidence_score']:.4f}")
print(f"  Components:")
for k, v in conf["components"].items():
    print(f"    {k}: {v}")
print(f"  Evidence: {conf['evidence_counts']}")
print(f"  Sources: {conf['source_count']}")
assert 0 < conf["confidence_score"] < 1
assert conf["source_count"] >= 4
print("  PASSED")

# ── Test 2: Validate concept ────────────────────────────────
print()
print("=" * 60)
print("Test 2: Full validation pipeline")
result = agent.validate_concept(concept_id, tier="internal")
assert "error" not in result, str(result)
print(f"  Validation ID: {result['validation_id'][:12]}...")
print(f"  Tier: {result.get('tier', 'internal')}")
print(f"  Confidence before: {result['confidence_before']:.4f}")
print(f"  Confidence after: {result['confidence_after']:.4f}")
print(f"  Change: {result['change']:.4f}")
print(f"  Sources scanned: {result['sources_scanned']}")
print(f"  New evidence: {result['new_evidence']}")
print(f"  Source diversity: {result['source_diversity']:.4f}")
print(f"  Cross-source agreement: {result['cross_source_agreement']:.4f}")
print(f"  Recency score: {result['recency_score']:.4f}")
print("  PASSED")

# ── Test 3: Validate all below threshold (lightweight) ──────
print()
print("=" * 60)
print("Test 3: Validate all concepts below threshold (only run, don't process all)")
result = agent.validate_all(tier="internal", threshold=0.0)  # 0.0 so it validates none
print(f"  Skipped (threshold=0): {result['total_validated']}")
assert result["total_validated"] == 0
print("  PASSED")

# ── Test 4: Evidence lineage ────────────────────────────────
print()
print("=" * 60)
print("Test 4: Evidence lineage")
# Get two evidence records
evidence = db.execute(
    text("SELECT id FROM evidence_records WHERE concept_id = :cid LIMIT 2"),
    {"cid": concept_id}
).fetchall()
if len(evidence) >= 2:
    result = agent.add_lineage(str(evidence[0][0]), str(evidence[1][0]), "validation")
    assert "error" not in result
    print(f"  Lineage created: {result['lineage_id'][:12]}...")
    lineage = agent.get_lineage(str(evidence[0][0]))
    print(f"  Lineage records: {len(lineage)}")
    assert len(lineage) >= 1
    print("  PASSED")

# ── Test 5: Validation dashboard ────────────────────────────
print()
print("=" * 60)
print("Test 5: Validation dashboard")
dashboard = agent.validation_dashboard()
print(f"  Total validations: {dashboard['total_validations']}")
print(f"  Completed: {dashboard['completed']}")
print(f"  New evidence from validation: {dashboard['total_new_evidence']}")
print(f"  Tier dist: {dashboard['tier_distribution']}")
print(f"  Confidence dist: {dashboard['concept_confidence_distribution']}")
assert dashboard["total_validations"] >= 1
print("  PASSED")

# ── Test 6: Verify v2 confidence components are populated ────
print()
print("=" * 60)
print("Test 6: V2 confidence components")
v2_conf = conf["confidence_score"]
print(f"  V2 confidence: {v2_conf:.4f}")
print(f"  Components: {conf['components']}")
print(f"  Evidence counts: {conf['evidence_counts']}")
print(f"  Source count: {conf['source_count']}")
# All 5 components should be > 0
for k, v in conf["components"].items():
    assert v > 0, f"Component {k} should be > 0, got {v}"
# Source count should reflect multiple source types
assert conf["source_count"] >= 4, f"Should have 4+ sources, got {conf['source_count']}"
print("  PASSED")

agent.close()
registry.close()
evidence_engine.close()
db.close()
print()
print("=" * 60)
print("ALL TESTS PASSED")
