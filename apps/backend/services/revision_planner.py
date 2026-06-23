"""Phase 6E — Revision Planner

Uses prediction scores, SM-2 data, and LearningOrchestrator priority
to produce a multi-day study schedule.

Input:  student_id, subject_id, days (default 7)
Output: {
  "plan": [
    {
      "day": 1,
      "date": "2026-06-23",
      "total_minutes": 60,
      "sessions": [
        {"concept_name": "...", "action": "review", "minutes": 10, "why": "..."},
        ...
      ]
    },
    ...
  ],
  "summary": {
    "total_concepts": 20,
    "total_minutes": 420,
    "review_sessions": 10,
    "study_sessions": 8,
    "quiz_sessions": 2,
  }
}
"""
import uuid
from collections import defaultdict
from datetime import datetime, timezone, timedelta

from database import SessionLocal
from models import (
    Concept, MasteryRecord, LearningEvent,
    GraphVersion, ConceptDependency,
)
from services.learning_orchestrator import LearningOrchestrator

# Max study time per day (minutes)
MAX_MIN_PER_DAY = 90
# Min session length
MIN_SESSION_MIN = 5


class RevisionPlanner:
    def __init__(self):
        self.db = SessionLocal()
        self.orchestrator = LearningOrchestrator()

    def close(self):
        self.orchestrator.close()
        self.db.close()

    def generate_plan(self, student_id: str, subject_id: str, days: int = 7) -> dict:
        sid = uuid.UUID(student_id)
        subj_id = uuid.UUID(subject_id)
        now = datetime.now(timezone.utc)

        # --- Get all candidates from orchestrator (reuses priority logic) ---
        # We bypass the single-next-action and get the full ranked list
        next_action = self.orchestrator.get_next_action(student_id, subject_id)
        all_candidates = self._get_all_candidates(sid, subj_id)

        if not all_candidates:
            return {"plan": [], "summary": {"total_concepts": 0, "total_minutes": 0, "sessions": 0}}

        # --- Separate into buckets ---
        due_reviews = [c for c in all_candidates if c["action"] == "review" and c.get("next_review_due")]
        stale = [c for c in all_candidates if c["action"] == "review" and not c.get("next_review_due")]
        studies = [c for c in all_candidates if c["action"] == "study"]
        quizzes = [c for c in all_candidates if c["action"] == "quiz"]
        explores = [c for c in all_candidates if c["action"] == "explore"]

        # Sort each bucket by priority descending
        due_reviews.sort(key=lambda x: -x["priority"])
        stale.sort(key=lambda x: -x["priority"])
        studies.sort(key=lambda x: -x["priority"])
        quizzes.sort(key=lambda x: -x["priority"])
        explores.sort(key=lambda x: -x["priority"])

        # --- Build day-by-day plan ---
        plan = []
        used_concepts = set()

        for day_offset in range(days):
            day_date = (now + timedelta(days=day_offset)).strftime("%Y-%m-%d")
            sessions = []
            day_minutes = 0

            # Day 1: due reviews first (highest urgency)
            if day_offset == 0:
                for c in due_reviews:
                    if c["concept_id"] in used_concepts:
                        continue
                    mins = min(c["estimated_minutes"], MAX_MIN_PER_DAY - day_minutes)
                    if mins < MIN_SESSION_MIN or day_minutes + mins > MAX_MIN_PER_DAY:
                        continue
                    sessions.append({
                        "concept_name": c["concept_name"],
                        "action": "review",
                        "minutes": mins,
                        "priority": round(c["priority"], 3),
                        "why": c["why"],
                        "reason_chain": c.get("reason_chain", []),
                    })
                    used_concepts.add(c["concept_id"])
                    day_minutes += mins
                    if day_minutes >= MAX_MIN_PER_DAY:
                        break

            # Fill remaining day minutes with stale reviews + studies + quizzes
            # Priority: stale > explore > study > quiz
            buckets = [stale, explores, studies, quizzes]
            bucket_labels = ["review", "explore", "study", "quiz"]
            for bucket, label in zip(buckets, bucket_labels):
                for c in bucket:
                    if c["concept_id"] in used_concepts:
                        continue
                    mins = min(c["estimated_minutes"], MAX_MIN_PER_DAY - day_minutes)
                    if mins < MIN_SESSION_MIN or day_minutes + mins > MAX_MIN_PER_DAY:
                        continue
                    sessions.append({
                        "concept_name": c["concept_name"],
                        "action": label,
                        "minutes": mins,
                        "priority": round(c["priority"], 3),
                        "why": c["why"],
                        "reason_chain": c.get("reason_chain", []),
                    })
                    used_concepts.add(c["concept_id"])
                    day_minutes += mins
                    if day_minutes >= MAX_MIN_PER_DAY:
                        break

            if sessions:
                plan.append({
                    "day": day_offset + 1,
                    "date": day_date,
                    "total_minutes": day_minutes,
                    "session_count": len(sessions),
                    "sessions": sessions,
                })

        # --- Summary ---
        total_minutes = sum(d["total_minutes"] for d in plan)
        all_sessions = [s for d in plan for s in d["sessions"]]
        summary = {
            "total_concepts": len(used_concepts),
            "total_minutes": total_minutes,
            "total_days": len(plan),
            "review_sessions": sum(1 for s in all_sessions if s["action"] == "review"),
            "study_sessions": sum(1 for s in all_sessions if s["action"] == "study"),
            "quiz_sessions": sum(1 for s in all_sessions if s["action"] == "quiz"),
            "explore_sessions": sum(1 for s in all_sessions if s["action"] == "explore"),
            "avg_min_per_day": round(total_minutes / len(plan), 1) if plan else 0,
        }

        return {
            "plan": plan,
            "summary": summary,
            "student_id": student_id,
            "subject_id": subject_id,
            "generated_at": now.isoformat(),
            "days_requested": days,
        }

    def _get_all_candidates(self, student_id: uuid.UUID, subject_id: uuid.UUID) -> list:
        """Replicate orchestrator candidate logic for all concepts (not just top)."""
        from collections import defaultdict
        now = datetime.now(timezone.utc)

        concepts = self.db.query(Concept).filter(Concept.subject_id == subject_id).all()
        concept_names = {str(c.id): c.name for c in concepts}

        # --- Prediction scores (same formula) ---
        from models import ExamPaper, ExamTopicFrequency, ConceptMasterySnapshot, ConfusionPattern
        paper = self.db.query(ExamPaper).first()
        freq_map = {}
        if paper:
            for f in self.db.query(ExamTopicFrequency).filter(
                ExamTopicFrequency.paper_id == paper.id
            ).all():
                freq_map[str(f.concept_id)] = f.frequency_count
        max_freq = max(freq_map.values()) if freq_map else 1

        pr_map = {}
        for c in concepts:
            if c.page_rank is not None:
                pr_map[str(c.id)] = c.page_rank
        max_pr = max(pr_map.values()) if pr_map else 1

        snapshots = self.db.query(ConceptMasterySnapshot).filter(
            ConceptMasterySnapshot.student_id == student_id
        ).order_by(ConceptMasterySnapshot.timestamp.desc()).all()
        weak_map = {}
        seen = set()
        for s in snapshots:
            cid = str(s.concept_id)
            if cid not in seen:
                seen.add(cid)
                weak_map[cid] = 1.0 - s.score

        chunk_counts = {str(c.id): (c.chunk_count or 0) for c in concepts}
        total_chunks = sum(chunk_counts.values())

        # --- SM-2 / LearningEvents ---
        records = self.db.query(MasteryRecord).filter(
            MasteryRecord.student_id == student_id
        ).all()
        mastery_map = {}
        for r in records:
            mastery_map[str(r.concept_id)] = r

        events = self.db.query(LearningEvent).filter(
            LearningEvent.student_id == student_id,
        ).all()
        last_review_map = {}
        review_count_map = defaultdict(int)
        quiz_fail_map = defaultdict(int)
        quiz_pass_map = defaultdict(int)
        for e in events:
            cid = str(e.concept_id) if e.concept_id else None
            if not cid:
                continue
            if e.event_type == "concept_reviewed":
                review_count_map[cid] += 1
                if e.occurred_at and (cid not in last_review_map or e.occurred_at > last_review_map[cid]):
                    last_review_map[cid] = e.occurred_at
            elif e.event_type == "quiz_failed":
                quiz_fail_map[cid] += 1
            elif e.event_type == "quiz_passed":
                quiz_pass_map[cid] += 1

        # --- Graph edges ---
        gv = self.db.query(GraphVersion).filter(
            GraphVersion.subject_id == subject_id
        ).order_by(GraphVersion.version_number.desc()).first()
        adjacency = defaultdict(set)
        if gv:
            deps = self.db.query(ConceptDependency).filter(
                ConceptDependency.graph_version_id == gv.id
            ).all()
            for d in deps:
                adjacency[str(d.from_concept_id)].add(str(d.to_concept_id))

        # --- ConfusionPatterns ---
        cp_map = {}
        for cp in self.db.query(ConfusionPattern).filter(
            ConfusionPattern.student_id == student_id
        ).all():
            cp_map[str(cp.concept_id)] = cp

        # --- Build candidates (same logic as orchestrator) ---
        W_FREQ, W_PR, W_WEAK, W_COV = 0.35, 0.25, 0.25, 0.15
        STALE_DAYS = 3
        MIN_PER_CHUNK = 2
        MIN_PER_REVIEW = 5
        MIN_PER_QUIZ = 10

        candidates = []
        for c in concepts:
            cid = str(c.id)
            mr = mastery_map.get(cid)

            freq_norm = freq_map.get(cid, 0) / max_freq if max_freq else 0
            pr_norm = pr_map.get(cid, 0) / max_pr if max_pr else 0
            weak = weak_map.get(cid, 0.5)
            strength = 1.0 - weak
            cov = chunk_counts.get(cid, 0) / total_chunks if total_chunks else 0
            prediction_score = W_FREQ * freq_norm + W_PR * pr_norm + W_WEAK * strength + W_COV * cov

            mastery = mr.score if mr and mr.score is not None else 0.5
            forgetting_risk = mr.forgetting_risk if mr and mr.forgetting_risk is not None else 0.5
            next_review = mr.next_review_at if mr else None
            last_review = last_review_map.get(cid)
            review_count = review_count_map.get(cid, 0)
            quiz_fails = quiz_fail_map.get(cid, 0)
            quiz_passes = quiz_pass_map.get(cid, 0)
            total_quiz = quiz_fails + quiz_passes
            fail_rate = quiz_fails / total_quiz if total_quiz > 0 else 0
            chunk_count = chunk_counts.get(cid, 0)
            has_mastery = mr is not None
            cp = cp_map.get(cid)

            # Same priority tiers as orchestrator
            if next_review and next_review <= now:
                priority = 1.0 + prediction_score
                action = "review"
                why = f"SM-2 due — last reviewed {last_review.strftime('%b %d') if last_review else 'never'}"
            elif last_review and (now - last_review).total_seconds() / 86400 > STALE_DAYS:
                days_since = (now - last_review).total_seconds() / 86400
                priority = 0.8 + prediction_score * 0.15
                action = "review"
                why = f"Not reviewed in {int(days_since)} days"
            elif prediction_score > 0.5 and mastery < 0.5:
                priority = 0.7 + (1.0 - mastery) * 0.2
                action = "study"
                why = f"High exam prob ({prediction_score:.0%}) + low mastery ({mastery:.0%})"
            elif forgetting_risk > 0.7 and has_mastery:
                priority = 0.6 + forgetting_risk * 0.2
                action = "review"
                why = f"Forgetting risk {forgetting_risk:.0%}"
            elif total_quiz >= 2 and fail_rate > 0.5:
                priority = 0.5 + fail_rate * 0.3
                action = "quiz"
                why = f"Failed {quiz_fails}/{total_quiz} quizzes"
            elif last_review is None and prediction_score > 0.4:
                priority = 0.4 + prediction_score * 0.3
                action = "study"
                why = f"Never reviewed — prediction {prediction_score:.0%}"
            else:
                priority = prediction_score * (1.0 - mastery)
                action = "study"
                why = f"pred={prediction_score:.0%} mastery={mastery:.0%}"

            if action == "review":
                est_min = max(MIN_PER_REVIEW, chunk_count * MIN_PER_CHUNK * 0.3)
            elif action == "quiz":
                est_min = MIN_PER_QUIZ
            elif action == "study":
                est_min = max(10, chunk_count * MIN_PER_CHUNK)
            else:
                est_min = 15

            reason_chain = []
            if prediction_score > 0.5:
                reason_chain.append(f"Exam prob {prediction_score:.0%}")
            if mastery < 0.5:
                reason_chain.append(f"Mastery {mastery:.0%}")
            if forgetting_risk > 0.5:
                reason_chain.append(f"Forget risk {forgetting_risk:.0%}")
            if last_review:
                days_since = (now - last_review).total_seconds() / 86400
                reason_chain.append(f"Last rev {int(days_since)}d ago")
            if total_quiz > 0:
                reason_chain.append(f"Quiz {quiz_passes}p/{quiz_fails}f")

            # Prerequisite awareness
            top_neighbor_weak = False
            if cid in adjacency:
                for nid in adjacency[cid]:
                    n_mastery = mastery_map.get(nid)
                    if n_mastery and n_mastery.score and n_mastery.score < 0.4:
                        top_neighbor_weak = True
                        break

            if top_neighbor_weak and action not in ("review", "quiz"):
                action = "explore"
                why = f"Prerequisite for connected concept — weak mastery ({mastery:.0%})"

            candidates.append({
                "concept_id": cid,
                "concept_name": c.name,
                "prediction_score": round(prediction_score, 4),
                "mastery": round(mastery, 4),
                "forgetting_risk": round(forgetting_risk, 4),
                "priority": round(priority, 4),
                "action": action,
                "estimated_minutes": est_min,
                "chunk_count": chunk_count,
                "why": why,
                "reason_chain": reason_chain,
                "next_review_due": next_review.isoformat() if next_review else None,
                "last_reviewed": last_review.isoformat() if last_review else None,
                "has_mastery_record": has_mastery,
            })

        candidates.sort(key=lambda x: -x["priority"])
        return candidates


if __name__ == "__main__":
    planner = RevisionPlanner()
    plan = planner.generate_plan(
        "00000000-0000-0000-0000-000000000000",
        "00000000-0000-0000-0000-000000000000",
        days=3,
    )

    print(f"Plan for {plan['summary']['total_days']} days:")
    print(f"  Concepts: {plan['summary']['total_concepts']}")
    print(f"  Total time: {plan['summary']['total_minutes']} min")
    print(f"  Reviews: {plan['summary']['review_sessions']}")
    print(f"  Study:   {plan['summary']['study_sessions']}")
    print(f"  Quiz:    {plan['summary']['quiz_sessions']}")
    print(f"  Explore: {plan['summary']['explore_sessions']}")
    print()

    for day in plan["plan"]:
        print(f"\nDay {day['day']} ({day['date']}) — {day['total_minutes']} min:")
        for s in day["sessions"]:
            print(f"  [{s['action']:>7s}] {s['concept_name']:35s} {s['minutes']:3d}min  {s['why']}")

    planner.close()
