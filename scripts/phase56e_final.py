"""Phase 5.6E: Recompute centroids + re-route all chunks"""
import sys, os
sys.path.insert(0, 'apps/backend')
import logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s [%(levelname)s] %(message)s')
logger = logging.getLogger(__name__)

from database import SessionLocal
from models import Concept, CandidateConcept
from services.vector_service import VectorService
from services.concept_embedding_service import ConceptEmbeddingService
from qdrant_client.http import models as rest
import uuid

SUBJECT_ID = uuid.UUID("00000000-0000-0000-0000-000000000000")
RID = "ad048b00-6d05-4b1b-b433-2dc8b05ca573"

db = SessionLocal()
vs = VectorService()
ces = ConceptEmbeddingService(db)

# Step 1: Refresh all centroids
logger.info("Refreshing all centroids...")
ces.refresh_all_centroids(SUBJECT_ID)

# Step 2: Backfill unassigned chunks
logger.info("Backfilling unassigned chunks...")
assigned = ces.backfill_unassigned_chunks(SUBJECT_ID)
logger.info(f"Backfill complete: {assigned} chunks routed")

# Step 3: Final measurement
logger.info("\n=== Final Results ===")
concepts = db.query(Concept).filter(
    Concept.subject_id == SUBJECT_ID
).order_by(Concept.chunk_count.desc()).all()

total = sum(c.chunk_count or 0 for c in concepts)

# Count actual chunks in Qdrant
with_cid = 0
total_chunks = 0
off = None
while True:
    pts, off = vs.qdrant.scroll("aura_resources", limit=500, offset=off,
        scroll_filter=rest.Filter(must=[rest.FieldCondition(
            key="resource_id", match=rest.MatchValue(value=RID)
        )])
    )
    for pt in pts:
        total_chunks += 1
        if pt.payload.get("concept_id", ""):
            with_cid += 1
    if off is None:
        break

coverage_pct = 100 * with_cid / total_chunks if total_chunks else 0

logger.info(f"{len(concepts)} concepts, ~{total} chunks (Postgres), {total_chunks} (Qdrant)")
logger.info(f"Coverage: {with_cid}/{total_chunks} ({coverage_pct:.1f}%)\n")

for c in concepts:
    pct = 100 * (c.chunk_count or 0) / total if total else 0
    bar = "█" * int(pct // 2)
    logger.info(f"  {c.name:40s} {c.chunk_count or 0:5d} ({pct:5.1f}%) {bar}")

# Qdrant concept distribution
logger.info("\nQdrant actual concept distribution:")
concept_counts = {}
for pt_data in vs.qdrant.scroll("aura_resources", limit=2000,
    scroll_filter=rest.Filter(must=[rest.FieldCondition(
        key="resource_id", match=rest.MatchValue(value=RID)
    )]),
    with_payload=True,
):
    pts = pt_data[0] if isinstance(pt_data, tuple) else pt_data
    for pt in pts:
        cid = pt.payload.get("concept_id", "")
        if cid:
            concept_counts[cid] = concept_counts.get(cid, 0) + 1

from collections import Counter
if concept_counts:
    cc = Counter(concept_counts)
    for cid, count in cc.most_common(20):
        name = db.query(Concept).filter(Concept.id == cid).first()
        label = name.name if name else cid[:12]
        pct = 100 * count / total_chunks
        bar = "█" * int(pct // 2)
        logger.info(f"  {label:40s} {count:5d} ({pct:5.1f}%) {bar}")

# Success criteria
remaining = db.query(CandidateConcept).filter(
    CandidateConcept.reviewed == False
).count()
largest = max((c.chunk_count or 0 for c in concepts), default=0)
dominant_pct = 100 * largest / total if total else 0

logger.info(f"\n=== SUCCESS CRITERIA ===")
logger.info(f"  50-120 concepts:  {'PASS' if 50 <= len(concepts) <= 120 else 'FAIL'} ({len(concepts)})")
logger.info(f"  Largest < 150:    {'PASS' if largest < 150 else 'FAIL'} ({largest})")
logger.info(f"  Dominant < 20%:   {'PASS' if dominant_pct < 20 else 'FAIL'} ({dominant_pct:.1f}%)")
logger.info(f"  Coverage > 95%:   {'PASS' if coverage_pct > 95 else 'FAIL'} ({coverage_pct:.1f}%)")
logger.info(f"  Candidates < 100: {'PASS' if remaining < 100 else 'FAIL'} ({remaining})")

db.close()
