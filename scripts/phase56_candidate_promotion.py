"""Phase 5.6: Candidate Concept Promotion

1. Fetch candidate chunk embeddings from Qdrant
2. Cluster with HDBSCAN (cosine distance)
3. LLM-name each cluster
4. Create Concept rows + tag chunks + build centroids
5. Re-route remaining unassigned chunks
6. Measure graph quality
"""
import asyncio, uuid, json, logging, sys, os
import numpy as np
from datetime import datetime, timezone
from collections import Counter

sys.path.insert(0, os.path.join(os.path.dirname(__file__), 'apps/backend'))
logging.basicConfig(level=logging.INFO, format='%(asctime)s [%(levelname)s] %(message)s')
logger = logging.getLogger(__name__)

import httpx
from database import SessionLocal
from models import CandidateConcept, Concept, Resource, ResourceChunk, Subject
from services.vector_service import VectorService
from services.concept_embedding_service import ConceptEmbeddingService
from services.graph_service import GraphService
from qdrant_client.http import models as rest
from config import settings
import hdbscan

SUBJECT_ID = uuid.UUID("00000000-0000-0000-0000-000000000000")

async def main():
    db = SessionLocal()
    vs = VectorService()
    ces = ConceptEmbeddingService(db)
    
    subject = db.query(Subject).filter(Subject.id == SUBJECT_ID).first()
    domain = subject.name if subject else "Computer Science"

    # ------------------------------------------------------------------
    # Step 1: Fetch candidate chunks + their embeddings
    # ------------------------------------------------------------------
    logger.info("=== Step 1: Fetch candidate chunk embeddings ===")
    candidates = db.query(CandidateConcept).filter(
        CandidateConcept.reviewed == False
    ).all()
    logger.info(f"Total unreviewed candidates: {len(candidates)}")

    if not candidates:
        logger.info("No candidates to promote. Done.")
        db.close()
        return

    # Deduplicate by chunk_id
    seen = set()
    unique_candidates = []
    for c in candidates:
        if str(c.chunk_id) not in seen:
            seen.add(str(c.chunk_id))
            unique_candidates.append(c)
    logger.info(f"Unique candidate chunks: {len(unique_candidates)}")

    # Fetch embeddings from Qdrant
    chunk_ids = [str(c.chunk_id) for c in unique_candidates]
    chunk_embeddings = []
    valid_chunks = []

    # Batch retrieve from Qdrant (max 100 per call)
    batch_size = 100
    for i in range(0, len(chunk_ids), batch_size):
        batch_ids = chunk_ids[i:i+batch_size]
        pts = vs.qdrant.retrieve(
            collection_name=vs.collection_name,
            ids=batch_ids,
            with_vectors=True,
            with_payload=True,
        )
        for pt in pts:
            if pt.vector:
                chunk_embeddings.append(pt.vector)
                valid_chunks.append({
                    "id": pt.id,
                    "payload": pt.payload,
                })

    logger.info(f"Retrieved {len(chunk_embeddings)} embeddings from Qdrant")

    if len(chunk_embeddings) < 10:
        logger.warning("Too few embeddings to cluster. Skipping.")
        db.close()
        return

    # ------------------------------------------------------------------
    # Step 2: Cluster with HDBSCAN
    # ------------------------------------------------------------------
    logger.info("=== Step 2: Cluster embeddings with HDBSCAN ===")
    emb_array = np.array(chunk_embeddings)

    # Normalize to unit vectors so Euclidean distance ≈ cosine distance
    norms = np.linalg.norm(emb_array, axis=1, keepdims=True)
    norms[norms == 0] = 1.0
    emb_array = emb_array / norms

    # HDBSCAN with euclidean on L2-normalized vectors == cosine distance
    # min_cluster_size=5: at least 5 chunks per concept
    # min_samples=2: slightly conservative on noise
    clusterer = hdbscan.HDBSCAN(
        min_cluster_size=5,
        min_samples=2,
        metric='euclidean',
        cluster_selection_epsilon=0.25,
        prediction_data=True,
    )
    labels = clusterer.fit_predict(emb_array)

    n_clusters = len(set(labels)) - (1 if -1 in labels else 0)
    n_noise = list(labels).count(-1)
    logger.info(f"Clusters found: {n_clusters}  Noise points: {n_noise}")

    cluster_sizes = Counter(labels)
    for label, size in sorted(cluster_sizes.items()):
        if label == -1:
            logger.info(f"  Noise: {size} points")
        else:
            logger.info(f"  Cluster {label}: {size} points")

    if n_clusters == 0:
        logger.warning("No clusters found. Try lowering min_cluster_size.")
        db.close()
        return

    # ------------------------------------------------------------------
    # Step 3: LLM-name each cluster
    # ------------------------------------------------------------------
    logger.info("=== Step 3: LLM naming ===")

    cluster_data = {}
    for idx, label in enumerate(labels):
        if label == -1:
            continue
        if label not in cluster_data:
            cluster_data[label] = {"texts": [], "chunk_ids": []}
        text = valid_chunks[idx]["payload"].get("text", "") or valid_chunks[idx]["payload"].get("text_preview", "")
        cluster_data[label]["texts"].append(text[:300])
        cluster_data[label]["chunk_ids"].append(valid_chunks[idx]["id"])

    new_concepts = []

    for label, data in cluster_data.items():
        # Sample up to 5 representative chunks for the LLM
        sample_texts = data["texts"][:5]
        all_text = "\n\n".join(sample_texts)

        prompt = f"""You are analyzing a cluster of textbook chunks about {domain}.

These chunks all discuss the SAME topic. Identify the single concept name.

Rules:
- Exactly one concept name (3-5 words max)
- Specific, not broad (not "Computer Science", not "Algorithms")
- Each concept is a teachable topic
- Follow existing pattern: "Process Scheduling", "Memory Management", "Deadlock"

CHUNKS:
{all_text[:2000]}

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
                            "keep_alive": "24h",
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
                logger.warning(f"LLM naming attempt {attempt+1} failed: {e}")
                await asyncio.sleep(1)

        if named:
            # Deduplicate against existing concepts and newly created ones
            all_concept_names = set()
            for c in db.query(Concept).filter(Concept.subject_id == SUBJECT_ID).all():
                all_concept_names.add(c.name.lower())
            for nc in new_concepts:
                all_concept_names.add(nc["name"].lower())

            if named["name"].lower() not in all_concept_names:
                new_concepts.append({
                    **named,
                    "chunk_ids": data["chunk_ids"],
                })
                logger.info(f"  Cluster {label}: -> '{named['name']}' ({len(data['chunk_ids'])} chunks)")
            else:
                logger.info(f"  Cluster {label}: -> '{named['name']}' DUPLICATE, merging")
                # Tag to existing concept instead
                existing = db.query(Concept).filter(
                    Concept.subject_id == SUBJECT_ID,
                    Concept.name.ilike(named["name"]),
                ).first()
                if existing:
                    for cid in data["chunk_ids"]:
                        vs.qdrant.set_payload(
                            collection_name=vs.collection_name,
                            payload={"concept_id": str(existing.id)},
                            points=[cid],
                        )
                    existing.chunk_count = (existing.chunk_count or 0) + len(data["chunk_ids"])
                    logger.info(f"    Merged {len(data['chunk_ids'])} chunks into {existing.name}")
        else:
            logger.warning(f"  Cluster {label}: LLM naming failed after 3 attempts")

        await asyncio.sleep(0.3)

    logger.info(f"New concepts to create: {len(new_concepts)}")

    if not new_concepts:
        logger.info("No new concepts to create.")
        db.commit()
        db.close()
        return

    # ------------------------------------------------------------------
    # Step 4: Create Concept rows + tag chunks + build centroids
    # ------------------------------------------------------------------
    logger.info("=== Step 4: Create concepts and tag chunks ===")

    created_concepts = []
    for nc in new_concepts:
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

        # Tag chunks in Qdrant
        for cid in nc["chunk_ids"]:
            vs.qdrant.set_payload(
                collection_name=vs.collection_name,
                payload={"concept_id": str(concept.id)},
                points=[cid],
            )

        created_concepts.append(concept)
        logger.info(f"  Created concept: {concept.name} ({len(nc['chunk_ids'])} chunks)")

    db.commit()
    logger.info(f"Created {len(created_concepts)} new concepts")

    # Mark candidates as reviewed
    all_promoted_ids = set()
    for nc in new_concepts:
        for cid in nc["chunk_ids"]:
            all_promoted_ids.add(cid)
    
    for candidate in candidates:
        if str(candidate.chunk_id) in all_promoted_ids:
            candidate.reviewed = True
    db.commit()

    # Build centroids for all concepts
    logger.info("Building centroids for all concepts...")
    ces.refresh_all_centroids(SUBJECT_ID)

    # ------------------------------------------------------------------
    # Step 5: Re-route remaining unassigned chunks
    # ------------------------------------------------------------------
    logger.info("=== Step 5: Re-route remaining unassigned chunks ===")
    ces.refresh_all_centroids(SUBJECT_ID)
    assigned = ces.backfill_unassigned_chunks(SUBJECT_ID)
    logger.info(f"Backfill assigned: {assigned} chunks")

    # ------------------------------------------------------------------
    # Step 6: Measure results
    # ------------------------------------------------------------------
    logger.info("=== Step 6: Results ===")

    concepts = db.query(Concept).filter(Concept.subject_id == SUBJECT_ID).all()
    total_concepts = len(concepts)
    logger.info(f"Total concepts: {total_concepts}")

    # Tagged chunk coverage
    rid = "ad048b00-6d05-4b1b-b433-2dc8b05ca573"
    with_cid = 0; total_chunks = 0; off = None
    concept_chunk_counts = Counter()
    while True:
        pts, off = vs.qdrant.scroll("aura_resources", limit=100, offset=off,
            scroll_filter=rest.Filter(must=[rest.FieldCondition(
                key="resource_id", match=rest.MatchValue(value=rid)
            )])
        )
        for pt in pts:
            total_chunks += 1
            cid = pt.payload.get('concept_id', '')
            if cid:
                with_cid += 1
                concept_chunk_counts[cid] += 1
        if off is None: break

    coverage_pct = 100 * with_cid / total_chunks if total_chunks else 0
    logger.info(f"Coverage: {with_cid}/{total_chunks} ({coverage_pct:.1f}%)")

    # Dominant concept check
    if concept_chunk_counts:
        top_concept_id = concept_chunk_counts.most_common(1)[0][0]
        top_count = concept_chunk_counts.most_common(1)[0][1]
        top_pct = 100 * top_count / total_chunks
        top_name = db.query(Concept).filter(Concept.id == top_concept_id).first()
        top_label = top_name.name if top_name else top_concept_id[:12]
        logger.info(f"Dominant concept: {top_label} ({top_count}/{total_chunks} = {top_pct:.1f}%)")

    # Candidate queue remaining
    remaining_candidates = db.query(CandidateConcept).filter(
        CandidateConcept.reviewed == False
    ).count()
    logger.info(f"Remaining candidates: {remaining_candidates}")

    # Concept distribution
    logger.info("\nConcept distribution:")
    for c in sorted(concepts, key=lambda x: -(x.chunk_count or 0)):
        pct = 100 * (c.chunk_count or 0) / total_chunks if total_chunks else 0
        bar = "█" * int(pct // 2)
        logger.info(f"  {c.name:40s} {c.chunk_count:5d} ({pct:4.1f}%) {bar}")

    # Graph quality metrics
    from models import ConceptDependency, GraphVersion
    latest_version = db.query(GraphVersion).filter(
        GraphVersion.subject_id == SUBJECT_ID
    ).order_by(GraphVersion.created_at.desc()).first()
    
    if latest_version:
        deps = db.query(ConceptDependency).filter(
            ConceptDependency.graph_version_id == latest_version.id
        ).count()
        max_possible = total_concepts * (total_concepts - 1)
        density = deps / max_possible if max_possible > 0 else 0
        logger.info(f"Graph: {total_concepts} nodes, {deps} edges, density={density:.4f}")

    # Success criteria
    logger.info("\n=== SUCCESS CRITERIA ===")
    logger.info(f"  Concepts > 100: {'PASS' if total_concepts > 100 else 'FAIL'} ({total_concepts})")
    logger.info(f"  Coverage > 95%: {'PASS' if coverage_pct > 95 else 'FAIL'} ({coverage_pct:.1f}%)")
    logger.info(f"  Candidates < 10% of chunks: {'PASS' if remaining_candidates < 0.1 * total_chunks else 'FAIL'} ({remaining_candidates}/{total_chunks})")
    logger.info(f"  No dominant > 15%: {'PASS' if top_pct <= 15 else 'FAIL'} ({top_pct:.1f}%)")
    if latest_version:
        logger.info(f"  Graph density > 0.05: {'PASS' if density > 0.05 else 'FAIL'} ({density:.4f})")

    db.close()
    logger.info("Phase 5.6 complete.")

if __name__ == "__main__":
    asyncio.run(main())
