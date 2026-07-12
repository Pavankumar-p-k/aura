"""Phase 5.6C — Concept Stabilization

Goals:
  - Split concepts > 100 chunks (distance_threshold=0.30)
  - Build graph via chunk co-occurrence
  - Compute centrality metrics
  - Validate gates for Exam Intelligence readiness
"""
import asyncio, uuid, json, logging, sys, os
import numpy as np
from collections import Counter, defaultdict

sys.path.insert(0, os.path.join(os.path.dirname(__file__), 'apps/backend'))
logging.basicConfig(level=logging.INFO, format='%(asctime)s [%(levelname)s] %(message)s')
logger = logging.getLogger(__name__)

import httpx, networkx as nx
from database import SessionLocal
from models import CandidateConcept, Concept, Subject, ConceptDependency, GraphVersion
from services.vector_service import VectorService
from services.concept_embedding_service import ConceptEmbeddingService
from qdrant_client.http import models as rest
from config import settings
from sklearn.cluster import AgglomerativeClustering
from sklearn.metrics import silhouette_score

SUBJECT_ID = uuid.UUID("00000000-0000-0000-0000-000000000000")
RID = "ad048b00-6d05-4b1b-b433-2dc8b05ca573"
SPLIT_THRESHOLD = 100
DIST_THRESHOLD = 0.30
MIN_CLUSTER = 40
SILHOUETTE_MIN = 0.02
SIMILARITY_MAX = 0.92
MIN_NEW_CONCEPT = 15
CO_OCCUR_WINDOW = 3

async def main():
    db = SessionLocal()
    vs = VectorService()
    ces = ConceptEmbeddingService(db)

    # ==================================================================
    # Step 1: Qdrant concept distribution
    # ==================================================================
    logger.info("=== Step 1: Qdrant concept distribution ===")
    qdrant_counts = Counter()
    chunk_pages = {}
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
            chunk_pages[pt.id] = {
                "page": pt.payload.get("page_number", 0),
                "concept_id": cid,
                "resource_id": pt.payload.get("resource_id", ""),
            }
        if off is None:
            break

    cnames = {}
    for c in db.query(Concept).filter(Concept.subject_id == SUBJECT_ID).all():
        cnames[str(c.id)] = c.name

    logger.info(f"Total: {total_chunks} chunks, {len(qdrant_counts)} concepts with data")
    oversized = [(cid, cnames.get(cid, cid[:12]), cnt)
                 for cid, cnt in qdrant_counts.most_common() if cnt > SPLIT_THRESHOLD]
    for cid, name, cnt in sorted(oversized, key=lambda x: -x[2]):
        logger.info(f"  OVER {cnt:4d}  {name}")
    for cid, cnt in qdrant_counts.most_common():
        if cnt <= SPLIT_THRESHOLD:
            break

    # ==================================================================
    # Step 2: Split oversized concepts
    # ==================================================================
    if oversized:
        logger.info(f"\n=== Step 2: Split {len(oversized)} concepts > {SPLIT_THRESHOLD} ===")
    else:
        logger.info("\nNo concepts > 100 to split.")

    created_new = 0

    for cid, cname, ccount in oversized:
        logger.info(f"\n--- {cname} ({ccount}) ---")

        chunk_data = []
        off = None
        while True:
            result = vs.qdrant.scroll("aura_resources", limit=500, offset=off,
                scroll_filter=rest.Filter(must=[rest.FieldCondition(
                    key="concept_id", match=rest.MatchValue(value=cid)
                )]),
                with_vectors=True, with_payload=True,
            )
            pts = result[0]
            off = result[1]
            for pt in pts:
                if pt.vector:
                    chunk_data.append({"id": pt.id, "vector": pt.vector, "payload": pt.payload})
            if off is None:
                break

        if len(chunk_data) < MIN_CLUSTER:
            continue

        arr = np.array([d["vector"] for d in chunk_data])
        norms = np.linalg.norm(arr, axis=1, keepdims=True)
        norms[norms == 0] = 1.0
        arr = arr / norms

        clustering = AgglomerativeClustering(
            distance_threshold=DIST_THRESHOLD, n_clusters=None,
            metric="cosine", linkage="average",
        )
        labels = clustering.fit_predict(arr)
        logger.info(f"  {len(set(labels))} clusters")

        def intra_sim(vecs):
            n = len(vecs)
            if n < 2:
                return 1.0
            ns = np.linalg.norm(vecs, axis=1, keepdims=True)
            ns[ns == 0] = 1.0
            v = vecs / ns
            if n > 200:
                idx = np.random.choice(n, 200, replace=False)
                v = v[idx]
            s = v @ v.T
            t = np.triu(s, k=1)
            return t.sum() / (t > 0).sum() if (t > 0).sum() > 0 else 0

        clusters = {}
        for idx, label in enumerate(labels):
            clusters.setdefault(label, {"chunks": [], "texts": []})
            clusters[label]["chunks"].append(chunk_data[idx])
            txt = chunk_data[idx]["payload"].get("text", "") or chunk_data[idx]["payload"].get("text_preview", "")
            clusters[label]["texts"].append(txt[:200])

        valid = []
        kept = set()
        for label, cl in sorted(clusters.items()):
            sz = len(cl["chunks"])
            if sz < MIN_CLUSTER:
                continue
            vecs = np.array([d["vector"] for d in cl["chunks"]])
            sim = intra_sim(vecs)
            if sim > SIMILARITY_MAX:
                continue
            valid.append(cl)
            kept.add(label)
            logger.info(f"  C{label}: {sz} chunks, sim={sim:.3f} — ACCEPT")

        if len(valid) < 2:
            logger.info(f"  Only {len(valid)} valid cluster(s), skipped")
            continue

        # Silhouette on filtered
        kept_mask = np.array([l in kept for l in labels])
        if kept_mask.sum() > 2:
            kept_idx = np.where(kept_mask)[0]
            sub_arr = arr[kept_idx]
            sub_lbl = np.array([labels[i] for i in kept_idx])
            nk = len(set(sub_lbl))
            if nk >= 2:
                try:
                    sil = silhouette_score(sub_arr, sub_lbl, metric="cosine")
                    logger.info(f"  Silhouette: {sil:.4f}")
                    if sil < SILHOUETTE_MIN:
                        logger.info(f"  STOP: silhouette {sil:.4f} < {SILHOUETTE_MIN}")
                        continue
                except Exception as e:
                    logger.warning(f"  Silhouette failed: {e}")

        # LLM name each valid cluster
        domain = "Computer Science"
        subj = db.query(Subject).filter(Subject.id == SUBJECT_ID).first()
        if subj:
            domain = subj.name

        for cl in valid:
            texts = cl["texts"][:10]
            if not texts:
                continue
            all_t = "\n\n".join(texts)
            prompt = f"""You are analyzing a cluster of textbook chunks about {domain}.

These chunks all discuss the SAME sub-topic of "{cname}". Identify the specific concept name.

Rules:
- One concept name (2-5 words)
- Specific, not the parent topic
- Each concept is a teachable sub-topic
- Examples: "Process Scheduling", "Memory Paging", "Deadlock Detection"

CHUNKS:
{all_t[:2500]}

Return JSON: {{"name": "concept name", "description": "2-3 sentence description", "difficulty": 1-5}}"""

            named = None
            for attempt in range(3):
                try:
                    async with httpx.AsyncClient(timeout=120.0) as client:
                        res = await client.post(
                            f"{settings.OLLAMA_BASE_URL}/api/generate",
                            json={"model": settings.LLM_MODEL, "prompt": prompt,
                                  "options": {"num_predict": 256}, "format": "json", "stream": False},
                        )
                        res.raise_for_status()
                        parsed = json.loads(res.json().get("response", ""))
                        name = parsed.get("name", "").strip()
                        desc = parsed.get("description", "").strip()
                        diff = parsed.get("difficulty", 3)
                        if name and len(name) >= 2:
                            named = {"name": name, "description": desc, "difficulty": diff}
                            break
                except Exception as e:
                    logger.warning(f"  LLM attempt {attempt+1} failed: {e}")
                    await asyncio.sleep(2)

            if not named:
                continue

            existing_names = set()
            for c in db.query(Concept).filter(Concept.subject_id == SUBJECT_ID).all():
                existing_names.add(c.name.lower())

            chunk_ids = [d["id"] for d in cl["chunks"]]
            if len(chunk_ids) < MIN_NEW_CONCEPT:
                continue

            if named["name"].lower() not in existing_names:
                concept = Concept(
                    id=uuid.uuid4(), name=named["name"], description=named.get("description", ""),
                    subject_id=SUBJECT_ID, difficulty=named.get("difficulty", 3),
                    chunk_count=len(chunk_ids),
                )
                db.add(concept)
                db.flush()
                for cid2 in chunk_ids:
                    vs.qdrant.set_payload("aura_resources",
                        payload={"concept_id": str(concept.id)}, points=[cid2])
                created_new += 1
                logger.info(f"  Created: {concept.name} ({len(chunk_ids)})")
            else:
                existing = db.query(Concept).filter(
                    Concept.subject_id == SUBJECT_ID,
                    Concept.name.ilike(named["name"]),
                ).first()
                if existing:
                    for cid2 in chunk_ids:
                        vs.qdrant.set_payload("aura_resources",
                            payload={"concept_id": str(existing.id)}, points=[cid2])
                    existing.chunk_count = (existing.chunk_count or 0) + len(chunk_ids)
                    logger.info(f"  Merged -> {existing.name} ({len(chunk_ids)})")

            await asyncio.sleep(0.3)

        db.commit()

    if created_new:
        logger.info(f"\nCreated {created_new} new concepts")

    # ==================================================================
    # Step 3: Recompute centroids + backfill
    # ==================================================================
    logger.info("\n=== Step 3: Centroids + backfill ===")
    ces.refresh_all_centroids(SUBJECT_ID)
    assigned = ces.backfill_unassigned_chunks(SUBJECT_ID)
    logger.info(f"Backfill: {assigned} chunks routed")

    # ==================================================================
    # Step 4: Build co-occurrence graph
    # ==================================================================
    logger.info("\n=== Step 4: Build co-occurrence graph ===")

    G = nx.Graph()

    # Get all chunks sorted by page
    all_chunks = []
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
            cid = pt.payload.get("concept_id", "")
            if cid and cid in cnames:
                all_chunks.append({
                    "id": pt.id,
                    "concept_id": cid,
                    "page": pt.payload.get("page_number", 0),
                })
        if off is None:
            break

    # Sort by page
    all_chunks.sort(key=lambda x: x["page"])

    # Sliding window co-occurrence
    edge_weights = defaultdict(int)
    for i in range(len(all_chunks)):
        ci = all_chunks[i]["concept_id"]
        for j in range(i+1, min(i+CO_OCCUR_WINDOW+1, len(all_chunks))):
            cj = all_chunks[j]["concept_id"]
            if ci != cj:
                edge = tuple(sorted((ci, cj)))
                edge_weights[edge] += 1

    # Add edges to graph
    n_concepts_graph = len(set(cnames.keys()) & set(qdrant_counts.keys()))
    for (ca, cb), weight in edge_weights.items():
        if ca in cnames and cb in cnames:
            G.add_edge(ca, cb, weight=weight)

    logger.info(f"Graph: {G.number_of_nodes()} nodes, {G.number_of_edges()} edges")
    logger.info(f"Edges with weight >= 2: {sum(1 for w in edge_weights.values() if w >= 2)}")

    # ==================================================================
    # Step 5: Compute centrality
    # ==================================================================
    logger.info("\n=== Step 5: Centrality metrics ===")

    if G.number_of_nodes() >= 2:
        degree = nx.degree_centrality(G)
        try:
            betweenness = nx.betweenness_centrality(G, weight="weight", normalized=True)
        except:
            betweenness = nx.betweenness_centrality(G, normalized=True)
        try:
            pagerank = nx.pagerank(G, weight="weight")
        except:
            pagerank = nx.pagerank(G)

        # Top 20 by pagerank
        logger.info("Top 20 concepts by PageRank:")
        for cid, pr in sorted(pagerank.items(), key=lambda x: -x[1])[:20]:
            name = cnames.get(cid, cid[:12])
            cnt = qdrant_counts.get(cid, 0)
            deg = degree.get(cid, 0)
            bt = betweenness.get(cid, 0)
            logger.info(f"  {name:40s} cnt={cnt:4d}  pr={pr:.4f}  deg={deg:.4f}  bt={bt:.4f}")
    else:
        logger.warning("Graph too small for centrality computation")
        degree = {}
        betweenness = {}
        pagerank = {}

    # ==================================================================
    # Step 6: Validation report
    # ==================================================================
    logger.info("\n=== Step 6: Validation Gates ===")

    # Re-measure Qdrant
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

    n_concepts_total = db.query(Concept).filter(Concept.subject_id == SUBJECT_ID).count()
    tagged = sum(final_counts.values())
    coverage = 100 * tagged / final_total if final_total else 0
    largest_cid, largest_cnt = final_counts.most_common(1)[0] if final_counts else ("", 0)
    largest_nm = cnames.get(largest_cid, "?")
    candidates = db.query(CandidateConcept).filter(CandidateConcept.reviewed == False).count()
    cand_pct = 100 * candidates / final_total if final_total else 0
    counts_list = list(final_counts.values())
    avg_sz = np.mean(counts_list) if counts_list else 0
    graph_density = nx.density(G) if G.number_of_nodes() > 1 else 0

    logger.info(f"\n{'='*60}")
    logger.info(f"CONCEPT STABILIZATION REPORT")
    logger.info(f"{'='*60}")
    logger.info(f"")
    logger.info(f"  Concepts (Postgres): {n_concepts_total}")
    logger.info(f"  Concepts (with data): {len(final_counts)}")
    logger.info(f"  Total chunks: {final_total}")
    logger.info(f"  Tagged chunks: {tagged} ({coverage:.1f}%)")
    logger.info(f"  Largest concept: {largest_nm} = {largest_cnt} ({100*largest_cnt/final_total:.1f}%)")
    logger.info(f"  Candidate queue: {candidates} ({cand_pct:.1f}%)")
    logger.info(f"  Avg concept size: {avg_sz:.1f}")
    logger.info(f"  Graph nodes: {G.number_of_nodes()}")
    logger.info(f"  Graph edges: {G.number_of_edges()}")
    logger.info(f"  Graph density: {graph_density:.4f}")
    logger.info(f"")

    # Distribution
    logger.info("Concept distribution:")
    for cid, cnt in final_counts.most_common():
        nm = cnames.get(cid, cid[:12])
        pct = 100 * cnt / final_total
        bar = "█" * int(pct // 2)
        logger.info(f"  {nm:45s} {cnt:5d} ({pct:5.1f}%) {bar}")

    logger.info(f"\n{'='*60}")
    logger.info(f"GATES")
    logger.info(f"{'='*60}")
    g1 = n_concepts_total >= 60
    g2 = largest_cnt <= 100
    g3 = graph_density > 0.05
    g4 = candidates <= 300
    g5 = coverage > 95
    all_pass = g1 and g2 and g3 and g4 and g5

    logger.info(f"  Concepts >= 60:         {'PASS' if g1 else 'FAIL'} ({n_concepts_total})")
    logger.info(f"  Largest <= 100:         {'PASS' if g2 else 'FAIL'} ({largest_cnt})")
    logger.info(f"  Graph density > 0.05:    {'PASS' if g3 else 'FAIL'} ({graph_density:.4f})")
    logger.info(f"  Candidates <= 300:      {'PASS' if g4 else 'FAIL'} ({candidates})")
    logger.info(f"  Coverage > 95%:         {'PASS' if g5 else 'FAIL'} ({coverage:.1f}%)")
    logger.info(f"")
    logger.info(f"  OVERALL: {'PASS - Ready for Exam Intelligence' if all_pass else 'FAIL - Continue refinement'}")

    # Generate report files
    report = f"""# Concept Stabilization Report

## Metrics
- **Concepts:** {n_concepts_total} (target: >= 60)
- **Largest concept:** {largest_nm} = {largest_cnt} chunks (target: <= 100)
- **Coverage:** {coverage:.1f}% (target: > 95%)
- **Candidates:** {candidates} ({cand_pct:.1f}%) (target: <= 300)
- **Graph nodes:** {G.number_of_nodes()}
- **Graph edges:** {G.number_of_edges()}
- **Graph density:** {graph_density:.4f} (target: > 0.05)
- **Avg concept size:** {avg_sz:.1f}

## Gates
| Gate | Result |
|------|--------|
| Concepts >= 60 | {'PASS' if g1 else 'FAIL'} ({n_concepts_total}) |
| Largest <= 100 | {'PASS' if g2 else 'FAIL'} ({largest_cnt}) |
| Graph density > 0.05 | {'PASS' if g3 else 'FAIL'} ({graph_density:.4f}) |
| Candidates <= 300 | {'PASS' if g4 else 'FAIL'} ({candidates}) |
| Coverage > 95% | {'PASS' if g5 else 'FAIL'} ({coverage:.1f}%) |
| **OVERALL** | **{'PASS' if all_pass else 'FAIL'}** |

## Top 20 Concepts by Centrality
| Concept | Chunks | PageRank | Degree | Betweenness |
|---------|--------|----------|--------|-------------|
"""
    for cid, pr in sorted(pagerank.items(), key=lambda x: -x[1])[:20]:
        nm = cnames.get(cid, cid[:12])
        cnt = final_counts.get(cid, 0)
        deg = degree.get(cid, 0)
        bt = betweenness.get(cid, 0)
        report += f"| {nm} | {cnt} | {pr:.4f} | {deg:.4f} | {bt:.4f} |\n"

    report += f"""
## Readiness Verdict
**{'PASS - Ready for Exam Intelligence' if all_pass else 'FAIL - Continue refinement'}**

Exam Intelligence may begin only if:
- concepts >= 60
- largest concept <= 100
- graph density > 0.05
- candidates <= 300
"""

    os.makedirs("reports", exist_ok=True)
    with open("reports/concept_stabilization_report.md", "w") as f:
        f.write(report)
    logger.info("Report written to reports/concept_stabilization_report.md")

    db.close()
    logger.info("Phase 5.6C complete.")

if __name__ == "__main__":
    asyncio.run(main())
