import logging
import uuid
import json
import re
import asyncio
from typing import List, Dict, Optional
from sqlalchemy.orm import Session
from litellm import completion
from pydantic import BaseModel, Field
from models import Concept, ConceptDependency, GraphVersion, Subject, Resource, ResourceChunk, GraphFeedback
from config import settings
from qdrant_client.http import models as rest
from services.vector_service import VectorService
from services.concept_embedding_service import ConceptEmbeddingService

logger = logging.getLogger(__name__)

class ExtractedConcept(BaseModel):
    name: str = Field(description="Concept name")
    description: str = Field(description="2-3 sentence description")
    difficulty: int = Field(default=3, ge=1, le=5, description="Difficulty 1-5")

class ExtractedConcepts(BaseModel):
    concepts: List[ExtractedConcept]

class DetectedDependency(BaseModel):
    from_concept: str = Field(description="Prerequisite concept name")
    to_concept: str = Field(description="Dependent concept name")
    reason: str = Field(description="Why this dependency exists")
    confidence: float = Field(default=0.8, ge=0, le=1, description="Confidence 0-1")

class DetectedDependencies(BaseModel):
    dependencies: List[DetectedDependency]

class GraphService:
    def __init__(self, db: Session):
        self.db = db

    async def _ollama_generate_json(self, prompt: str, response_model: type, max_retries: int = 3) -> Optional[dict]:
        """Call Ollama raw /api/generate with format:json and retry logic."""
        import httpx
        for attempt in range(max_retries):
            try:
                async with httpx.AsyncClient(timeout=120.0) as client:
                    res = await client.post(
                        f"{settings.OLLAMA_BASE_URL}/api/generate",
                        json={
                            "model": settings.LLM_MODEL,
                            "prompt": prompt,
                            "options": {"num_predict": 2048},
                            "format": "json",
                            "keep_alive": "24h",
                            "stream": False
                        }
                    )
                    res.raise_for_status()
                    data = res.json()
                    raw = data.get("response", "")
                    parsed = json.loads(raw)
                    validated = response_model.model_validate(parsed)
                    return validated.model_dump()
            except Exception as e:
                logger.warning(f"Attempt {attempt+1}/{max_retries} failed: {e}")
                if attempt < max_retries - 1:
                    await asyncio.sleep(1.5 ** attempt)
        logger.error(f"All {max_retries} attempts failed for prompt")
        return None

    async def generate_graph(self, subject_id: uuid.UUID, resource_id: Optional[uuid.UUID] = None):
        """AI Pipeline: Extract concepts -> Detect dependencies -> Save Version."""
        query = self.db.query(ResourceChunk)
        if resource_id:
            query = query.filter(ResourceChunk.resource_id == resource_id)

        total = query.count()
        sample_size = min(50, total)
        if total > sample_size:
            block_size = min(15, total // 5)
            positions = [0, total // 4, total // 2, 3 * total // 4, total - block_size]
            selected = []
            rows = query.with_entities(ResourceChunk.chunk_index, ResourceChunk.id).order_by(ResourceChunk.chunk_index).all()
            all_indices = [r[0] for r in rows]
            for pos in positions:
                block = [r[1] for r in rows[pos:pos + block_size]]
                selected.extend(block)
            chunks = self.db.query(ResourceChunk).filter(ResourceChunk.id.in_(selected)).all()
            order = {rid: i for i, (_, rid) in enumerate(rows) if rid in selected}
            chunks.sort(key=lambda c: order.get(c.id, 0))
        else:
            chunks = query.all()

        context_text = "\n\n".join([c.text for c in chunks])

        # Look up subject name for generic prompt
        subject = self.db.query(Subject).filter(Subject.id == subject_id).first()
        domain = subject.name if subject else "this subject"

        extracted_concepts = await self._extract_concepts(context_text, domain)

        version_number = self.db.query(GraphVersion).filter(GraphVersion.subject_id == subject_id).count() + 1
        version = GraphVersion(
            id=uuid.uuid4(),
            subject_id=subject_id,
            version_number=version_number,
            created_by="AI",
            change_reason=f"Automated extraction from resource {resource_id if resource_id else 'subject'}"
        )
        self.db.add(version)

        if not chunks:
            query = self.db.query(ResourceChunk)
            if resource_id:
                query = query.filter(ResourceChunk.resource_id == resource_id)
            chunks = query.limit(50).all()

        db_concepts = []
        for c in extracted_concepts:
            existing = self.db.query(Concept).filter(
                Concept.subject_id == subject_id,
                Concept.name == c['name']
            ).first()

            if not existing:
                desc = c.get('description', '') or ''
                if len(desc.strip()) < 10:
                    desc = self._fill_description(c['name'], chunks)
                concept = Concept(
                    id=uuid.uuid4(),
                    name=c['name'],
                    description=desc,
                    subject_id=subject_id,
                    difficulty=c.get('difficulty', 3)
                )
                self.db.add(concept)
                db_concepts.append(concept)
            else:
                if not existing.description or len(existing.description.strip()) < 10:
                    existing.description = self._fill_description(c['name'], chunks)
                db_concepts.append(existing)

        self.db.commit()

        dependencies = await self._detect_dependencies(db_concepts, context_text)

        linked_names = set()
        for dep in dependencies:
            from_c = next((c for c in db_concepts if c.name == dep['from']), None)
            to_c = next((c for c in db_concepts if c.name == dep['to']), None)
            if from_c and to_c:
                dependency = ConceptDependency(
                    id=uuid.uuid4(),
                    graph_version_id=version.id,
                    from_concept_id=from_c.id,
                    to_concept_id=to_c.id,
                    reason=dep.get('reason'),
                    confidence=dep.get('confidence', 0.8)
                )
                self.db.add(dependency)
                linked_names.add(from_c.name)
                linked_names.add(to_c.name)

        unlinked = [c for c in db_concepts if c.name not in linked_names]
        if unlinked and chunks:
            chunk_texts = [(chunk.text or '').lower() for chunk in chunks]
            existing_adj = {}
            for dep in dependencies:
                existing_adj.setdefault(dep['from'], set()).add(dep['to'])
            for c in unlinked:
                name_lower = c.name.lower()
                matching = [i for i, t in enumerate(chunk_texts) if name_lower in t]
                if matching:
                    for i in matching:
                        for j in range(max(0, i - 2), min(len(chunks), i + 3)):
                            if j == i:
                                continue
                            neighbor_text = chunk_texts[j]
                            for other in db_concepts:
                                if other.name == c.name or other.name in linked_names:
                                    continue
                                if other.name.lower() in neighbor_text:
                                    visited = set([other.name])
                                    stack = [c.name]
                                    would_cycle = False
                                    while stack:
                                        node = stack.pop()
                                        for tgt in existing_adj.get(node, set()):
                                            if tgt not in visited:
                                                visited.add(tgt)
                                                if tgt == other.name:
                                                    would_cycle = True
                                                    break
                                                stack.append(tgt)
                                        if would_cycle:
                                            break
                                    if would_cycle:
                                        continue
                                    dep = ConceptDependency(
                                        id=uuid.uuid4(),
                                        graph_version_id=version.id,
                                        from_concept_id=other.id,
                                        to_concept_id=c.id,
                                        reason="Co-occurrence in adjacent chunks",
                                        confidence=0.5
                                    )
                                    self.db.add(dep)
                                    existing_adj.setdefault(other.name, set()).add(c.name)
                                    linked_names.add(c.name)
                                    break
                            if c.name in linked_names:
                                break
                    if c.name not in linked_names:
                        for first in db_concepts:
                            if first.name != c.name:
                                dep = ConceptDependency(
                                    id=uuid.uuid4(),
                                    graph_version_id=version.id,
                                    from_concept_id=first.id,
                                    to_concept_id=c.id,
                                    reason="Fallback structural link",
                                    confidence=0.3
                                )
                                self.db.add(dep)
                                linked_names.add(c.name)
                                break

        for ec in self.db.query(Concept).filter(
            Concept.subject_id == subject_id,
            Concept.description == None
        ).all():
            ec.description = self._fill_description(ec.name, chunks)
        for ec in self.db.query(Concept).filter(
            Concept.subject_id == subject_id,
            Concept.description == ''
        ).all():
            ec.description = self._fill_description(ec.name, chunks)
        self.db.commit()

        # Tag chunks with concept_ids for Memory-RAG fusion
        try:
            self.tag_chunks_with_concepts(subject_id, db_concepts)
        except Exception as te:
            logger.warning(f"Concept tagging failed (non-critical): {te}")

        return version

    def tag_chunks_with_concepts(self, subject_id: uuid.UUID, concepts: list = None):
        """Tag chunks using semantic concept routing instead of substring matching.

        Refreshes concept centroids first, then routes all chunks for this subject
        through the ConceptEmbeddingService. Falls back to substring match for any
        chunks that remain unassigned (graceful degradation).
        """
        logger = logging.getLogger(__name__)
        ces = ConceptEmbeddingService(self.db)

        # Step 1: Refresh centroids for the concepts that were just created
        if concepts:
            for c in concepts:
                try:
                    ces.refresh_centroid(c)
                except Exception as e:
                    logger.warning(f"Centroid refresh skipped for {c.name}: {e}")
        else:
            concepts = self.db.query(Concept).filter(
                Concept.subject_id == subject_id
            ).all()
            ces.refresh_all_centroids(subject_id)

        # Step 2: Route all unassigned chunks via semantic search
        assigned = ces.backfill_unassigned_chunks(subject_id)

        # Step 3: Graceful degradation — any remaining unassigned chunks get
        # substring matching as a fallback
        vs = VectorService()
        remaining = []
        for c in concepts:
            resource_ids = [str(r.id) for r in self.db.query(Resource.id).filter(
                Resource.subject_id == subject_id
            ).all()]
            for rid in resource_ids:
                offset = None
                while True:
                    pts, offset = vs.qdrant.scroll(
                        collection_name=vs.collection_name,
                        limit=100,
                        offset=offset,
                        scroll_filter=rest.Filter(
                            must=[rest.FieldCondition(
                                key="resource_id",
                                match=rest.MatchValue(value=rid)
                            )]
                        ),
                        with_payload=True,
                        with_vectors=False,
                    )
                    for p in pts:
                        if not p.payload.get("concept_id", ""):
                            remaining.append(p)
                    if offset is None:
                        break

        fallback_tagged = 0
        for pt in remaining:
            text = (pt.payload.get("text") or pt.payload.get("text_preview") or "").lower()
            matched = [c for c in concepts if c.name.lower() in text]
            if matched:
                vs.qdrant.set_payload(
                    collection_name=vs.collection_name,
                    payload={"concept_id": str(matched[0].id)},
                    points=[pt.id]
                )
                fallback_tagged += 1

        if fallback_tagged:
            logger.info(f"Fallback substring tagging: {fallback_tagged} chunks")

        total = assigned + fallback_tagged
        logger.info(f"Semantic tagging complete: {total} chunks tagged for subject {subject_id}")
        return total

    @staticmethod
    def _fill_description(name: str, chunks: list) -> str:
        name_lower = name.lower()
        seen = set()
        for chunk in chunks:
            text = (chunk.text or '')
            if name_lower in text.lower():
                words = text.split()
                if len(words) > 10:
                    return ' '.join(words[:50])
            seen.add(chunk.id)
        try:
            from database import SessionLocal
            from models import ResourceChunk
            db = SessionLocal()
            hit = db.query(ResourceChunk).filter(
                ResourceChunk.text.ilike(f'%{name}%')
            ).first()
            db.close()
            if hit and hit.id not in seen:
                words = (hit.text or '').split()
                if len(words) > 10:
                    return ' '.join(words[:50])
        except Exception:
            pass
        return f"A core concept in {name}, covering key principles and practices in this domain."

    async def _extract_concepts(self, context: str, domain: str) -> List[Dict]:
        prompt = f"""Extract individual concepts from the text below about {domain}.
Each concept should be a specific, teachable topic (e.g., "Process", "Thread", "Paging", "Semaphore", "Deadlock").
DO NOT extract broad course-level categories like "Computer Science" or "Algorithms".
Focus on the most granular, specific topics mentioned.
Every concept MUST have a non-empty description (2-3 sentences).
Return a JSON object with a "concepts" array of objects with "name", "description", and "difficulty" (1-5).

TEXT:
{context[:8000]}"""

        result = await self._ollama_generate_json(prompt, ExtractedConcepts)
        if result and result.get('concepts'):
            return result['concepts']
        logger.warning("Concept extraction returned empty, using fallback")
        return []

    async def _detect_dependencies(self, concepts: List[Concept], context: str) -> List[Dict]:
        all_deps = []
        concept_names = [c.name for c in concepts]

        batch_size = 6
        for i in range(0, len(concept_names), batch_size):
            batch = concept_names[i:i + batch_size]
            prompt = f"""Given these concepts: {", ".join(batch)}
Identify ALL prerequisite relationships between them (A must be understood before B).
Every concept in the list should appear in at least one edge.
Connect each concept to related concepts whenever possible.
Return a JSON object with a "dependencies" array of objects with "from_concept", "to_concept", "reason", and "confidence" (0-1).

CONTEXT:
{context[:4000]}"""

            result = await self._ollama_generate_json(prompt, DetectedDependencies)
            if result and result.get('dependencies'):
                for dep in result['dependencies']:
                    dep['from'] = dep.pop('from_concept')
                    dep['to'] = dep.pop('to_concept')
                all_deps.extend(result['dependencies'])
            await asyncio.sleep(0.5)

        return all_deps

    def log_feedback(self, student_id: uuid.UUID, subject_id: uuid.UUID, action: str, before: Dict, after: Dict):
        feedback = GraphFeedback(
            id=uuid.uuid4(),
            student_id=student_id,
            subject_id=subject_id,
            action=action,
            before_state=before,
            after_state=after
        )
        self.db.add(feedback)
        self.db.commit()
