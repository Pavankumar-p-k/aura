"""
One-shot migration: backfill existing Qdrant points with full text and concept_id.
Reads full chunk text from Postgres resource_chunks table and updates Qdrant payload in place.
No re-embedding needed — vectors are unchanged.
"""
import logging
import sys
import os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'apps', 'backend'))

from qdrant_client import QdrantClient
from qdrant_client.http import models as rest
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker
from config import settings

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("backfill_qdrant")

QDRANT_HOST = settings.QDRANT_HOST
QDRANT_PORT = settings.QDRANT_PORT
COLLECTION_NAME = "aura_resources"

DATABASE_URL = settings.DATABASE_URL

def main():
    logger.info("Connecting to Qdrant at %s:%s", QDRANT_HOST, QDRANT_PORT)
    qdrant = QdrantClient(host=QDRANT_HOST, port=QDRANT_PORT)

    logger.info("Connecting to Postgres at %s", DATABASE_URL)
    engine = create_engine(DATABASE_URL)
    SessionLocal = sessionmaker(bind=engine)
    db = SessionLocal()

    try:
        # Scroll all points from Qdrant
        points_iter = qdrant.scroll(
            collection_name=COLLECTION_NAME,
            limit=100,
            with_payload=True,
            with_vectors=False
        )
        points, next_offset = points_iter
        all_points = list(points)
        while next_offset is not None:
            points, next_offset = qdrant.scroll(
                collection_name=COLLECTION_NAME,
                limit=100,
                offset=next_offset,
                with_payload=True,
                with_vectors=False
            )
            all_points.extend(points)

        logger.info(f"Found {len(all_points)} existing Qdrant points")

        updated_count = 0
        for point in all_points:
            point_id = point.id
            payload = point.payload or {}

            # Skip if already has full text
            if payload.get('text') and len(payload['text']) > 200:
                logger.debug(f"Point {point_id} already has full text, skipping")
                continue

            # Look up matching ResourceChunk in Postgres by embedding_id (which equals Qdrant point_id)
            result = db.execute(
                text("SELECT text, page_number FROM resource_chunks WHERE embedding_id = :eid"),
                {"eid": str(point_id)}
            ).fetchone()

            if result is None:
                # Fallback: look up by resource_id+page_number
                resource_id = payload.get('resource_id', '')
                page_number = payload.get('page_number', 0)
                result = db.execute(
                    text("SELECT text, page_number FROM resource_chunks WHERE resource_id = :rid AND page_number = :pn ORDER BY chunk_index LIMIT 1"),
                    {"rid": resource_id, "pn": page_number}
                ).fetchone()

            if result:
                full_text = result[0]
                qdrant.set_payload(
                    collection_name=COLLECTION_NAME,
                    payload={"text": full_text, "concept_id": ""},
                    points=[point_id]
                )
                updated_count += 1
                if updated_count % 10 == 0:
                    logger.info(f"Updated {updated_count}/{len(all_points)} points")
            else:
                logger.warning(f"No Postgres chunk found for Qdrant point {point_id}")

        logger.info(f"Migration complete: {updated_count}/{len(all_points)} points updated")

        # Verify
        verify_points, _ = qdrant.scroll(
            collection_name=COLLECTION_NAME,
            limit=5,
            with_payload=True,
            with_vectors=False
        )
        for p in verify_points:
            pl = p.payload or {}
            text_len = len(pl.get('text', ''))
            logger.info(f"Point {p.id}: text length={text_len}, has concept_id={'concept_id' in pl}")

    finally:
        db.close()

if __name__ == "__main__":
    main()
