"""Phase 6B — Concept Importance (PageRank)

Rebuilds co-occurrence graph from Qdrant, stores it as a new graph version,
computes PageRank, and persists scores to concepts.page_rank.
"""
import sys, os, uuid, asyncio
from collections import defaultdict, Counter

sys.path.insert(0, os.path.join(os.path.dirname(__file__), 'apps/backend'))
import logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s [%(levelname)s] %(message)s')
logger = logging.getLogger(__name__)

import numpy as np
from database import SessionLocal
from models import Concept, ConceptDependency, GraphVersion, Subject
from services.vector_service import VectorService
from qdrant_client.http import models as rest
import networkx as nx

SUBJECT_ID = uuid.UUID("00000000-0000-0000-0000-000000000000")
RID = "ad048b00-6d05-4b1b-b433-2dc8b05ca573"
CO_OCCUR_WINDOW = 3
DAMPING = 0.85
MAX_ITER = 100
TOLERANCE = 1e-6

def build_cooccurrence_graph():
    """Build co-occurrence graph from Qdrant chunks and store in concept_dependencies."""
    db = SessionLocal()
    vs = VectorService()

    # Step 1: Get current concept names
    cnames = {}
    for c in db.query(Concept).filter(Concept.subject_id == SUBJECT_ID).all():
        cnames[str(c.id)] = c.name
    logger.info(f"Found {len(cnames)} concepts")

    # Step 2: Scroll all chunks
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

    logger.info(f"Loaded {len(all_chunks)} chunks from Qdrant")

    # Step 3: Build edges via sliding window co-occurrence
    all_chunks.sort(key=lambda x: x["page"])
    edge_weights = defaultdict(int)
    for i in range(len(all_chunks)):
        ci = all_chunks[i]["concept_id"]
        for j in range(i+1, min(i+CO_OCCUR_WINDOW+1, len(all_chunks))):
            cj = all_chunks[j]["concept_id"]
            if ci != cj:
                edge = tuple(sorted((ci, cj)))
                edge_weights[edge] += 1

    logger.info(f"Co-occurrence edges: {len(edge_weights)}")

    # Step 4: Build NetworkX graph
    G = nx.Graph()
    for (ca, cb), weight in edge_weights.items():
        G.add_edge(ca, cb, weight=weight)

    logger.info(f"Graph: {G.number_of_nodes()} nodes, {G.number_of_edges()} edges")

    # Step 5: Store as new graph version
    subj = db.query(Subject).filter(Subject.id == SUBJECT_ID).first()
    ver_num = db.query(GraphVersion).filter(GraphVersion.subject_id == SUBJECT_ID).count() + 1
    gv = GraphVersion(
        id=uuid.uuid4(),
        subject_id=SUBJECT_ID,
        version_number=ver_num,
        created_by="Phase6B",
        change_reason=f"Co-occurrence graph from {len(all_chunks)} chunks, window={CO_OCCUR_WINDOW}",
    )
    db.add(gv)
    db.flush()

    # Add concept dependencies (undirected = store both directions)
    edge_count = 0
    for (ca, cb), weight in edge_weights.items():
        dep = ConceptDependency(
            id=uuid.uuid4(),
            graph_version_id=gv.id,
            from_concept_id=uuid.UUID(ca),
            to_concept_id=uuid.UUID(cb),
            reason=f"co-occurrence|{weight}",
            confidence=min(weight / 10, 1.0),
        )
        db.add(dep)
        edge_count += 1
        # Also add reverse (for directed table)
        dep2 = ConceptDependency(
            id=uuid.uuid4(),
            graph_version_id=gv.id,
            from_concept_id=uuid.UUID(cb),
            to_concept_id=uuid.UUID(ca),
            reason=f"co-occurrence|{weight}",
            confidence=min(weight / 10, 1.0),
        )
        db.add(dep2)
        edge_count += 1

    db.commit()
    logger.info(f"Stored {edge_count} directed edges (graph version v{ver_num})")

    db.close()
    return G, cnames

def compute_pagerank(G, cnames):
    """Compute PageRank on the graph and store results."""
    db = SessionLocal()

    if G.number_of_nodes() < 2:
        logger.error("Graph too small for PageRank")
        db.close()
        return

    # Compute PageRank via networkx
    try:
        pr_dict = nx.pagerank(G, alpha=DAMPING, weight="weight", max_iter=MAX_ITER, tol=TOLERANCE)
    except:
        pr_dict = nx.pagerank(G, alpha=DAMPING, max_iter=MAX_ITER, tol=TOLERANCE)

    logger.info(f"PageRank computed for {len(pr_dict)} nodes")

    # Normalize to 0-100
    vals = list(pr_dict.values())
    pr_min, pr_max = min(vals), max(vals)
    if pr_max > pr_min:
        pr_scaled = {k: (v - pr_min) / (pr_max - pr_min) * 100 for k, v in pr_dict.items()}
    else:
        pr_scaled = {k: 50.0 for k in pr_dict}

    # Also compute degree for reference
    degree = dict(G.degree())

    # Store to DB
    updated = 0
    for cid_str, pr_val in pr_scaled.items():
        cid = uuid.UUID(cid_str)
        db.query(Concept).filter(Concept.id == cid).update({
            "page_rank": round(float(pr_val), 4)
        })
        updated += 1
        # Also update chunk_count from graph degree
    db.commit()
    logger.info(f"Updated {updated} concepts with PageRank scores")

    # Report
    rank_data = []
    for cid_str in pr_scaled:
        rank_data.append({
            "concept_id": cid_str,
            "concept_name": cnames.get(cid_str, cid_str[:12]),
            "page_rank": pr_scaled[cid_str],
            "neighbors": degree.get(cid_str, 0),
        })

    rank_data.sort(key=lambda x: -x["page_rank"])

    logger.info(f"\n{'='*60}")
    logger.info(f"CONCEPT IMPORTANCE (PageRank)")
    logger.info(f"{'='*60}")
    logger.info(f"{'Rank':>4s} {'Concept':40s} {'PR Score':>8s} {'Neighbors':>9s}")
    logger.info(f"{'-'*4} {'-'*40} {'-'*8} {'-'*9}")
    for rank, rd in enumerate(rank_data, 1):
        logger.info(f"{rank:4d} {rd['concept_name']:40s} {rd['page_rank']:8.2f} {rd['neighbors']:9d}")

    logger.info(f"\nTop 5 (high PageRank):")
    for rd in rank_data[:5]:
        logger.info(f"  {rd['concept_name']:35s} pr={rd['page_rank']:.2f} neighbors={rd['neighbors']}")

    logger.info(f"\nBottom 5 (low PageRank):")
    for rd in rank_data[-5:]:
        logger.info(f"  {rd['concept_name']:35s} pr={rd['page_rank']:.2f} neighbors={rd['neighbors']}")

    db.close()
    return rank_data

if __name__ == "__main__":
    G, cnames = build_cooccurrence_graph()
    if G.number_of_nodes() >= 2:
        compute_pagerank(G, cnames)
    else:
        logger.error("Graph too small to compute PageRank")
