import logging
import uuid
import json
import re
from typing import List, Dict, Optional
from sqlalchemy.orm import Session
from litellm import completion
from models import Concept, ConceptDependency, GraphVersion, Resource, ResourceChunk, GraphFeedback
from config import settings

logger = logging.getLogger(__name__)

class GraphService:
    def __init__(self, db: Session):
        self.db = db

    async def generate_graph(self, subject_id: uuid.UUID, resource_id: Optional[uuid.UUID] = None):
        """
        AI Pipeline: Extract concepts -> Detect dependencies -> Save Version.
        """
        # 1. Fetch Context (Sample chunks evenly across the resource)
        query = self.db.query(ResourceChunk)
        if resource_id:
            query = query.filter(ResourceChunk.resource_id == resource_id)

        total = query.count()
        sample_size = min(50, total)
        if total > sample_size:
            # Take blocks of consecutive chunks from early, mid, and late sections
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

        # 2. Extract Concepts
        extracted_concepts = await self._extract_concepts(context_text)
        
        # 3. Save Concepts & Create Version
        version_number = self.db.query(GraphVersion).filter(GraphVersion.subject_id == subject_id).count() + 1
        version = GraphVersion(
            id=uuid.uuid4(),
            subject_id=subject_id,
            version_number=version_number,
            created_by="AI",
            change_reason=f"Automated extraction from resource {resource_id if resource_id else 'subject'}"
        )
        self.db.add(version)

        # Collect chunks for description generation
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
                # Update empty descriptions on existing concepts
                if not existing.description or len(existing.description.strip()) < 10:
                    existing.description = self._fill_description(c['name'], chunks)
                db_concepts.append(existing)
        
        self.db.commit()

        # 4. Detect Dependencies
        dependencies = await self._detect_dependencies(db_concepts, context_text)

        # Build set of already-linked names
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

        # Supplement with keyword co-occurrence edges for unlinked concepts
        unlinked = [c for c in db_concepts if c.name not in linked_names]
        if unlinked and chunks:
            chunk_texts = [(chunk.text or '').lower() for chunk in chunks]
            # Build adjacency for cycle detection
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
                                    # Cycle check: would other -> c create a cycle?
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
                        # Still unlinked — link to the first LLM-detected concept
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
        
        # Post-generation cleanup: fill empty descriptions for ALL subject concepts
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
        return version

    @staticmethod
    def _fill_description(name: str, chunks: list) -> str:
        """Find the best chunk that mentions this concept and use it as description."""
        name_lower = name.lower()
        seen = set()
        for chunk in chunks:
            text = (chunk.text or '')
            if name_lower in text.lower():
                words = text.split()
                if len(words) > 10:
                    return ' '.join(words[:50])
            seen.add(chunk.id)
        # Fallback: query any chunk containing the name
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

    @staticmethod
    def _extract_json(text: str):
        """Extract JSON from model response that may include markdown or prose."""
        # Try to find JSON array or object in the response
        text = text.strip()
        # Remove markdown code fences
        text = re.sub(r'^```(?:json)?\s*', '', text)
        text = re.sub(r'\s*```$', '', text)
        # Find first [ or { and try to parse from there
        for start_char, end_char in [('[', ']'), ('{', '}')]:
            start = text.find(start_char)
            if start >= 0:
                # Find matching end
                depth = 0
                for i in range(start, len(text)):
                    if text[i] == start_char: depth += 1
                    elif text[i] == end_char: depth -= 1
                    if depth == 0:
                        candidate = text[start:i+1]
                        try:
                            return json.loads(candidate)
                        except json.JSONDecodeError:
                            continue
        # Last resort: try parsing the whole thing
        return json.loads(text)

    async def _extract_concepts(self, context: str) -> List[Dict]:
        prompt = f"""
        Extract individual operating-system-level concepts from the text below.
        Each concept should be a specific, teachable topic (e.g., "Process", "Thread", "Paging", "Semaphore", "Deadlock").
        DO NOT extract broad course-level categories like "Computer Science" or "Algorithms".
        Focus on the most granular, specific topics mentioned.
        Every concept MUST have a non-empty description (2-3 sentences).
        Return ONLY a JSON array of objects with 'name', 'description', and 'difficulty' (1-5).
        Do not include any text outside the JSON array.
        
        TEXT:
        {context[:8000]}
        """
        try:
            response = completion(
                model=f"ollama/{settings.LLM_MODEL}",
                messages=[{"role": "user", "content": prompt}],
                api_base=settings.OLLAMA_BASE_URL,
            )
            content = response.choices[0].message.content
            data = self._extract_json(content)
            if isinstance(data, dict):
                if 'name' in data and 'description' in data:
                    return [data]
                for key in ('concepts', 'objects', 'items', 'topics', 'results'):
                    if key in data:
                        val = data[key]
                        return val if isinstance(val, list) else [val]
                return []
            return data if isinstance(data, list) else [data]
        except Exception as e:
            logger.error(f"Concept extraction failed: {e}")
            return []

    async def _detect_dependencies(self, concepts: List[Concept], context: str) -> List[Dict]:
        concept_names = [c.name for c in concepts]
        prompt = f"""
        Given these concepts: {", ".join(concept_names)}
        Identify ALL prerequisite relationships between them (A must be understood before B).
        Every concept should appear in at least one edge (either as source or target).
        Connect each concept to related concepts whenever possible.
        Return ONLY a JSON array of objects with 'from', 'to', 'reason', and 'confidence' (0-1).
        Do not include any text outside the JSON array.
        
        CONTEXT:
        {context[:4000]}
        """
        try:
            response = completion(
                model=f"ollama/{settings.LLM_MODEL}",
                messages=[{"role": "user", "content": prompt}],
                api_base=settings.OLLAMA_BASE_URL,
            )
            content = response.choices[0].message.content
            data = self._extract_json(content)
            if isinstance(data, dict):
                if 'from' in data and 'to' in data:
                    return [data]
                for key in ('dependencies', 'objects', 'items', 'edges', 'relationships'):
                    if key in data:
                        val = data[key]
                        return val if isinstance(val, list) else [val]
                return []
            return data if isinstance(data, list) else [data]
        except Exception as e:
            logger.error(f"Dependency detection failed: {e}")
            return []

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
