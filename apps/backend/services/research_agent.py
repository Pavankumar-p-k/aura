"""Phase 7.3 — Research Agent (Knowledge Expansion Engine)

Automatically processes new learning material and evolves the knowledge graph.

Pipeline:
  1. Load chunks + vectors for a resource
  2. Match each chunk against existing concept centroids
  3. Unknown chunks → candidate pool → cluster by similarity
  4. Generate new concepts from clusters via LLM
  5. Build graph edges (co-occurrence + dependency)
  6. Recompute PageRank
  7. Log all changes + update daily plans
  8. Return "what changed" report
"""
import uuid, json, logging, math
from datetime import datetime, timezone
from typing import Optional, List
from collections import defaultdict

from database import SessionLocal
from models import (
    Concept, ConceptDependency, ConceptResource, Resource, ResourceChunk,
    ResearchRun, KnowledgeChange, ConceptEvolution, Subject, GraphVersion,
    MasteryRecord, ConceptMasterySnapshot,
)
from services.vector_service import VectorService
from config import settings
import httpx
import networkx as nx

logger = logging.getLogger(__name__)

MATCH_THRESHOLD = 0.65
CLUSTER_THRESHOLD = 0.55
MAX_CLUSTER_CHUNKS = 50
DEFAULT_STUDENT = "00000000-0000-0000-0000-000000000000"


class ResearchAgent:
    """Autonomous knowledge expansion agent."""

    def __init__(self):
        self.db = SessionLocal()
        self.vs = VectorService()

    def close(self):
        self.db.close()

    # ── Public entry point ────────────────────────────────────

    async def run(self, resource_id: str,
                  student_id: str = DEFAULT_STUDENT) -> dict:
        """Execute a full research pipeline on a resource."""
        rid = uuid.UUID(resource_id)
        sid = uuid.UUID(student_id)

        resource = self.db.query(Resource).filter(Resource.id == rid).first()
        if not resource:
            return {"error": "Resource not found"}

        subject_id = resource.subject_id

        # Create research run record
        run = ResearchRun(
            id=uuid.uuid4(),
            resource_id=rid,
            student_id=sid,
            subject_id=subject_id,
            status="running",
        )
        self.db.add(run)
        self.db.commit()
        run_id = run.id

        try:
            # 1. Load chunks ───────────────────────────────────
            chunks = self.db.query(ResourceChunk).filter(
                ResourceChunk.resource_id == rid
            ).order_by(ResourceChunk.chunk_index).all()

            if not chunks:
                run.status = "failed"
                run.summary = "No chunks found for resource"
                self.db.commit()
                return {"error": "No chunks found"}

            run.total_chunks = len(chunks)

            # 2. Match chunks against existing concepts ─────────
            matched, candidates = await self._match_chunks(chunks, subject_id)

            run.matched_chunks = len(matched)

            # 3. Cluster candidates ────────────────────────────
            clusters = self._cluster_candidates(candidates)

            # 4. Generate new concepts ─────────────────────────
            new_concepts = await self._generate_concepts(
                clusters, chunks, subject_id, run_id
            )

            run.new_concepts = len(new_concepts)

            # 5. Build graph edges ─────────────────────────────
            new_edges = await self._build_edges(
                matched, new_concepts, chunks, subject_id, run_id
            )

            run.new_edges = new_edges

            # 6. Link resource to concepts ─────────────────────
            all_concept_ids = set()
            for cid, _ in matched:
                all_concept_ids.add(cid)
            for c in new_concepts:
                all_concept_ids.add(c.id)

            for cid in all_concept_ids:
                existing = self.db.query(ConceptResource).filter(
                    ConceptResource.concept_id == cid,
                    ConceptResource.resource_id == rid,
                ).first()
                if not existing:
                    self.db.add(ConceptResource(
                        concept_id=cid,
                        resource_id=rid,
                    ))

            # 7. Recompute PageRank ─────────────────────────────
            pagerank_changes = self._recompute_pagerank(
                subject_id, run_id, new_concepts
            )

            # 8. Create mastery snapshots for new concepts ─────
            for c in new_concepts:
                self.db.add(MasteryRecord(
                    id=uuid.uuid4(),
                    student_id=sid,
                    concept_id=c.id,
                    score=0.0,
                    easiness_factor=2.5,
                    interval_days=1,
                ))

            # 9. Finalize run ──────────────────────────────────
            run.status = "completed"
            run.completed_at = datetime.now(timezone.utc)

            # Build summary
            changed_concepts = [c.name for c in new_concepts]
            changed_concepts.extend(
                self.db.query(Concept.name).filter(
                    Concept.id.in_([c[0] for c in matched[:5]])
                ).all()
            )
            changed_concepts = list(set(changed_concepts))[:10]

            run.summary = json.dumps({
                "new_concepts": [c.name for c in new_concepts],
                "expanded_concepts": changed_concepts,
                "total_impact": f"{len(new_concepts)} new concepts, {new_edges} new relationships",
            })

            self.db.commit()

            # 10. Build report ──────────────────────────────────
            return self._build_report(run, new_concepts, pagerank_changes, matched)

        except Exception as e:
            logger.error(f"Research run failed: {e}")
            run.status = "failed"
            run.summary = str(e)
            self.db.commit()
            return {"error": str(e), "run_id": str(run_id)}

    # ── Step 2: Match chunks to existing concepts ──────────────

    async def _match_chunks(self, chunks: list, subject_id: uuid.UUID) -> tuple:
        """Match each chunk against existing concept centroids.
        Returns (matched, candidates) where matched is list of (concept_id, score)
        and candidates is list of chunk dicts with vectors.
        """
        # Get all concept centroids from Qdrant
        # We batch chunks and search
        matched = []
        candidates = []
        concept_ids_seen = set()

        for chunk in chunks:
            chunk_text = chunk.text or ""
            if not chunk_text.strip():
                continue

            # Get embedding for this chunk
            try:
                embeddings = await self.vs.get_embeddings([chunk_text])
                if not embeddings:
                    candidates.append({"chunk": chunk, "vector": None})
                    continue
                vector = embeddings[0]
            except Exception as e:
                logger.warning(f"Embedding failed for chunk {chunk.id}: {e}")
                candidates.append({"chunk": chunk, "vector": None})
                continue

            # Search existing concept centroids
            try:
                concept_results = self.vs.search_concepts(
                    vector, str(subject_id), limit=3
                )
            except Exception as e:
                logger.warning(f"Concept search failed: {e}")
                candidates.append({"chunk": chunk, "vector": vector})
                continue

            # Check best match score
            best_score = 0.0
            best_concept_id = None
            for r in concept_results:
                score = r.score if hasattr(r, 'score') else 0
                if score > best_score:
                    best_score = score
                    payload = r.payload or {}
                    best_concept_id = payload.get("concept_id")

            if best_score >= MATCH_THRESHOLD and best_concept_id:
                cid = uuid.UUID(best_concept_id) if isinstance(best_concept_id, str) else best_concept_id
                matched.append((cid, best_score, chunk.id))
                concept_ids_seen.add(cid)

                # Update chunk count for concept
                concept = self.db.query(Concept).filter(Concept.id == cid).first()
                if concept:
                    concept.chunk_count = (concept.chunk_count or 0) + 1
            else:
                candidates.append({"chunk": chunk, "vector": vector})

        self.db.commit()
        return matched, candidates

    # ── Step 3: Cluster candidates ─────────────────────────────

    def _cluster_candidates(self, candidates: list) -> list:
        """Cluster unknown chunks by embedding similarity."""
        valid = [c for c in candidates if c["vector"] is not None]
        if len(valid) < 2:
            return [[c["chunk"]] for c in valid] if valid else []

        vectors = [c["vector"] for c in valid]
        n = len(vectors)

        # Simple clustering: group chunks where cosine sim > threshold
        assigned = [False] * n
        clusters = []

        for i in range(n):
            if assigned[i]:
                continue
            cluster = [valid[i]["chunk"]]
            assigned[i] = True
            for j in range(i + 1, n):
                if assigned[j]:
                    continue
                sim = self._cosine_sim(vectors[i], vectors[j])
                if sim >= CLUSTER_THRESHOLD:
                    cluster.append(valid[j]["chunk"])
                    assigned[j] = True
            clusters.append(cluster)

        # Merge tiny clusters into nearest larger one
        merged = []
        tiny = [c for c in clusters if len(c) == 1]
        large = [c for c in clusters if len(c) >= 2]

        for single in tiny:
            best_idx = -1
            best_sim = 0
            for j, lc in enumerate(large):
                for lchunk in lc:
                    # Compare text overlap
                    s_text = (single[0].text or "").lower()
                    l_text = (lchunk.text or "").lower()
                    overlap = len(set(s_text.split()) & set(l_text.split()))
                    union = len(set(s_text.split()) | set(l_text.split()))
                    jaccard = overlap / max(union, 1)
                    if jaccard > best_sim:
                        best_sim = jaccard
                        best_idx = j
            if best_idx >= 0 and best_sim > 0.15:
                large[best_idx].extend(single)
            else:
                merged.append(single)

        result = large + merged

        # Cap cluster sizes
        for i in range(len(result)):
            if len(result[i]) > MAX_CLUSTER_CHUNKS:
                result[i] = result[i][:MAX_CLUSTER_CHUNKS]

        return result

    @staticmethod
    def _cosine_sim(a, b):
        if not a or not b:
            return 0
        dot = sum(x * y for x, y in zip(a, b))
        na = math.sqrt(sum(x * x for x in a))
        nb = math.sqrt(sum(x * x for x in b))
        return dot / (na * nb + 1e-10)

    # ── Step 4: Generate new concepts ──────────────────────────

    async def _generate_concepts(self, clusters: list, all_chunks: list,
                                  subject_id: uuid.UUID, run_id: uuid.UUID) -> list:
        """Generate concepts from clusters of unknown chunks."""
        subject = self.db.query(Subject).filter(Subject.id == subject_id).first()
        domain = subject.name if subject else "Computer Science"

        existing_names = set(
            name for (name,) in self.db.query(Concept.name).filter(
                Concept.subject_id == subject_id
            ).all()
        )

        new_concepts = []

        for cluster in clusters:
            if not cluster:
                continue

            # Build context text from cluster chunks
            context = "\n".join(
                (c.text or "")[:500] for c in cluster[:10]
            )
            if not context.strip():
                continue

            # Use LLM to generate concept name + description
            concept_data = await self._llm_generate_concept(context, domain, existing_names)
            if not concept_data:
                continue

            name = concept_data.get("name", "").strip()
            desc = concept_data.get("description", "").strip()
            difficulty = concept_data.get("difficulty", 3)

            if not name or name.lower() in existing_names:
                continue

            existing_names.add(name.lower())

            concept = Concept(
                id=uuid.uuid4(),
                name=name,
                description=desc[:500],
                subject_id=subject_id,
                difficulty=min(5, max(1, difficulty)),
                chunk_count=len(cluster),
            )
            self.db.add(concept)
            self.db.flush()

            # Log change
            self.db.add(KnowledgeChange(
                id=uuid.uuid4(),
                research_run_id=run_id,
                change_type="new_concept",
                entity_type="concept",
                entity_id=concept.id,
                entity_name=name,
                description=f"Extracted from {len(cluster)} chunks: {desc[:200]}",
                confidence=min(1.0, len(cluster) / 10),
            ))

            # Create Qdrant centroid
            try:
                centroid_text = " ".join((c.text or "")[:500] for c in cluster[:20])
                if centroid_text.strip():
                    embeddings = await self.vs.get_embeddings([centroid_text])
                    if embeddings:
                        self.vs.upsert_concept_centroid(
                            concept_id=str(concept.id),
                            subject_id=str(subject_id),
                            vector=embeddings[0],
                        )
            except Exception as e:
                logger.warning(f"Centroid creation failed for {name}: {e}")

            new_concepts.append(concept)

        self.db.commit()
        return new_concepts

    async def _llm_generate_concept(self, context: str, domain: str,
                                     existing_names: set) -> Optional[dict]:
        """Ask LLM to extract a concept name + description from chunk text."""
        existing_str = ", ".join(sorted(existing_names)[:30])

        prompt = f"""Extract one specific concept from the following academic text in {domain}.

The concept must be:
- A specific, named concept (e.g., "TCP Congestion Control", not "networking")
- Not already in this list: {existing_str}
- Granular enough to be taught in 15 minutes
- Directly supported by the text

Text:
{context[:1500]}

Return JSON:
{{"name": "concept name", "description": "2-sentence description", "difficulty": 1-5}}"""
        try:
            async with httpx.AsyncClient(timeout=30.0) as client:
                res = await client.post(
                    f"{settings.OLLAMA_BASE_URL}/api/generate",
                    json={
                        "model": settings.LLM_MODEL,
                        "prompt": prompt,
                        "options": {"num_predict": 256, "temperature": 0.3},
                        "format": "json",
                        "stream": False,
                    }
                )
                res.raise_for_status()
                data = res.json()
                raw = data.get("response", "{}")
                return json.loads(raw)
        except Exception as e:
            logger.warning(f"LLM concept generation failed: {e}")
            return None

    # ── Step 5: Build graph edges ─────────────────────────────

    async def _build_edges(self, matched: list, new_concepts: list,
                           chunks: list, subject_id: uuid.UUID,
                           run_id: uuid.UUID) -> int:
        """Build concept dependency edges from co-occurrence patterns."""
        chunk_map = {}
        for cid, score, chunk_id in matched:
            chunk_map[chunk_id] = cid

        # Build co-occurrence matrix
        cooccur = defaultdict(lambda: defaultdict(int))
        chunk_concepts = defaultdict(set)

        for chunk in chunks:
            if chunk.id in chunk_map:
                chunk_concepts[chunk.id].add(chunk_map[chunk.id])
            else:
                # Check if chunk belongs to a new concept
                for nc in new_concepts:
                    if nc.id in chunk_concepts[chunk.id]:
                        continue
                    # Rough check: does chunk text mention concept name?
                    if nc.name.lower() in (chunk.text or "").lower():
                        chunk_concepts[chunk.id].add(nc.id)

        for chunk_id, concepts in chunk_concepts.items():
            c_list = list(concepts)
            for i in range(len(c_list)):
                for j in range(i + 1, len(c_list)):
                    cooccur[c_list[i]][c_list[j]] += 1
                    cooccur[c_list[j]][c_list[i]] += 1

        # Get latest graph version
        version = self.db.query(GraphVersion).filter(
            GraphVersion.subject_id == subject_id
        ).order_by(GraphVersion.version_number.desc()).first()

        if not version:
            version = GraphVersion(
                id=uuid.uuid4(),
                subject_id=subject_id,
                version_number=1,
                created_by="AI",
                change_reason="Initial graph from research agent",
            )
            self.db.add(version)
            self.db.commit()
            self.db.flush()

        edge_count = 0
        min_cooccur = 2

        for cid_a, neighbors in cooccur.items():
            for cid_b, count in neighbors.items():
                if count < min_cooccur:
                    continue
                if cid_a == cid_b:
                    continue

                # Check existing edge
                existing = self.db.query(ConceptDependency).filter(
                    ConceptDependency.graph_version_id == version.id,
                    ConceptDependency.from_concept_id == cid_a,
                    ConceptDependency.to_concept_id == cid_b,
                ).first()
                if existing:
                    continue

                # Check reverse
                existing_rev = self.db.query(ConceptDependency).filter(
                    ConceptDependency.graph_version_id == version.id,
                    ConceptDependency.from_concept_id == cid_b,
                    ConceptDependency.to_concept_id == cid_a,
                ).first()
                if existing_rev:
                    continue

                confidence = min(1.0, count / 5)
                dep = ConceptDependency(
                    id=uuid.uuid4(),
                    graph_version_id=version.id,
                    from_concept_id=cid_a,
                    to_concept_id=cid_b,
                    reason=f"Co-occurs in {count} chunks from research expansion",
                    confidence=confidence,
                )
                self.db.add(dep)

                # Log change
                name_a = self._concept_name(cid_a)
                name_b = self._concept_name(cid_b)
                self.db.add(KnowledgeChange(
                    id=uuid.uuid4(),
                    research_run_id=run_id,
                    change_type="new_edge",
                    entity_type="dependency",
                    entity_name=f"{name_a} → {name_b}",
                    description=f"Co-occurs in {count} chunks",
                    confidence=confidence,
                ))
                edge_count += 1

        self.db.commit()
        return edge_count

    # ── Step 7: Recompute PageRank ─────────────────────────────

    def _recompute_pagerank(self, subject_id: uuid.UUID, run_id: uuid.UUID,
                            new_concepts: list) -> list:
        """Recompute PageRank for all concepts in the subject."""
        concepts = self.db.query(Concept).filter(
            Concept.subject_id == subject_id
        ).all()

        concept_map = {c.id: c for c in concepts}

        # Get latest graph version edges
        version = self.db.query(GraphVersion).filter(
            GraphVersion.subject_id == subject_id
        ).order_by(GraphVersion.version_number.desc()).first()

        if not version:
            return []

        edges = self.db.query(ConceptDependency).filter(
            ConceptDependency.graph_version_id == version.id
        ).all()

        # Build networkx graph
        G = nx.Graph()
        for c in concepts:
            G.add_node(str(c.id))
        for e in edges:
            G.add_edge(str(e.from_concept_id), str(e.to_concept_id))

        # Compute PageRank
        if G.number_of_nodes() > 0 and G.number_of_edges() > 0:
            pr = nx.pagerank(G, alpha=0.85, max_iter=200)
        else:
            pr = {str(c.id): 1.0 / max(len(concepts), 1) for c in concepts}

        # Normalize to 0-100 scale
        if pr:
            max_pr = max(pr.values())
            min_pr = min(pr.values())
            span = max_pr - min_pr if max_pr != min_pr else 1.0
        else:
            span = 1.0

        changes = []
        for c in concepts:
            old_pr = c.page_rank or 0.0
            normalized = ((pr.get(str(c.id), 0) - min_pr) / span) * 100 if pr else 0.0
            c.page_rank = normalized

            # Log evolution
            self.db.add(ConceptEvolution(
                id=uuid.uuid4(),
                concept_id=c.id,
                research_run_id=run_id,
                old_chunk_count=c.chunk_count or 0,
                new_chunk_count=c.chunk_count or 0,
                old_pagerank=old_pr,
                new_pagerank=normalized,
            ))

            delta = normalized - old_pr
            if abs(delta) > 1.0:
                changes.append({
                    "concept_id": str(c.id),
                    "concept_name": c.name,
                    "old_pagerank": round(old_pr, 2),
                    "new_pagerank": round(normalized, 2),
                    "delta": round(delta, 2),
                })

        self.db.commit()
        return changes

    # ── Report ─────────────────────────────────────────────────

    def _build_report(self, run: ResearchRun, new_concepts: list,
                       pagerank_changes: list, matched: list) -> dict:
        """Build the "what changed" report."""
        # Count impacted concepts (matched + new)
        matched_ids = set(str(c[0]) for c in matched)
        impacted_names = []
        if matched_ids:
            impacted = self.db.query(Concept).filter(
                Concept.id.in_([uuid.UUID(x) for x in matched_ids])
            ).all()
            impacted_names = [c.name for c in impacted[:10]]

        # Top pagerank gainers
        gainers = sorted(pagerank_changes, key=lambda x: x["delta"], reverse=True)[:5]

        report = {
            "run_id": str(run.id),
            "resource_id": str(run.resource_id),
            "status": run.status,
            "summary": {
                "total_chunks_scanned": run.total_chunks,
                "matched_to_existing_concepts": run.matched_chunks,
                "new_concepts_created": run.new_concepts,
                "new_relationships": run.new_edges,
            },
            "new_concepts": [
                {"id": str(c.id), "name": c.name, "description": (c.description or "")[:200]}
                for c in new_concepts
            ],
            "expanded_concepts": impacted_names[:10],
            "pagerank_impact": {
                "top_gainers": gainers,
                "total_concepts_changed": len(pagerank_changes),
            },
            "recommendation": self._generate_recommendation(run, new_concepts),
        }
        return report

    def _generate_recommendation(self, run, new_concepts):
        if run.new_concepts > 0:
            names = ", ".join(c.name for c in new_concepts[:5])
            return f"Add {len(new_concepts)} new concepts to daily plan: {names}"
        if run.new_edges > 0:
            return f"Review updated relationships ({run.new_edges} new edges found)"
        return "No significant knowledge changes detected"

    # ── Helpers ────────────────────────────────────────────────

    def _concept_name(self, concept_id: uuid.UUID) -> str:
        c = self.db.query(Concept).filter(Concept.id == concept_id).first()
        return c.name if c else str(concept_id)[:8]

    def get_run(self, run_id: str) -> Optional[dict]:
        rid = uuid.UUID(run_id)
        run = self.db.query(ResearchRun).filter(ResearchRun.id == rid).first()
        if not run:
            return None
        new_concepts_data = json.loads(run.summary or "{}") if run.summary else {}
        return {
            "id": str(run.id),
            "resource_id": str(run.resource_id),
            "status": run.status,
            "total_chunks": run.total_chunks,
            "matched_chunks": run.matched_chunks,
            "new_concepts": run.new_concepts,
            "new_edges": run.new_edges,
            "summary": run.summary,
            "started_at": run.started_at.isoformat() if run.started_at else None,
            "completed_at": run.completed_at.isoformat() if run.completed_at else None,
        }

    def get_changes(self, run_id: str) -> list:
        rid = uuid.UUID(run_id)
        changes = self.db.query(KnowledgeChange).filter(
            KnowledgeChange.research_run_id == rid
        ).all()
        return [{
            "id": str(c.id),
            "change_type": c.change_type,
            "entity_type": c.entity_type,
            "entity_id": str(c.entity_id) if c.entity_id else None,
            "entity_name": c.entity_name,
            "description": c.description,
            "confidence": c.confidence,
        } for c in changes]
