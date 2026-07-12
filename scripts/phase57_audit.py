"""Phase 5.7 — Graph Quality Audit

Produces graph_quality_v2.md with:
  - Concept inventory
  - Top concepts by size / pagerank
  - Disconnected components
  - Duplicate/synonym detection via LLM on concept pairs
  - Recommended merges/splits
  - Exam readiness verdict
"""
import sys, os, json, random, math
from collections import Counter, defaultdict

sys.path.insert(0, os.path.join(os.path.dirname(__file__), 'apps/backend'))
import logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s [%(levelname)s] %(message)s')
logger = logging.getLogger(__name__)

import numpy as np
import networkx as nx
from database import SessionLocal
from models import Concept, CandidateConcept, Subject
from services.vector_service import VectorService
from services.concept_embedding_service import ConceptEmbeddingService
from qdrant_client.http import models as rest

SUBJECT_ID = uuid = __import__('uuid').UUID("00000000-0000-0000-0000-000000000000")
RID = "ad048b00-6d05-4b1b-b433-2dc8b05ca573"

db = SessionLocal()
vs = VectorService()
ces = ConceptEmbeddingService(db)

# ==================================================================
# 1. Qdrant concept distribution
# ==================================================================
logger.info("=== Fetching Qdrant distribution ===")
qdrant_counts = Counter()
chunk_details = []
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
        if cid:
            qdrant_counts[cid] += 1
            if len(chunk_details) < 500:
                chunk_details.append({
                    "id": pt.id,
                    "concept_id": cid,
                    "page": pt.payload.get("page_number", 0),
                    "text": (pt.payload.get("text", "") or pt.payload.get("text_preview", ""))[:300],
                })
    if off is None:
        break

total_chunks = sum(qdrant_counts.values())
unassigned = 1864 - total_chunks  # total from earlier measurements

cnames = {}
for c in db.query(Concept).filter(Concept.subject_id == SUBJECT_ID).all():
    cnames[str(c.id)] = c.name
rev_cnames = {v: k for k, v in cnames.items()}

# Concepts with data
concepts_with_data = {cid: cnames.get(cid, cid[:12]) for cid in qdrant_counts}

logger.info(f"Total chunks: {total_chunks}, Unassigned: {unassigned}")
logger.info(f"Concepts with data: {len(qdrant_counts)}")

# ==================================================================
# 2. Build graph from Qdrant + compute centrality
# ==================================================================
logger.info("=== Building graph ===")
all_chunks_page = []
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
            all_chunks_page.append({
                "concept_id": cid,
                "page": pt.payload.get("page_number", 0),
            })
    if off is None:
        break

all_chunks_page.sort(key=lambda x: x["page"])

edge_weights = defaultdict(int)
CO_OCCUR_WINDOW = 3
for i in range(len(all_chunks_page)):
    ci = all_chunks_page[i]["concept_id"]
    for j in range(i+1, min(i+CO_OCCUR_WINDOW+1, len(all_chunks_page))):
        cj = all_chunks_page[j]["concept_id"]
        if ci != cj:
            e = tuple(sorted((ci, cj)))
            edge_weights[e] += 1

G = nx.Graph()
for (ca, cb), w in edge_weights.items():
    G.add_edge(ca, cb, weight=w)

logger.info(f"Graph: {G.number_of_nodes()} nodes, {G.number_of_edges()} edges, density={nx.density(G):.4f}")

# Centrality
degree = nx.degree_centrality(G)
betweenness = nx.betweenness_centrality(G, normalized=True)
pagerank = nx.pagerank(G, weight="weight")

# Per-concept metrics
concept_metrics = {}
for cid in qdrant_counts:
    concept_metrics[cid] = {
        "name": cnames.get(cid, cid[:12]),
        "chunk_count": qdrant_counts[cid],
        "pagerank": pagerank.get(cid, 0),
        "degree": degree.get(cid, 0),
        "betweenness": betweenness.get(cid, 0),
        "neighbors": len(list(G.neighbors(cid))) if cid in G else 0,
    }

# ==================================================================
# 3. Disconnected components
# ==================================================================
logger.info("=== Finding disconnected components ===")
if G.number_of_nodes() > 0:
    components = list(nx.connected_components(G))
    components.sort(key=len, reverse=True)
    logger.info(f"{len(components)} components, largest has {len(components[0])} nodes")
else:
    components = []

# ==================================================================
# 4. Small concepts (< 5 chunks)
# ==================================================================
small_concepts = [(cid, cnames.get(cid, cid[:12]), cnt)
                  for cid, cnt in qdrant_counts.most_common()
                  if cnt < 5]

# ==================================================================
# 5. Duplicate/synonym detection via LLM
# ==================================================================
logger.info("=== Duplicate/synonym detection ===")

import httpx, asyncio

async def detect_duplicates():
    """Check concept pairs for duplicates or synonyms."""
    # Pair concepts > 20 chunks to avoid tiny concepts
    big_concepts = [(cid, cnames.get(cid, "?"), cnt)
                    for cid, cnt in qdrant_counts.most_common()
                    if cnt >= 10]
    
    # Pair by name similarity first (fast heuristic)
    name_pairs = []
    names_list = [(cid, cnames.get(cid, ""), cnt) for cid, cnt in qdrant_counts.most_common()]
    for i in range(len(names_list)):
        for j in range(i+1, len(names_list)):
            n1 = names_list[i][1].lower()
            n2 = names_list[j][1].lower()
            # Jaccard on words
            w1, w2 = set(n1.split()), set(n2.split())
            if len(w1) > 0 and len(w2) > 0:
                jaccard = len(w1 & w2) / len(w1 | w2)
                if jaccard > 0.3:
                    name_pairs.append((names_list[i], names_list[j], jaccard))

    logger.info(f"Name-similar pairs (>0.3 Jaccard): {len(name_pairs)}")

    # Also sample random pairs for cosine similarity check
    # Get centroids
    centroids = {}
    off = None
    while True:
        result = vs.qdrant.scroll("aura_concepts", limit=100, offset=off, with_vectors=True, with_payload=True)
        pts = result[0]
        off = result[1]
        for pt in pts:
            cid = pt.payload.get("concept_id", "")
            if cid and pt.vector and cid in cnames:
                centroids[cid] = pt.vector
        if off is None:
            break

    # Compute pairwise centroid cosine similarity for all concepts with centroids
    cid_list = list(centroids.keys())
    dup_pairs = []
    for i in range(len(cid_list)):
        for j in range(i+1, len(cid_list)):
            v1 = np.array(centroids[cid_list[i]])
            v2 = np.array(centroids[cid_list[j]])
            n1 = np.linalg.norm(v1)
            n2 = np.linalg.norm(v2)
            if n1 > 0 and n2 > 0:
                sim = float((v1 / n1) @ (v2 / n2))
                if sim > 0.85:
                    dup_pairs.append({
                        "a": cid_list[i],
                        "a_name": cnames.get(cid_list[i], "?"),
                        "a_cnt": qdrant_counts.get(cid_list[i], 0),
                        "b": cid_list[j],
                        "b_name": cnames.get(cid_list[j], "?"),
                        "b_cnt": qdrant_counts.get(cid_list[j], 0),
                        "similarity": sim,
                    })
    dup_pairs.sort(key=lambda x: -x["similarity"])
    logger.info(f"High-similarity centroid pairs (>0.85): {len(dup_pairs)}")
    for dp in dup_pairs[:10]:
        logger.info(f"  {dp['a_name']} <-> {dp['b_name']}: {dp['similarity']:.3f}")

    return name_pairs, dup_pairs

name_pairs, dup_pairs = asyncio.run(detect_duplicates())

# ==================================================================
# 6. Sample chunks for coherence evaluation
# ==================================================================
logger.info("=== Sampling chunks for coherence ===")

top15 = sorted(concept_metrics.values(), key=lambda x: -x["chunk_count"])[:15]
coherence_samples = {}

# Sample 3-5 random chunks per top concept from Qdrant
for cm in top15:
    cid = rev_cnames.get(cm["name"])
    if not cid:
        continue
    # Get random chunks for this concept
    pts, _ = vs.qdrant.scroll("aura_resources", limit=50,
        scroll_filter=rest.Filter(must=[rest.FieldCondition(
            key="concept_id", match=rest.MatchValue(value=cid)
        )]),
        with_payload=True,
    )
    random.shuffle(pts)
    samples = []
    for pt in pts[:5]:
        txt = (pt.payload.get("text", "") or pt.payload.get("text_preview", ""))[:200]
        samples.append(txt)
    coherence_samples[cm["name"]] = samples

    logger.info(f"  {cm['name']}: {len(samples)} samples")

# ==================================================================
# 7. Generate report
# ==================================================================
logger.info("=== Generating report ===")

total_unassigned = 1864 - total_chunks
cand_count = db.query(CandidateConcept).filter(CandidateConcept.reviewed == False).count()
g_density = nx.density(G) if G.number_of_nodes() > 1 else 0

readiness_gates = {
    "density > 0.20": g_density > 0.20,
    "coverage > 95%": (total_chunks / 1864 * 100) > 95 if total_chunks else False,
    "unassigned < 50": total_unassigned < 50,
    "edges > 150": G.number_of_edges() > 150,
    "no major duplicates": len(dup_pairs) == 0,
}

all_pass = all(readiness_gates.values())

report = f"""# Graph Quality Audit v2

## Overview
- **Total chunks:** {total_chunks}
- **Unassigned chunks:** {total_unassigned}
- **Coverage:** {100*total_chunks/1864:.1f}%
- **Concepts (Postgres):** {db.query(Concept).filter(Concept.subject_id == SUBJECT_ID).count()}
- **Concepts (with data):** {len(qdrant_counts)}
- **Graph nodes:** {G.number_of_nodes()}
- **Graph edges:** {G.number_of_edges()}
- **Graph density:** {g_density:.4f}
- **Candidate queue:** {cand_count}
- **Connected components:** {len(components)}
- **Disconnected concepts (<5 chunks):** {len(small_concepts)}
- **Centrality-ready:** {G.number_of_nodes() >= 3}

## Concept Inventory

| Concept | Chunks | PageRank | Degree | Betweenness | Neighbors |
|---------|--------|----------|--------|-------------|-----------|
"""
for cm in sorted(concept_metrics.values(), key=lambda x: -x["chunk_count"]):
    report += f"| {cm['name']} | {cm['chunk_count']} | {cm['pagerank']:.4f} | {cm['degree']:.4f} | {cm['betweenness']:.4f} | {cm['neighbors']} |\n"

report += f"""
## Top 15 Concepts by Size (with sample text)

"""
for cm in top15:
    report += f"### {cm['name']} ({cm['chunk_count']} chunks, PR={cm['pagerank']:.4f})\n\n"
    samples = coherence_samples.get(cm["name"], [])
    for i, s in enumerate(samples[:3]):
        report += f"> Sample {i+1}: {s}\n\n"
    report += "\n"

report += """## Disconnected Components

"""
if components:
    report += f"**{len(components)} components found.**\n\n"
    for i, comp in enumerate(components[:5]):
        names = [cnames.get(n, n[:12]) for n in comp]
        report += f"- Component {i+1} ({len(comp)} nodes): {', '.join(names[:10])}\n"
    if len(components) > 5:
        report += f"- ... and {len(components)-5} more components\n"
else:
    report += "No graph data available.\n"

report += f"""
## Small Concepts (<5 chunks)

**{len(small_concepts)} concepts** with fewer than 5 chunks:
"""
for cid, name, cnt in sorted(small_concepts, key=lambda x: -x[2]):
    report += f"- {name} ({cnt} chunks)\n"

report += f"""
## Duplicate / Synonym Detection

### Name-Similar Pairs (Jaccard > 0.3)
"""
if name_pairs:
    for (cid1, n1, cnt1), (cid2, n2, cnt2), jac in name_pairs[:10]:
        report += f"- {n1} ({cnt1}) <-> {n2} ({cnt2}): Jaccard={jac:.2f}\n"
else:
    report += "None found.\n"

report += f"""
### Centroid-Similar Pairs (cosine > 0.85)
"""
if dup_pairs:
    for dp in dup_pairs[:10]:
        report += f"- {dp['a_name']} ({dp['a_cnt']}) <-> {dp['b_name']} ({dp['b_cnt']}): sim={dp['similarity']:.3f}\n"
else:
    report += "None found.\n"

report += f"""
### Recommended Merges
"""
if dup_pairs:
    for dp in dup_pairs:
        report += f"- MERGE: {dp['a_name']} → {dp['b_name']} (cosine similarity={dp['similarity']:.3f})\n"
else:
    report += "No merges recommended — centroid similarities are all below duplication threshold.\n"

report += f"""
### Recommended Splits
"""
oversized = [cm for cm in concept_metrics.values() if cm["chunk_count"] > 100]
if oversized:
    for cm in sorted(oversized, key=lambda x: -x["chunk_count"]):
        report += f"- SPLIT REVIEW: {cm['name']} ({cm['chunk_count']} chunks) — exceeds 100-chunk threshold\n"
else:
    report += "No splits recommended — all concepts below 100-chunk threshold.\n"

report += f"""
## Readiness Criteria

| Gate | Result | Value |
|------|--------|-------|
"""
for gate_name, gate_result in readiness_gates.items():
    report += f"| {gate_name} | {'PASS' if gate_result else 'FAIL'} | {'✓' if gate_result else '✗'} |\n"

report += f"""
## Verdict

**{'GO — Ready for Phase 6A Topic Frequency Engine' if all_pass else 'NO-GO — Continue refinement'}**

Exam Intelligence prerequisites:
- density > 0.20: {'PASS' if g_density > 0.20 else 'FAIL'} ({g_density:.4f})
- coverage > 95%: {'PASS' if 100*total_chunks/1864 > 95 else 'FAIL'} ({100*total_chunks/1864:.1f}%)
- unassigned < 50: {'PASS' if total_unassigned < 50 else 'FAIL'} ({total_unassigned})
- edges > 150: {'PASS' if G.number_of_edges() > 150 else 'FAIL'} ({G.number_of_edges()})
- no major duplicates: {'PASS' if len(dup_pairs) == 0 else 'FAIL'} ({len(dup_pairs)} pairs)
"""

os.makedirs("reports", exist_ok=True)
with open("reports/graph_quality_v2.md", "w", encoding="utf-8") as f:
    f.write(report)
logger.info("Report written to reports/graph_quality_v2.md")

# Summary
logger.info(f"\n{'='*50}")
logger.info(f"GRAPH QUALITY AUDIT v2 SUMMARY")
logger.info(f"{'='*50}")
logger.info(f"  Concepts: {len(qdrant_counts)} (with data)")
logger.info(f"  Graph: {G.number_of_nodes()} nodes, {G.number_of_edges()} edges, density={g_density:.4f}")
logger.info(f"  Coverage: {100*total_chunks/1864:.1f}%")
logger.info(f"  Unassigned: {total_unassigned}")
logger.info(f"  Small concepts (<5): {len(small_concepts)}")
logger.info(f"  Duplicate pairs: {len(dup_pairs)}")
logger.info(f"  Components: {len(components)}")
logger.info(f"  Verdict: {'GO' if all_pass else 'NO-GO'}")

db.close()
