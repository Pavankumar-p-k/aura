"""Phase 5.6: Hybrid Concept Expansion

Phase 5.6A: Measure concept dominance
Phase 5.6B: Identify overloaded concepts
Phase 5.6C: Split overloaded concepts via AgglomerativeClustering
Phase 5.6D: LLM-name sub-clusters
Phase 5.6E: Recompute centroids + re-route all chunks
"""
import asyncio, uuid, json, logging, sys, os, time
import numpy as np
from collections import Counter

sys.path.insert(0, os.path.join(os.path.dirname(__file__), 'apps/backend'))
logging.basicConfig(level=logging.INFO, format='%(asctime)s [%(levelname)s] %(message)s')
logger = logging.getLogger(__name__)

import httpx
from database import SessionLocal
from models import CandidateConcept, Concept, Subject
from sqlalchemy import text
from services.vector_service import VectorService
from services.concept_embedding_service import ConceptEmbeddingService
from qdrant_client.http import models as rest
from config import settings
from sklearn.cluster import AgglomerativeClustering

SUBJECT_ID = uuid.UUID("00000000-0000-0000-0000-000000000000")

async def main():
    db = SessionLocal()
    vs = VectorService()
    ces = ConceptEmbeddingService(db)

    # ==================================================================
    # Step 0: Revert artificial concepts created by bad HDBSCAN run
    # ==================================================================
    logger.info("=== Step 0: Revert artificial concepts ===")
    bad_names = ["Process Scheduling", "Authentication"]
    for bad_name in bad_names:
        concept = db.query(Concept).filter(
            Concept.subject_id == SUBJECT_ID,
            Concept.name == bad_name,
        ).first()
        if concept:
            cid = str(concept.id)
            logger.info(f"Reverting concept '{bad_name}' ({cid})...")
            # Find all chunks tagged with this concept in Qdrant
            pts, off = vs.qdrant.scroll(
                vs.collection_name,
                limit=9000,
                scroll_filter=rest.Filter(must=[
                    rest.FieldCondition(key="concept_id", match=rest.MatchValue(value=cid))
                ]),
            )
            logger.info(f"  Found {len(pts)} chunks to untag")
            # Remove concept_id from Qdrant payload
            for pt in pts:
                vs.qdrant.set_payload(
                    vs.collection_name,
                    payload={"concept_id": ""},
                    points=[pt.id],
                )
            # Delete from Postgres
            db.delete(concept)
            db.commit()
            logger.info(f"  Deleted concept '{bad_name}'")

    # ==================================================================
    # Phase 5.6A: Measure concept dominance
    # ==================================================================
    logger.info("\n=== Phase 5.6A: Measure concept dominance ===")
    concepts = db.query(Concept).filter(
        Concept.subject_id == SUBJECT_ID
    ).order_by(Concept.chunk_count.desc()).all()

    total_chunks = sum(c.chunk_count or 0 for c in concepts)
    logger.info(f"{len(concepts)} concepts, ~{total_chunks} total chunks")

    for c in concepts:
        pct = 100 * (c.chunk_count or 0) / total_chunks if total_chunks else 0
        bar = "█" * int(pct // 2)
        logger.info(f"  {c.name:40s} {c.chunk_count or 0:5d} ({pct:5.1f}%) {bar}")

    # ==================================================================
    # Phase 5.6B: Identify overloaded concepts (>10x median)
    # ==================================================================
    logger.info("\n=== Phase 5.6B: Identify overloaded concepts ===")
    counts = sorted([c.chunk_count or 0 for c in concepts])
    mid = len(counts) // 2
    median = counts[mid] if len(counts) % 2 else (counts[mid-1] + counts[mid]) / 2
    threshold = 10 * median
    logger.info(f"Median: {median}, 10x threshold: {threshold}")

    overloaded = [c for c in concepts if (c.chunk_count or 0) > threshold]
    logger.info(f"Overloaded concepts (>10x median = {threshold:.0f}):")
    for c in overloaded:
        logger.info(f"  {c.name}: {c.chunk_count} chunks")

    if not overloaded:
        logger.info("No overloaded concepts to split.")
        db.close()
        return

    # ==================================================================
    # Phase 5.6C: Split overloaded concepts
    # ==================================================================
    logger.info("\n=== Phase 5.6C: Split overloaded concepts ===")

    all_new_concepts = []

    # Get embedding for a chunk
    def get_embedding(chunk_id):
        pts = vs.qdrant.retrieve(
            vs.collection_name,
            ids=[chunk_id],
            with_vectors=True,
        )
        if pts and pts[0].vector:
            return pts[0].vector
        return None

    for concept in overloaded:
        logger.info(f"\nSplitting concept: {concept.name} ({concept.chunk_count} chunks)")
        cid = str(concept.id)

        # Fetch all chunks for this concept from Qdrant
        chunk_data = []
        off = None
        while True:
            pts, off = vs.qdrant.scroll(
                vs.collection_name,
                limit=500,
                offset=off,
                scroll_filter=rest.Filter(must=[
                    rest.FieldCondition(key="concept_id", match=rest.MatchValue(value=cid))
                ]),
                with_vectors=True,
                with_payload=True,
            )
            for pt in pts:
                if pt.vector:
                    chunk_data.append({
                        "id": pt.id,
                        "vector": pt.vector,
                        "payload": pt.payload,
                    })
            if off is None:
                break

        logger.info(f"  Retrieved {len(chunk_data)} chunk embeddings")

        if len(chunk_data) < 5:
            logger.info(f"  Too few chunks to split ({len(chunk_data)}), skipping")
            continue

        # Prepare embedding array
        emb_array = np.array([d["vector"] for d in chunk_data])

        # Normalize
        norms = np.linalg.norm(emb_array, axis=1, keepdims=True)
        norms[norms == 0] = 1.0
        emb_array = emb_array / norms

        # AgglomerativeClustering with distance threshold
        # Max 10 sub-clusters per concept to keep granularity reasonable
        n_samples = len(chunk_data)
        n_clusters_guess = min(max(3, n_samples // 50), 10)

        clustering = AgglomerativeClustering(
            n_clusters=n_clusters_guess,
            metric='cosine',
            linkage='average',
        )
        labels = clustering.fit_predict(emb_array)

        n_actual = len(set(labels))
        logger.info(f"  Created {n_actual} sub-clusters")

        for label in sorted(set(labels)):
            cluster_points = [d for i, d in enumerate(chunk_data) if labels[i] == label]
            logger.info(f"    Sub-cluster {label}: {len(cluster_points)} chunks")
            cluster_texts = []
            for d in cluster_points:
                txt = d["payload"].get("text", "") or d["payload"].get("text_preview", "")
                if txt:
                    cluster_texts.append(txt[:200])

            all_new_concepts.append({
                "chunks": cluster_points,
                "texts": cluster_texts,
                "parent_name": concept.name,
            })

    logger.info(f"\nTotal sub-clusters to name: {len(all_new_concepts)}")

    # Keep overloaded concepts as parent categories (preserves all FK references:
    # mastery_records, learning_events, question_concepts, etc.)
    # Their chunk_count will be updated after sub-concepts are created.
    logger.info("Keeping original overloaded concepts as parent categories")

    # ==================================================================
    # Phase 5.6D: LLM name each sub-cluster
    # ==================================================================
    logger.info("\n=== Phase 5.6D: LLM naming ===")

    domain = "Computer Science"
    subject = db.query(Subject).filter(Subject.id == SUBJECT_ID).first()
    if subject:
        domain = subject.name

    created_concepts = []

    for nc in all_new_concepts:
        # Sample up to 10 representative texts
        sample_texts = nc["texts"][:10]
        if not sample_texts:
            continue
        all_text = "\n\n".join(sample_texts)

        prompt = f"""You are analyzing a cluster of textbook chunks about {domain}.

These chunks all discuss the SAME sub-topic of "{nc['parent_name']}". Identify the specific concept name.

Rules:
- One concept name (2-5 words)
- Specific, not the parent topic name
- Each concept is a teachable sub-topic
- Examples: "Process Scheduling", "Memory Paging", "Deadlock Detection"

CHUNKS:
{all_text[:2500]}

Return JSON: {{"name": "concept name", "description": "2-3 sentence description", "difficulty": 1-5}}"""

        named = None
        for attempt in range(3):
            try:
                async with httpx.AsyncClient(timeout=120.0) as client:
                    res = await client.post(
                        f"{settings.OLLAMA_BASE_URL}/api/generate",
                        json={
                            "model": settings.LLM_MODEL,
                            "prompt": prompt,
                            "options": {"num_predict": 256},
                            "format": "json",
                            "stream": False,
                        }
                    )
                    res.raise_for_status()
                    raw = res.json().get("response", "")
                    parsed = json.loads(raw)
                    name = parsed.get("name", "").strip()
                    desc = parsed.get("description", "").strip()
                    diff = parsed.get("difficulty", 3)
                    if name and len(name) >= 2:
                        named = {"name": name, "description": desc, "difficulty": diff}
                        break
            except Exception as e:
                logger.warning(f"  LLM naming attempt {attempt+1} failed: {e}")
                await asyncio.sleep(2)

        if named:
            # Deduplicate
            all_existing = set()
            for c in db.query(Concept).filter(Concept.subject_id == SUBJECT_ID).all():
                all_existing.add(c.name.lower())
            for cc in created_concepts:
                all_existing.add(cc["name"].lower())

            if named["name"].lower() not in all_existing:
                chunk_ids = [c["id"] for c in nc["chunks"]]
                created_concepts.append({
                    **named,
                    "chunk_ids": chunk_ids,
                })
                logger.info(f"  '{named['name']}' ({len(chunk_ids)} chunks)")
            else:
                # Merge into existing concept
                existing = db.query(Concept).filter(
                    Concept.subject_id == SUBJECT_ID,
                    Concept.name.ilike(named["name"]),
                ).first()
                if existing:
                    chunk_ids = [c["id"] for c in nc["chunks"]]
                    for cid in chunk_ids:
                        vs.qdrant.set_payload(
                            vs.collection_name,
                            payload={"concept_id": str(existing.id)},
                            points=[cid],
                        )
                    existing.chunk_count = (existing.chunk_count or 0) + len(chunk_ids)
                    logger.info(f"  -> merged into '{existing.name}' ({len(chunk_ids)} chunks)")
        else:
            logger.warning(f"  LLM naming FAILED for sub-cluster of {nc['parent_name']}")

        await asyncio.sleep(0.5)

    logger.info(f"\nNew concepts to create: {len(created_concepts)}")

    if not created_concepts:
        logger.info("No new concepts. Rebooting centroids and re-routing.")
        ces.refresh_all_centroids(SUBJECT_ID)
        assigned = ces.backfill_unassigned_chunks(SUBJECT_ID)
        logger.info(f"Backfill: {assigned} chunks assigned")
        db.close()
        return

    # Create Concept rows and tag chunks
    for nc in created_concepts:
        concept = Concept(
            id=uuid.uuid4(),
            name=nc["name"],
            description=nc["description"],
            subject_id=SUBJECT_ID,
            difficulty=nc["difficulty"],
            chunk_count=len(nc["chunk_ids"]),
        )
        db.add(concept)
        db.flush()

        for cid in nc["chunk_ids"]:
            vs.qdrant.set_payload(
                vs.collection_name,
                payload={"concept_id": str(concept.id)},
                points=[cid],
            )

        logger.info(f"  Created: {concept.name} ({len(nc['chunk_ids'])} chunks)")

    db.commit()

    # ==================================================================
    # Phase 5.6E: Recompute centroids + re-route all chunks
    # ==================================================================
    logger.info("\n=== Phase 5.6E: Recompute centroids and re-route ====")
    ces.refresh_all_centroids(SUBJECT_ID)
    assigned = ces.backfill_unassigned_chunks(SUBJECT_ID)
    logger.info(f"Backfill: {assigned} chunks assigned")

    # ==================================================================
    # Final results
    # ==================================================================
    logger.info("\n=== Final Results ===")
    concepts = db.query(Concept).filter(
        Concept.subject_id == SUBJECT_ID
    ).order_by(Concept.chunk_count.desc()).all()

    total = sum(c.chunk_count or 0 for c in concepts)
    logger.info(f"{len(concepts)} concepts, ~{total} total chunks\n")

    for c in concepts:
        pct = 100 * (c.chunk_count or 0) / total if total else 0
        bar = "█" * int(pct // 2)
        logger.info(f"  {c.name:40s} {c.chunk_count or 0:5d} ({pct:5.1f}%) {bar}")

    # Success criteria
    counts = sorted([c.chunk_count or 0 for c in concepts])
    largest = max(c.chunk_count or 0 for c in concepts)
    remaining = db.query(CandidateConcept).filter(
        CandidateConcept.reviewed == False
    ).count()

    logger.info(f"\n=== SUCCESS CRITERIA ===")
    logger.info(f"  50-120 concepts:  {'PASS' if 50 <= len(concepts) <= 120 else 'FAIL'} ({len(concepts)})")
    logger.info(f"  Largest < 150:    {'PASS' if largest < 150 else 'FAIL'} ({largest})")
    logger.info(f"  Candidates < 100: {'PASS' if remaining < 100 else 'FAIL'} ({remaining})")

    db.close()
    logger.info("Phase 5.6 complete.")

if __name__ == "__main__":
    asyncio.run(main())
