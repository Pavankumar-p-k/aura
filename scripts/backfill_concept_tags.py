"""
Backfill concept tags for all existing chunks.
Scans every subject's chunks, matches against extracted concepts,
updates Qdrant payload with concept_id.

Usage: python scripts/backfill_concept_tags.py
"""
import sys, os, logging
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'apps', 'backend'))

logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(name)s - %(levelname)s - %(message)s")
logger = logging.getLogger("backfill_tags")

from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker
from config import settings
from qdrant_client import QdrantClient
from models import Concept, Resource, ResourceChunk

def main():
    engine = create_engine(settings.DATABASE_URL)
    SessionLocal = sessionmaker(bind=engine)
    db = SessionLocal()

    qdrant = QdrantClient(host=settings.QDRANT_HOST, port=settings.QDRANT_PORT)
    collection = "aura_resources"

    # Get all subjects that have concepts
    subjects = db.execute(text("SELECT DISTINCT subject_id FROM concepts")).fetchall()
    logger.info(f"Found {len(subjects)} subjects with concepts")

    total_tagged = 0
    total_chunks = 0

    for (subject_id,) in subjects:
        concepts = db.query(Concept).filter(Concept.subject_id == subject_id).all()
        if not concepts:
            continue

        chunks = db.query(ResourceChunk).join(Resource).filter(
            Resource.subject_id == subject_id
        ).all()

        if not chunks:
            continue

        total_chunks += len(chunks)
        tagged = 0

        for chunk in chunks:
            ct = (chunk.text or '').lower()
            matched = [c for c in concepts if c.name.lower() in ct]
            if matched:
                cid = str(matched[0].id)
                qdrant.set_payload(
                    collection_name=collection,
                    payload={"concept_id": cid},
                    points=[str(chunk.embedding_id)]
                )
                tagged += 1

        total_tagged += tagged
        concept_names = [c.name for c in concepts]
        logger.info(f"Subject {str(subject_id)[:12]}: {tagged}/{len(chunks)} chunks tagged ({len(concepts)} concepts: {concept_names[:5]}...)")

    # Verify
    logger.info(f"\n=== BACKFILL COMPLETE ===")
    logger.info(f"Total chunks processed: {total_chunks}")
    logger.info(f"Total chunks tagged:    {total_tagged}")

    # Sample verification
    pts, _ = qdrant.scroll(collection_name=collection, limit=5, with_payload=True, with_vectors=False)
    logger.info("\nSample tagged points:")
    for p in pts:
        pl = p.payload or {}
        cid = pl.get('concept_id', '')
        has_tag = "TAGGED" if cid and cid.strip() else "UNTAGGED"
        logger.info(f"  [{has_tag}] id={p.id[:12]} concept_id={cid[:16] if cid else 'EMPTY'}")

    db.close()

if __name__ == "__main__":
    main()
