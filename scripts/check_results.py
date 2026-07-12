import sys, os
sys.path.insert(0, 'apps/backend')
from database import SessionLocal
from services.vector_service import VectorService
from qdrant_client.http import models as rest
from collections import Counter
from models import Concept

db = SessionLocal()
vs = VectorService()
RID = "ad048b00-6d05-4b1b-b433-2dc8b05ca573"

concept_counts = Counter()
total = 0
off = None
while True:
    result = vs.qdrant.scroll("aura_resources", limit=500, offset=off,
        scroll_filter=rest.Filter(must=[rest.FieldCondition(
            key="resource_id", match=rest.MatchValue(value=RID)
        )]),
        with_payload=True,
    )
    pts = result[0]
    off = result[1]
    for pt in pts:
        total += 1
        cid = pt.payload.get("concept_id", "")
        if cid:
            concept_counts[cid] += 1
    if off is None:
        break

print(f"Total chunks in Qdrant: {total}")
tagged = sum(concept_counts.values())
print(f"Tagged chunks: {tagged} ({100*tagged/total:.1f}%)")
print()

concepts = {str(c.id): c.name for c in db.query(Concept).filter(
    Concept.subject_id == "00000000-0000-0000-0000-000000000000"
).all()}

for cid, count in concept_counts.most_common():
    name = concepts.get(cid, cid[:12])
    pct = 100 * count / total
    bar = "#" * int(pct // 2)
    print(f"{name:45s} {count:5d} ({pct:5.1f}%) {bar}")

top_cid, top_count = concept_counts.most_common(1)[0]
top_name = concepts.get(top_cid, "?")
print(f"\nConcepts: {len(concepts)}")
print(f"Largest: {top_name} = {top_count} ({100*top_count/total:.1f}%)")
print(f"Candidates remaining: {len([c for c in range(total) if False])}")

# Candidate count
from models import CandidateConcept
remaining = db.query(CandidateConcept).filter(
    CandidateConcept.reviewed == False
).count()
print(f"Candidates: {remaining}")

db.close()
