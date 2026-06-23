"""Phase 6H — Lesson Generator

Generates personalized lessons for any concept by consuming:
  - Memory Engine (mastery, confusion, forgetting risk)
  - Exam Intelligence (prediction score, frequency)
  - Knowledge Graph (neighbors, PageRank)
  - Diagram Engine (visual explanation)
  - Quiz Generator (quick check)
  - LLM (explanations and examples only)

LLM is reserved for generating explanations/examples only.
All structural decisions are data-driven (low hallucination risk).

Lesson structure:
  1. Why This Matters  (motivation)
  2. Core Idea         (concise explanation)
  3. Visual            (SVG diagram)
  4. Real Example      (applied context)
  5. Common Mistakes   (error patterns)
  6. Quick Check       (MCQ)
"""
import uuid, json, logging
from typing import Optional

from database import SessionLocal
from models import Concept, MasteryRecord, ConfusionPattern, LearningEvent, GraphVersion, ConceptDependency
from config import settings
import httpx

logger = logging.getLogger(__name__)

SUBJECT_ID = uuid.UUID("00000000-0000-0000-0000-000000000000")


def _determine_level(mastery: Optional[float]) -> str:
    if mastery is None:
        return "beginner"
    if mastery < 0.3:
        return "beginner"
    if mastery < 0.6:
        return "intermediate"
    if mastery < 0.8:
        return "advanced"
    return "challenge"


def _level_instruction(level: str) -> str:
    return {
        "beginner": "Use analogies and simple language. Avoid jargon. Focus on foundational understanding.",
        "intermediate": "Use technical terms with brief definitions. Show how the concept connects to others.",
        "advanced": "Use precise technical language. Discuss trade-offs and implementation details.",
        "challenge": "Ask analysis questions. Compare with alternative approaches. Discuss edge cases.",
    }.get(level, "Use clear language appropriate for the topic.")


class LessonGenerator:
    def __init__(self):
        self.db = SessionLocal()

    def close(self):
        self.db.close()

    def generate(self, concept_id: str, student_id: str = "00000000-0000-0000-0000-000000000000") -> dict:
        cid = uuid.UUID(concept_id)
        sid = uuid.UUID(student_id)

        concept = self.db.query(Concept).filter(Concept.id == cid).first()
        if not concept:
            return {"error": "Concept not found"}

        # ── 1. Student state ──────────────────────────────────────
        mr = self.db.query(MasteryRecord).filter(
            MasteryRecord.concept_id == cid,
            MasteryRecord.student_id == sid,
        ).first()
        mastery = mr.score if mr and mr.score is not None else None
        forgetting_risk = mr.forgetting_risk if mr and mr.forgetting_risk is not None else None
        quiz_count = mr.quiz_count if mr else 0
        failure_count = mr.failure_count if mr else 0

        cp = self.db.query(ConfusionPattern).filter(
            ConfusionPattern.concept_id == cid,
            ConfusionPattern.student_id == sid,
        ).first()
        confusion = cp.flagged_for_review if cp else False
        consecutive_fails = cp.consecutive_failures if cp else 0

        level = _determine_level(mastery)
        level_instruction = _level_instruction(level)

        # ── 2. Graph context (neighbors, PageRank) ────────────────
        gv = self.db.query(GraphVersion).filter(
            GraphVersion.subject_id == SUBJECT_ID
        ).order_by(GraphVersion.version_number.desc()).first()

        neighbors = []
        if gv:
            edges = self.db.query(ConceptDependency).filter(
                ConceptDependency.graph_version_id == gv.id,
                ConceptDependency.from_concept_id == cid,
            ).order_by(ConceptDependency.confidence.desc()).limit(8).all()
            seen = set()
            for e in edges:
                c = self.db.query(Concept).filter(Concept.id == e.to_concept_id).first()
                if c and c.name not in seen:
                    seen.add(c.name)
                    neighbors.append(c.name)
            # Also check reverse direction (graph is bidirectional)
            if len(neighbors) < 4:
                rev_edges = self.db.query(ConceptDependency).filter(
                    ConceptDependency.graph_version_id == gv.id,
                    ConceptDependency.to_concept_id == cid,
                ).order_by(ConceptDependency.confidence.desc()).limit(8).all()
                for e in rev_edges:
                    c = self.db.query(Concept).filter(Concept.id == e.from_concept_id).first()
                    if c and c.name not in seen:
                        seen.add(c.name)
                        neighbors.append(c.name)
                        if len(neighbors) >= 8:
                            break

        pagerank = concept.page_rank or 0

        # ── 3. Build lesson blocks ────────────────────────────────
        blocks = []

        # Block 1: Why This Matters
        why = self._generate_why(concept.name, concept.description or "", level_instruction)
        blocks.append({
            "type": "why",
            "title": "Why This Matters",
            "content": why,
        })

        # Block 2: Core Idea
        core = self._generate_core(concept.name, concept.description or "", level_instruction, neighbors[:3])
        blocks.append({
            "type": "core",
            "title": "Core Idea",
            "content": core,
        })

        # Block 3: Visual (delegates to Diagram Engine)
        from services.diagram_engine import DiagramEngine
        de = DiagramEngine()
        try:
            diagram = de.generate(concept_id)
            blocks.append({
                "type": "visual",
                "title": "Visual Explanation",
                "diagram_type": diagram.get("diagram_type", "hierarchy"),
                "svg": diagram.get("svg", ""),
                "neighbors": diagram.get("neighbors", []),
            })
        finally:
            de.close()

        # Block 4: Real Example
        example = self._generate_example(concept.name, level_instruction)
        blocks.append({
            "type": "example",
            "title": "Real Example",
            "content": example,
        })

        # Block 5: Common Mistakes
        mistakes = self._generate_mistakes(concept.name, level_instruction, confusion, consecutive_fails)
        blocks.append({
            "type": "mistakes",
            "title": "Common Mistakes",
            "content": mistakes,
        })

        # Block 6: Quick Check (delegates to Quiz Generator)
        from services.quiz_generator import QuizGenerator
        qg = QuizGenerator()
        try:
            import asyncio
            quiz = asyncio.run(qg.generate(
                concept_id=concept_id,
                student_id=student_id,
                question_type="mcq",
                count=1,
                difficulty="easy" if level in ("beginner",) else "medium",
            ))
            quick_check = quiz.get("questions", [{}])[0] if quiz.get("questions") else {}
            blocks.append({
                "type": "quick_check",
                "title": "Quick Check",
                "question": quick_check.get("question", ""),
                "options": quick_check.get("options", []),
                "answer": quick_check.get("answer", ""),
                "explanation": quick_check.get("explanation", ""),
            })
        finally:
            qg.close()

        # ── 4. Lesson plan metadata ───────────────────────────────
        return {
            "concept_id": concept_id,
            "concept_name": concept.name,
            "description": concept.description or "",
            "student_level": level,
            "mastery": round(mastery, 4) if mastery else None,
            "forgetting_risk": round(forgetting_risk, 4) if forgetting_risk else None,
            "confusion_flagged": confusion,
            "pagerank": pagerank,
            "related_concepts": neighbors[:8],
            "estimated_minutes": self._estimate_time(level),
            "blocks": blocks,
        }

    def _llm(self, prompt: str) -> str:
        """Call Ollama for text generation."""
        try:
            import asyncio
            res = asyncio.run(self._async_llm(prompt))
            return res
        except Exception as e:
            logger.warning(f"LLM call failed: {e}")
            return ""

    async def _async_llm(self, prompt: str) -> str:
        async with httpx.AsyncClient(timeout=120.0) as client:
            res = await client.post(
                f"{settings.OLLAMA_BASE_URL}/api/generate",
                json={
                    "model": settings.LLM_MODEL,
                    "prompt": prompt,
                    "options": {"num_predict": 512},
                    "stream": False,
                }
            )
            res.raise_for_status()
            return res.json().get("response", "")

    def _generate_why(self, name: str, desc: str, level: str) -> str:
        prompt = f"""You are creating a short lesson about "{name}" for a student.

Concept: {name}
Description: {desc}

Write a 2-3 sentence "Why This Matters" section explaining why this concept is important in operating systems.

{level}

Return ONLY the explanation text, no JSON or formatting."""
        return self._llm(prompt) or f"{name} is a fundamental concept in operating systems that enables efficient resource management and system coordination."

    def _generate_core(self, name: str, desc: str, level: str, neighbors: list) -> str:
        rel = ""
        if neighbors:
            rel = f"Related concepts: {', '.join(neighbors[:3])}."
        prompt = f"""You are creating a short lesson about "{name}" for a student.

Concept: {name}
Description: {desc}
{rel}

Write a 3-4 sentence "Core Idea" section explaining the fundamental concept.

{level}

Return ONLY the explanation text, no JSON or formatting."""
        return self._llm(prompt) or desc or f"{name} is a core operating system mechanism."

    def _generate_example(self, name: str, level: str) -> str:
        prompt = f"""You are creating a short lesson about "{name}" for a student.

Write a 2-3 sentence concrete example showing how this concept works in practice.

{level}

Return ONLY the example text, no JSON or formatting."""
        return self._llm(prompt) or f"For example, in an operating system, {name.lower()} determines how system resources are allocated and managed."

    def _generate_mistakes(self, name: str, level: str, confusion: bool, fails: int) -> str:
        fail_context = ""
        if confusion:
            fail_context = "The student has been flagged as confused about this topic."
        elif fails > 0:
            fail_context = f"The student has failed {fails} quiz attempts on this topic."

        prompt = f"""You are creating a short lesson about "{name}" for a student.

{fail_context}

Write 2-3 common mistakes students make when learning about "{name}", and how to avoid each one.

{level}

Return ONLY the explanation text, no JSON or formatting."""
        return self._llm(prompt) or f"Common mistakes include confusing {name.lower()} with related concepts, and misapplying the core principles."

    def _estimate_time(self, level: str) -> int:
        return {"beginner": 15, "intermediate": 12, "advanced": 10, "challenge": 8}.get(level, 12)
