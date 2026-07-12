"""
Re-embed all resource_chunks from Postgres into Qdrant.
Creates Qdrant points with full text, embedding, and metadata.
"""
import sys, os, logging, uuid
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'apps', 'backend'))

from qdrant_client import QdrantClient
from qdrant_client.http import models as rest
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker
from config import settings
import httpx

SUBJECT_CACHE = {}

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("reembed")

QDRANT_HOST = settings.QDRANT_HOST
QDRANT_PORT = settings.QDRANT_PORT
COLLECTION_NAME = "aura_resources"

def main():
    logger.info("Connecting to Qdrant at %s:%s", QDRANT_HOST, QDRANT_PORT)
    qdrant = QdrantClient(host=QDRANT_HOST, port=QDRANT_PORT)

    # Ensure collection exists with correct vector size (768 for nomic-embed-text)
    try:
        qdrant.get_collection(COLLECTION_NAME)
        logger.info("Collection %s already exists", COLLECTION_NAME)
    except Exception:
        logger.info("Creating collection %s", COLLECTION_NAME)
        qdrant.create_collection(
            collection_name=COLLECTION_NAME,
            vectors_config=rest.VectorParams(size=768, distance=rest.Distance.COSINE)
        )

    logger.info("Connecting to Postgres at %s", settings.DATABASE_URL)
    engine = create_engine(settings.DATABASE_URL)
    SessionLocal = sessionmaker(bind=engine)
    db = SessionLocal()

    try:
        # Read all chunks from Postgres
        rows = db.execute(
            text("SELECT id, resource_id, chunk_index, page_number, text, embedding_id FROM resource_chunks ORDER BY resource_id, chunk_index")
        ).fetchall()
        logger.info("Found %d chunks in Postgres", len(rows))

        for row in rows:
            chunk_id, resource_id, chunk_index, page_number, text_content, embedding_id = row
            point_id = str(embedding_id) if embedding_id else str(uuid.uuid4())

            # Generate embedding via Ollama
            logger.info("Embedding chunk %s (resource=%s, page=%d)", str(chunk_id)[:12], str(resource_id)[:12], page_number)
            with httpx.Client() as client:
                res = client.post(
                    f"{settings.OLLAMA_BASE_URL}/api/embed",
                    json={"model": settings.EMBEDDING_MODEL, "input": [text_content]},
                    timeout=120.0
                )
                res.raise_for_status()
                data = res.json()
                vector = data["embeddings"][0]

            # Look up subject_id from resources table
            if str(resource_id) not in SUBJECT_CACHE:
                row2 = db.execute(
                    text("SELECT subject_id FROM resources WHERE id = :rid"),
                    {"rid": str(resource_id)}
                ).fetchone()
                SUBJECT_CACHE[str(resource_id)] = str(row2[0]) if row2 else ""
            subject_id = SUBJECT_CACHE[str(resource_id)]

            point = rest.PointStruct(
                id=point_id,
                vector=vector,
                payload={
                    "resource_id": str(resource_id),
                    "subject_id": subject_id,
                    "chunk_index": chunk_index,
                    "page_number": page_number,
                    "text_preview": text_content[:200] if text_content else "",
                    "text": text_content or "",
                    "concept_id": "",
                }
            )
            qdrant.upsert(collection_name=COLLECTION_NAME, points=[point])
            logger.info("Upserted point %s (resource=%s, page=%d)", point_id[:12], str(resource_id)[:12], page_number)

        # Verify
        info = qdrant.get_collection(COLLECTION_NAME)
        logger.info("Collection now has %d points", info.points_count)
    finally:
        db.close()

if __name__ == "__main__":
    main()
