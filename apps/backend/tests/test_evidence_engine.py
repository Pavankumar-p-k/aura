# Test Phase 9.4 — Evidence Engine
import sys, os, json, uuid as uuid_mod
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from services.evidence_engine import EvidenceEngine
from services.source_registry import SourceRegistry
from database import SessionLocal
from sqlalchemy import text

engine = EvidenceEngine()
registry = SourceRegistry()
db = SessionLocal()

# ── Setup: Create sources, chunks, and a test concept ────────
print("=" * 60)
print("Setup: Create test data")

# Get a real concept
concept = db.execute(text("SELECT id, name FROM concepts LIMIT 1")).fetchone()
assert concept, "No concept found in DB"
concept_id = str(concept[0])
concept_name = concept[1]
print(f"  Using concept: {concept_name} ({concept_id[:12]}...)")

# Get or create sources
source1 = registry.register_source("paper", "Operating Systems: Three Easy Pieces", author="Remzi Arpaci-Dusseau")
source2 = registry.register_source("paper", "Modern Operating Systems", author="Andrew Tanenbaum")
source3 = registry.register_source("website", "Linux Kernel Documentation")
source4 = registry.register_source("paper", "A Critique of Operating System Design")
source1_id = source1["id"]
source2_id = source2["id"]
source3_id = source3["id"]
source4_id = source4["id"]

# Add chunks with claims to each source
all_chunks = []
for src_id, texts in [
    (source1_id, [
        "Scheduling is the mechanism by which the operating system decides which process runs next.",
        "Round-robin scheduling provides fairness by giving each process a fixed time slice.",
        "The multi-level feedback queue is the most widely used scheduling algorithm in modern systems.",
        "Priority inversion occurs when a high-priority process is blocked by a low-priority process.",
    ]),
    (source2_id, [
        "Process scheduling is fundamental to achieving efficient CPU utilization.",
        "Round-robin scheduling is simple and fair but can lead to high context switch overhead.",
        "The shortest-job-first algorithm minimizes average waiting time.",
    ]),
    (source3_id, [
        "The Linux kernel uses a completely fair scheduler (CFS) for general-purpose processes.",
        "CFS uses red-black trees to track task execution time for O(log n) scheduling decisions.",
        "Scheduling decisions are made in O(1) time using per-CPU runqueues and priority arrays.",
    ]),
    (source4_id, [
        "Traditional scheduling algorithms fail to account for modern multi-core architectures.",
        "The O(1) scheduler was replaced by CFS because it handled interactive workloads poorly.",
        "Priority-based scheduling can lead to starvation of low-priority processes.",
    ]),
]:
    result = registry.add_chunks(src_id, [
        {"text": t, "chunk_index": i} for i, t in enumerate(texts)
    ])
    for t in texts:
        chunk_row = db.execute(
            text("SELECT id FROM knowledge_source_chunks WHERE text = :t AND source_id = :s LIMIT 1"),
            {"t": t, "s": src_id}
        ).fetchone()
        if chunk_row:
            all_chunks.append({"id": str(chunk_row[0]), "source_id": src_id, "text": t})

print(f"  Sources: 4")
print(f"  Chunks: {len(all_chunks)}")

# ── Test 1: Extract claims from chunks ──────────────────────
print()
print("=" * 60)
print("Test 1: Extract claims from chunks")
total_claims = 0
for c in all_chunks:
    result = engine.extract_claims(c["id"])
    assert "error" not in result, str(result)
    total_claims += result["claims_found"]
print(f"  Claims extracted: {total_claims}")
assert total_claims > 0
print("  PASSED")

# ── Test 2: Add evidence linking claims to concept ──────────
print()
print("=" * 60)
print("Test 2: Add evidence records")
evidence_added = 0
for c in all_chunks[:6]:  # First 6 chunks
    result = engine.add_evidence(
        concept_id=concept_id,
        source_id=c["source_id"],
        chunk_id=c["id"],
        claim_text=c["text"],
        relation_type="support",
        confidence_score=0.7,
    )
    assert "error" not in result, str(result)
    evidence_added += 1
print(f"  Evidence added: {evidence_added}")
assert evidence_added == 6
print("  PASSED")

# ── Test 3: Add contradictory evidence ──────────────────────
print()
print("=" * 60)
print("Test 3: Add contradictory evidence")
for c in all_chunks[6:9]:  # Next 3 chunks as contradictions
    result = engine.add_evidence(
        concept_id=concept_id,
        source_id=c["source_id"],
        chunk_id=c["id"],
        claim_text=c["text"],
        relation_type="contradict",
        confidence_score=0.5,
    )
    assert "error" not in result, str(result)
print("  Added 3 contradictory evidence records")
print("  PASSED")

# ── Test 4: Compute confidence ──────────────────────────────
print()
print("=" * 60)
print("Test 4: Compute concept confidence")
conf = engine.compute_concept_confidence(concept_id)
print(f"  Support: {conf['support_count']}, Contradict: {conf['contradiction_count']}")
print(f"  Total: {conf['total_evidence']}")
print(f"  Confidence score: {conf['confidence_score']:.4f}")
assert conf["total_evidence"] == 9
assert conf["support_count"] == 6
assert conf["contradiction_count"] == 3
assert 0 < conf["confidence_score"] < 1
print("  PASSED")

# ── Test 5: Get concept evidence ───────────────────────────
print()
print("=" * 60)
print("Test 5: Get concept evidence")
evidence = engine.get_concept_evidence(concept_id)
print(f"  Evidence records: {len(evidence)}")
assert len(evidence) == 9
supports = [e for e in evidence if e["relation_type"] == "support"]
contradicts = [e for e in evidence if e["relation_type"] == "contradict"]
print(f"  Supports: {len(supports)}, Contradicts: {len(contradicts)}")
assert len(supports) == 6
assert len(contradicts) == 3
print("  PASSED")

# ── Test 6: Get concept confidence ─────────────────────────
print()
print("=" * 60)
print("Test 6: Get concept confidence (cached)")
cc = engine.get_concept_confidence(concept_id)
print(f"  Concept: {cc['concept_name']}")
print(f"  Confidence: {cc['confidence_score']}")
print(f"  Sources: {cc['source_count']}")
assert cc["confidence_score"] > 0
assert cc["source_count"] >= 2
print("  PASSED")

# ── Test 7: Detect conflicts ───────────────────────────────
print()
print("=" * 60)
print("Test 7: Detect conflicts")
conflicts = engine.detect_conflicts(concept_id)
print(f"  Conflicts found: {len(conflicts)}")
for conflict in conflicts[:3]:
    print(f"    - {conflict['shared_terms']} (severity: {conflict['severity']})")
print("  PASSED")

# ── Test 8: Source evidence ────────────────────────────────
print()
print("=" * 60)
print("Test 8: Get source evidence")
source_evidence = engine.get_source_evidence(source1_id)
print(f"  Source 1 evidence: {len(source_evidence)} records")
assert len(source_evidence) > 0
print("  PASSED")

# ── Test 9: Batch evidence ─────────────────────────────────
print()
print("=" * 60)
print("Test 9: Batch evidence addition")
batch = []
for c in all_chunks[9:]:  # Remaining chunks
    batch.append({
        "concept_id": concept_id,
        "source_id": c["source_id"],
        "chunk_id": c["id"],
        "claim_text": c["text"],
        "relation_type": "refine",
    })
result = engine.add_batch_evidence(batch)
print(f"  Batch added: {result}")
assert result["evidence_added"] > 0
print("  PASSED")

# ── Test 10: Claim management ──────────────────────────────
print()
print("=" * 60)
print("Test 10: Claim management")
claims = engine.get_claims()
print(f"  Total claims: {len(claims)}")
assert len(claims) >= 9
# Update claim status
if claims:
    result = engine.update_claim_status(claims[0]["id"], "accepted")
    assert "error" not in result
    assert result["status"] == "accepted"
    print(f"  Updated claim {claims[0]['id'][:8]}... -> accepted")
print("  PASSED")

# ── Test 11: Compute all confidences ───────────────────────
print()
print("=" * 60)
print("Test 11: Compute all confidences")
result = engine.compute_all_confidences()
print(f"  Concepts updated: {result['concepts_updated']}")
assert result["concepts_updated"] >= 1
print("  PASSED")

# ── Test 12: Evidence dashboard ────────────────────────────
print()
print("=" * 60)
print("Test 12: Evidence dashboard")
dashboard = engine.evidence_dashboard()
print(f"  Total evidence: {dashboard['total_evidence_records']}")
print(f"  Total claims: {dashboard['total_claims']}")
print(f"  Concepts with evidence: {dashboard['concepts_with_evidence']}")
print(f"  By type: {dashboard['evidence_by_type']}")
print(f"  Confidence dist: {dashboard['confidence_distribution']}")
print(f"  Claims by status: {dashboard['claims_by_status']}")
assert dashboard["total_evidence_records"] >= 9
assert dashboard["total_claims"] >= 9
print("  PASSED")

engine.close()
registry.close()
db.close()
print()
print("=" * 60)
print("ALL TESTS PASSED")
