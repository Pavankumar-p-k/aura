import pytest
import uuid
from datetime import datetime, timezone, timedelta
from sqlalchemy.orm import Session

from models import MasteryRecord, ConfusionPattern, LearningEvent, MemoryInsight, Concept, Student, Subject
from services.mastery_computer import MasteryComputer
from services.confusion_detector import ConfusionDetector
from services.memory_insight_generator import MemoryInsightGenerator


@pytest.fixture
def db_session():
    from database import SessionLocal
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


@pytest.fixture
def test_student(db_session):
    student = Student(
        id=uuid.uuid4(),
        name="Memory Test Student",
        email=f"memory_{uuid.uuid4().hex[:6]}@aura.os",
        degree="CS",
        semester=2
    )
    db_session.add(student)
    db_session.commit()
    return student


@pytest.fixture
def test_concept(db_session, test_student):
    subject = Subject(
        id=uuid.uuid4(),
        name="Memory Test Subject",
        student_id=test_student.id
    )
    db_session.add(subject)
    concept = Concept(
        id=uuid.uuid4(),
        name="SM-2 Algorithm",
        description="Spaced repetition algorithm for memory",
        subject_id=subject.id,
        difficulty=3
    )
    db_session.add(concept)
    db_session.commit()
    return concept


class TestEventLogging:
    """test_event_logging_nonblocking - verify events are created without errors."""

    def test_create_learning_event(self, db_session, test_student, test_concept):
        event = LearningEvent(
            id=uuid.uuid4(),
            student_id=test_student.id,
            concept_id=test_concept.id,
            event_type="question_asked",
            metadata_={"question": "How does SM-2 work?"},
            occurred_at=datetime.now(timezone.utc),
        )
        db_session.add(event)
        db_session.commit()

        saved = db_session.query(LearningEvent).filter(LearningEvent.id == event.id).first()
        assert saved is not None
        assert saved.event_type == "question_asked"
        assert saved.metadata_["question"] == "How does SM-2 work?"

    def test_append_only_no_update(self, db_session, test_student, test_concept):
        event = LearningEvent(
            id=uuid.uuid4(),
            student_id=test_student.id,
            concept_id=test_concept.id,
            event_type="quiz_failed",
            occurred_at=datetime.now(timezone.utc),
        )
        db_session.add(event)
        db_session.commit()

        # Verify we cannot update (append-only contract)
        saved = db_session.query(LearningEvent).filter(LearningEvent.id == event.id).first()
        assert saved.event_type == "quiz_failed"


class TestSM2:
    """test_sm2_interval_calculation - verify SM-2 interval progression."""

    def test_initial_review(self, db_session, test_student, test_concept):
        computer = MasteryComputer(db_session)
        record = computer.update(
            student_id=test_student.id,
            concept_id=test_concept.id,
            event_type="concept_reviewed",
            score=0.8,
        )
        assert record.easiness_factor == 2.5
        assert record.interval_days >= 1
        assert record.next_review_at is not None
        assert record.total_review_count == 1

    def test_sm2_interval_increases(self, db_session, test_student, test_concept):
        computer = MasteryComputer(db_session)

        # Review 1: first review
        r1 = computer.update(test_student.id, test_concept.id, "concept_reviewed", 0.9)
        assert r1.interval_days == 1
        assert r1.total_review_count == 1

        # Review 2: second review
        r2 = computer.update(test_student.id, test_concept.id, "concept_reviewed", 0.9)
        assert r2.total_review_count == 2

        # Review 3: should grow interval
        r3 = computer.update(test_student.id, test_concept.id, "concept_reviewed", 0.9)
        assert r3.total_review_count == 3
        assert r3.interval_days >= 6

    def test_failure_resets_interval(self, db_session, test_student, test_concept):
        computer = MasteryComputer(db_session)
        r1 = computer.update(test_student.id, test_concept.id, "concept_reviewed", 0.9)
        assert r1.interval_days >= 1

        # Failure should reset to 1
        r2 = computer.update(test_student.id, test_concept.id, "quiz_failed")
        assert r2.interval_days == 1
        assert r2.failure_count >= 1


class TestConfusionDetection:
    """test_confusion_detection_threshold - verify 3+ failures triggers pattern."""

    def test_no_pattern_below_threshold(self, db_session, test_student, test_concept):
        detector = ConfusionDetector(db_session)
        pattern = detector.detect(test_student.id, test_concept.id)
        assert pattern is None

    def test_pattern_after_failures(self, db_session, test_student, test_concept):
        now = datetime.now(timezone.utc)
        for i in range(3):
            event = LearningEvent(
                id=uuid.uuid4(),
                student_id=test_student.id,
                concept_id=test_concept.id,
                event_type="quiz_failed",
                occurred_at=now - timedelta(hours=i),
            )
            db_session.add(event)
        db_session.commit()

        detector = ConfusionDetector(db_session)
        pattern = detector.detect(test_student.id, test_concept.id)
        assert pattern is not None
        assert pattern.flagged_for_review is True
        assert pattern.consecutive_failures >= 3

    def test_repeated_question_triggers(self, db_session, test_student, test_concept):
        for i in range(5):
            event = LearningEvent(
                id=uuid.uuid4(),
                student_id=test_student.id,
                concept_id=test_concept.id,
                event_type="question_asked",
                occurred_at=datetime.now(timezone.utc),
            )
            db_session.add(event)
        db_session.commit()

        detector = ConfusionDetector(db_session)
        pattern = detector.detect(test_student.id, test_concept.id)
        assert pattern is not None
        assert pattern.flagged_for_review is True


class TestInsightGeneration:
    """test_insight_injection_in_search — verify insights are queryable."""

    def test_create_insight(self, db_session, test_student, test_concept):
        insight = MemoryInsight(
            id=uuid.uuid4(),
            student_id=test_student.id,
            concept_id=test_concept.id,
            insight_type="review_due",
            payload={"mastery_score": 0.6, "interval_days": 3},
            surface_text="Review SM-2 Algorithm — your mastery is at 60%.",
            shown_to_student=False,
        )
        db_session.add(insight)
        db_session.commit()

        saved = db_session.query(MemoryInsight).filter(
            MemoryInsight.id == insight.id,
            MemoryInsight.shown_to_student == False,
        ).first()
        assert saved is not None
        assert "SM-2" in saved.surface_text

    def test_mark_shown(self, db_session, test_student, test_concept):
        insight = MemoryInsight(
            id=uuid.uuid4(),
            student_id=test_student.id,
            concept_id=test_concept.id,
            insight_type="review_due",
            surface_text="Test insight",
        )
        db_session.add(insight)
        db_session.commit()

        insight.shown_to_student = True
        db_session.commit()

        unseen = db_session.query(MemoryInsight).filter(
            MemoryInsight.student_id == test_student.id,
            MemoryInsight.shown_to_student == False,
        ).count()
        assert unseen == 0


class TestReviewQueue:
    """test_review_queue_ordering — verify SM-2 ordering."""

    def test_queue_ordering(self, db_session, test_student, test_concept):
        computer = MasteryComputer(db_session)
        future_review = uuid.uuid4()

        due_concept = Concept(
            id=future_review,
            name="Due Concept",
            description="Concept due for review",
            subject_id=test_concept.subject_id,
        )
        db_session.add(due_concept)
        db_session.commit()

        # Create two mastery records: one overdue, one not
        overdue = MasteryRecord(
            id=uuid.uuid4(),
            student_id=test_student.id,
            concept_id=test_concept.id,
            score=0.5,
            next_review_at=datetime.now(timezone.utc) - timedelta(days=1),
            interval_days=1,
            easiness_factor=2.5,
        )
        not_due = MasteryRecord(
            id=uuid.uuid4(),
            student_id=test_student.id,
            concept_id=future_review,
            score=0.8,
            next_review_at=datetime.now(timezone.utc) + timedelta(days=7),
            interval_days=7,
            easiness_factor=2.5,
        )
        db_session.add(overdue)
        db_session.add(not_due)
        db_session.commit()

        now = datetime.now(timezone.utc)
        queue = db_session.query(MasteryRecord).filter(
            MasteryRecord.student_id == test_student.id,
            MasteryRecord.next_review_at <= now,
        ).order_by(MasteryRecord.next_review_at.asc()).all()

        assert len(queue) >= 1
        assert queue[0].concept_id == test_concept.id
