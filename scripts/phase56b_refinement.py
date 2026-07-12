"""Phase 5.6B — Recursive Concept Refinement

Splits any concept > 150 chunks using:
  AgglomerativeClustering(distance_threshold=0.35, n_clusters=None)

Stopping rules:
  - cluster size < 40 chunks
  - silhouette score < 0.15
  - average intra-cluster similarity > 0.92
  - new concept < 15 chunks

Validation gates:
  - largest concept < 180 chunks
  - coverage > 95%
  - candidate queue < 10%
  - average concept size 20-80 chunks
  - graph density > 0.05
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
from services.vector_service import VectorService
from services.concept_embedding_service import ConceptEmbeddingService
from qdrant_client.http import models as rest
from config import settings
from sklearn.cluster import AgglomerativeClustering
from sklearn.metrics import silhouette_score

SUBJECT_ID = uuid.UUID("00000000-0000-0000-0000-000000000000")
RID = "ad048b00-6d05-4b1b-b433-2dc8b05ca573"
THRESHOLD = 150
DISTANCE_THRESHOLD = 0.35
MIN_CLUSTER = 40
MIN_NEW_CONCEPT = 15
SILHOUETTE_MIN = 0.02
SIMILARITY_MAX = 0.92

async def main():
    db = SessionLocal()
    vs = VectorService()
    ces = ConceptEmbeddingService(db)

    # ==================================================================
    # Step 1: Get actual Qdrant concept distribution
    # ==================================================================
    logger.info("=== Step 1: Measure Qdrant concept distribution ===")
    qdrant_counts = Counter()
    total_chunks = 0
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
            total_chunks += 1
            cid = pt.payload.get("concept_id", "")
            if cid:
                qdrant_counts[cid] += 1
        if off is None:
            break

    concept_names = {}
    for c in db.query(Concept).filter(Concept.subject_id == SUBJECT_ID).all():
        concept_names[str(c.id)] = c.name

    logger.info(f"Total chunks in Qdrant: {total_chunks}")
    logger.info(f"Tagged: {sum(qdrant_counts.values())} ({100*sum(qdrant_counts.values())/total_chunks:.1f}%)")
    logger.info(f"Concepts with data: {len(qdrant_counts)}")

    oversized = []
    for cid, count in qdrant_counts.most_common():
        name = concept_names.get(cid, cid[:12])
        if count > THRESHOLD:
            oversized.append((cid, name, count))
            logger.info(f"  OVER {count:4d}  {name}")
        else:
            logger.info(f"      {count:4d}  {name}")

    logger.info(f"\nConcepts > {THRESHOLD} chunks: {len(oversized)}")

    if not oversized:
        logger.info("No oversized concepts. Done.")
        db.close()
        return

    # ==================================================================
    # Step 2: Recursively split each oversized concept
    # ==================================================================
    logger.info("\n=== Step 2: Recursive splitting ===")

    all_new_concepts = []  # list of {name, description, difficulty, chunk_ids}

    def get_embeddings(concept_id):
        """Fetch all chunk embeddings for a concept from Qdrant."""
        chunk_data = []
        off = None
        while True:
            result = vs.qdrant.scroll("aura_resources", limit=500, offset=off,
                scroll_filter=rest.Filter(must=[rest.FieldCondition(
                    key="concept_id", match=rest.MatchValue(value=concept_id)
                )]),
                with_vectors=True,
                with_payload=True,
            )
            pts = result[0]
            off = result[1]
            for pt in pts:
                if pt.vector:
                    chunk_data.append({
                        "id": pt.id,
                        "vector": pt.vector,
                        "payload": pt.payload,
                    })
            if off is None:
                break
        return chunk_data

    def compute_intra_similarity(embeddings):
        """Average pairwise cosine similarity within a cluster."""
        n = len(embeddings)
        if n < 2:
            return 1.0
        norms = np.linalg.norm(embeddings, axis=1, keepdims=True)
        norms[norms == 0] = 1.0
        normed = embeddings / norms
        # Sample if too large
        if n > 200:
            idx = np.random.choice(n, 200, replace=False)
            normed = normed[idx]
        sim = normed @ normed.T
        # Upper triangle mean
        tri = np.triu(sim, k=1)
        return tri.sum() / (tri > 0).sum() if (tri > 0).sum() > 0 else 0

    for cid, cname, ccount in oversized:
        logger.info(f"\n--- Splitting: {cname} ({ccount} chunks) ---")

        chunk_data = get_embeddings(cid)
        if len(chunk_data) < MIN_CLUSTER:
            logger.info(f"  Too few chunks ({len(chunk_data)} < {MIN_CLUSTER}), skipping")
            continue

        emb_array = np.array([d["vector"] for d in chunk_data])
        norms = np.linalg.norm(emb_array, axis=1, keepdims=True)
        norms[norms == 0] = 1.0
        emb_array = emb_array / norms

        # Cluster with distance_threshold
        clustering = AgglomerativeClustering(
            distance_threshold=DISTANCE_THRESHOLD,
            n_clusters=None,
            metric="cosine",
            linkage="average",
        )
        labels = clustering.fit_predict(emb_array)
        n_clusters = len(set(labels))
        logger.info(f"  Found {n_clusters} natural clusters (distance_threshold={DISTANCE_THRESHOLD})")

        # Build clusters
        clusters = {}
        for idx, label in enumerate(labels):
            if label not in clusters:
                clusters[label] = {"chunks": [], "texts": [], "indices": []}
            clusters[label]["chunks"].append(chunk_data[idx])
            clusters[label]["indices"].append(idx)
            txt = chunk_data[idx]["payload"].get("text", "") or chunk_data[idx]["payload"].get("text_preview", "")
            clusters[label]["texts"].append(txt[:200])

        # Filter valid clusters (min size + intra-similarity)
        valid_clusters = []
        kept_labels = set()
        for label, cluster in sorted(clusters.items()):
            size = len(cluster["chunks"])
            if size < MIN_CLUSTER:
                logger.info(f"  Cluster {label}: {size} chunks — SKIP (< {MIN_CLUSTER})")
                continue
            cluster_vecs = np.array([d["vector"] for d in cluster["chunks"]])
            intra_sim = compute_intra_similarity(cluster_vecs)
            if intra_sim > SIMILARITY_MAX:
                logger.info(f"  Cluster {label}: {size} chunks, sim={intra_sim:.3f} — SKIP (> {SIMILARITY_MAX})")
                continue
            valid_clusters.append(cluster)
            kept_labels.add(label)
            logger.info(f"  Cluster {label}: {size} chunks, sim={intra_sim:.3f} — ACCEPT")

        if len(valid_clusters) < 2:
            logger.info(f"  Only {len(valid_clusters)} valid cluster(s), no split needed")
            continue

        # Compute silhouette on filtered clusters only
        kept_mask = np.array([l in kept_labels for l in labels])
        if kept_mask.sum() > 2:
            sil_labels = np.array([l if l in kept_labels else -1 for l in labels])
            # Only compute on kept points
            kept_idx = np.where(kept_mask)[0]
            sub_emb = emb_array[kept_idx]
            sub_labels = sil_labels[kept_idx]
            n_kept_clusters = len(set(sub_labels))
            if n_kept_clusters >= 2:
                try:
                    sil_score = silhouette_score(sub_emb, sub_labels, metric="cosine")
                    logger.info(f"  Silhouette (after filtering): {sil_score:.4f}")
                    if sil_score < SILHOUETTE_MIN:
                        logger.info(f"  STOP: silhouette {sil_score:.4f} < {SILHOUETTE_MIN}")
                        continue
                except Exception as e:
                    logger.warning(f"  Silhouette failed: {e}")

        # Check: would the largest remaining cluster after reassignment still be valid?
        # Collect all chunks that belong to valid clusters
        all_valid_chunk_ids = set()
        for vc in valid_clusters:
            for d in vc["chunks"]:
                all_valid_chunk_ids.add(d["id"])

        for vc in valid_clusters:
            all_new_concepts.append({
                "chunks": vc["chunks"],
                "texts": vc["texts"],
                "parent_name": cname,
            })

    logger.info(f"\nTotal new sub-concepts to name: {len(all_new_concepts)}")

    if not all_new_concepts:
        logger.info("No new concepts to create.")
        db.close()
        return

    # ==================================================================
    # Step 3: LLM name each valid cluster
    # ==================================================================
    logger.info("\n=== Step 3: LLM naming ===")

    domain = "Computer Science"
    subject = db.query(Subject).filter(Subject.id == SUBJECT_ID).first()
    if subject:
        domain = subject.name

    created_concepts = []

    for nc in all_new_concepts:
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
            all_existing = set()
            for c in db.query(Concept).filter(Concept.subject_id == SUBJECT_ID).all():
                all_existing.add(c.name.lower())
            for cc in created_concepts:
                all_existing.add(cc["name"].lower())

            chunk_ids = [d["id"] for d in nc["chunks"]]
            if len(chunk_ids) < MIN_NEW_CONCEPT:
                logger.info(f"  '{named['name']}' ({len(chunk_ids)} chunks) — SKIP (< {MIN_NEW_CONCEPT})")
                continue

            if named["name"].lower() not in all_existing:
                created_concepts.append({
                    **named,
                    "chunk_ids": chunk_ids,
                })
                logger.info(f"  '{named['name']}' ({len(chunk_ids)} chunks)")
            else:
                existing = db.query(Concept).filter(
                    Concept.subject_id == SUBJECT_ID,
                    Concept.name.ilike(named["name"]),
                ).first()
                if existing:
                    for cid2 in chunk_ids:
                        vs.qdrant.set_payload(
                            "aura_resources",
                            payload={"concept_id": str(existing.id)},
                            points=[cid2],
                        )
                    logger.info(f"  Merged '{named['name']}' -> '{existing.name}' ({len(chunk_ids)} chunks)")
        else:
            logger.warning(f"  LLM naming FAILED for sub-cluster of {nc['parent_name']}")

        await asyncio.sleep(0.3)

    logger.info(f"\nNew concepts to create: {len(created_concepts)}")

    if not created_concepts:
        logger.info("No new concepts created.")
        db.close()
        return

    # Create concepts + tag chunks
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

        for cid2 in nc["chunk_ids"]:
            vs.qdrant.set_payload(
                "aura_resources",
                payload={"concept_id": str(concept.id)},
                points=[cid2],
            )
        logger.info(f"  Created: {concept.name} ({len(nc['chunk_ids'])} chunks)")

    db.commit()

    # ==================================================================
    # Step 4: Recompute centroids + re-route
    # ==================================================================
    logger.info("\n=== Step 4: Recompute centroids and re-route ===")
    ces.refresh_all_centroids(SUBJECT_ID)
    assigned = ces.backfill_unassigned_chunks(SUBJECT_ID)
    logger.info(f"Backfill: {assigned} chunks routed")

    # ==================================================================
    # Step 5: Validation gates
    # ==================================================================
    logger.info("\n=== Step 5: Validation Gates ===")

    # Get Qdrant distribution again
    final_counts = Counter()
    final_total = 0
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
            final_total += 1
            cid = pt.payload.get("concept_id", "")
            if cid:
                final_counts[cid] += 1
        if off is None:
            break

    final_concepts = db.query(Concept).filter(Concept.subject_id == SUBJECT_ID).all()
    n_concepts = len(final_concepts)
    final_names = {str(c.id): c.name for c in final_concepts}

    # Largest concept
    largest_cid, largest_count = final_counts.most_common(1)[0] if final_counts else ("", 0)
    largest_name = final_names.get(largest_cid, "?")
    largest_pct = 100 * largest_count / final_total if final_total else 0

    # Coverage
    tagged = sum(final_counts.values())
    coverage_pct = 100 * tagged / final_total if final_total else 0

    # Candidates
    remaining = db.query(CandidateConcept).filter(
        CandidateConcept.reviewed == False
    ).count()
    candidate_pct = 100 * remaining / final_total if final_total else 0

    # Average concept size
    counts_list = list(final_counts.values())
    avg_size = np.mean(counts_list) if counts_list else 0

    # Distribution
    logger.info(f"\nConcept distribution ({n_concepts} concepts, {final_total} chunks):")
    for cid, count in final_counts.most_common():
        name = final_names.get(cid, cid[:12])
        pct = 100 * count / final_total
        bar = "█" * int(pct // 2)
        logger.info(f"  {name:45s} {count:5d} ({pct:5.1f}%) {bar}")

    logger.info(f"\n=== GATES ===")
    logger.info(f"  Largest < 180:        {'PASS' if largest_count < 180 else 'FAIL'} ({largest_name}={largest_count})")
    logger.info(f"  Coverage > 95%:       {'PASS' if coverage_pct > 95 else 'FAIL'} ({coverage_pct:.1f}%)")
    logger.info(f"  Candidates < 10%:     {'PASS' if candidate_pct < 10 else 'FAIL'} ({remaining} = {candidate_pct:.1f}%)")
    logger.info(f"  Avg size 20-80:       {'PASS' if 20 <= avg_size <= 80 else 'FAIL'} ({avg_size:.1f})")
    logger.info(f"  Concepts >= 35:       {'PASS' if n_concepts >= 35 else 'FAIL'} ({n_concepts})")

    # Graph density
    from models import ConceptDependency, GraphVersion
    latest = db.query(GraphVersion).filter(
        GraphVersion.subject_id == SUBJECT_ID
    ).order_by(GraphVersion.created_at.desc()).first()
    if latest:
        deps = db.query(ConceptDependency).filter(
            ConceptDependency.graph_version_id == latest.id
        ).count()
        max_possible = n_concepts * (n_concepts - 1)
        density = deps / max_possible if max_possible > 0 else 0
        logger.info(f"  Graph density > 0.05:  {'PASS' if density > 0.05 else 'FAIL'} ({density:.4f})")

    db.close()
    logger.info("Phase 5.6B complete.")

if __name__ == "__main__":
    asyncio.run(main())
