from sqlalchemy import Column, String, Integer, ForeignKey, DateTime, Float, ARRAY, JSON, Boolean, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID, JSONB
from sqlalchemy.orm import relationship, declarative_base
from sqlalchemy.sql import func
import uuid

Base = declarative_base()

# --- Core Domain ---

class Student(Base):
    """Primary user of the AURA OS."""
    __tablename__ = 'students'
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name = Column(String, nullable=False)
    email = Column(String, unique=True, nullable=False)
    degree = Column(String, nullable=False)
    semester = Column(Integer, nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    preferences = relationship("StudentPreference", back_populates="student", uselist=False)
    subjects = relationship("Subject", back_populates="student")
    goals = relationship("Goal", back_populates="student")
    learning_events = relationship("LearningEvent", back_populates="student")
    mastery_records = relationship("MasteryRecord", back_populates="student")
    graph_feedbacks = relationship("GraphFeedback", back_populates="student")
    mastery_snapshots = relationship("ConceptMasterySnapshot", back_populates="student")

class StudentPreference(Base):
    """Personalized settings and targets for the student."""
    __tablename__ = 'student_preferences'
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    student_id = Column(UUID(as_uuid=True), ForeignKey('students.id'), nullable=False)
    preferred_learning_style = Column(String) # visual, text, auditory
    daily_study_target_minutes = Column(Integer, default=60)
    career_goal = Column(String)
    notification_settings = Column(JSONB) # e.g., { "exam_reminders": true }

    student = relationship("Student", back_populates="preferences")

class Subject(Base):
    """A specific academic course."""
    __tablename__ = 'subjects'
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name = Column(String, nullable=False)
    student_id = Column(UUID(as_uuid=True), ForeignKey('students.id'), nullable=False)
    syllabus_text = Column(Text)

    student = relationship("Student", back_populates="subjects")
    professors = relationship("ProfessorSubject", back_populates="subject")
    concepts = relationship("Concept", back_populates="subject")
    resources = relationship("Resource", back_populates="subject")
    exam_papers = relationship("ExamPaper", back_populates="subject")
    graph_versions = relationship("GraphVersion", back_populates="subject")
    graph_feedbacks = relationship("GraphFeedback", back_populates="subject")

class Professor(Base):
    """Academic staff associated with subjects."""
    __tablename__ = 'professors'
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name = Column(String, nullable=False)
    
    subjects = relationship("ProfessorSubject", back_populates="professor")

class ProfessorSubject(Base):
    """Junction table for Professors and Subjects."""
    __tablename__ = 'professor_subjects'
    professor_id = Column(UUID(as_uuid=True), ForeignKey('professors.id'), primary_key=True)
    subject_id = Column(UUID(as_uuid=True), ForeignKey('subjects.id'), primary_key=True)
    
    professor = relationship("Professor", back_populates="subjects")
    subject = relationship("Subject", back_populates="professors")

# --- Knowledge Graph ---

class GraphVersion(Base):
    """Versioning for the Knowledge Graph moat."""
    __tablename__ = 'graph_versions'
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    subject_id = Column(UUID(as_uuid=True), ForeignKey('subjects.id'), nullable=False)
    version_number = Column(Integer, nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    created_by = Column(String, nullable=False) # 'AI' or 'User'
    change_reason = Column(Text)

    subject = relationship("Subject", back_populates="graph_versions")
    dependencies = relationship("ConceptDependency", back_populates="graph_version")

class Concept(Base):
    """Granular unit of knowledge."""
    __tablename__ = 'concepts'
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name = Column(String, nullable=False)
    description = Column(Text)
    subject_id = Column(UUID(as_uuid=True), ForeignKey('subjects.id'), nullable=False)
    difficulty = Column(Integer) # 1-5
    mastery_score = Column(Float, default=0.0) # 0-100
    last_reviewed = Column(DateTime(timezone=True))

    subject = relationship("Subject", back_populates="concepts")
    resources = relationship("ConceptResource", back_populates="concept")
    mastery_records = relationship("MasteryRecord", back_populates="concept")
    mastery_snapshots = relationship("ConceptMasterySnapshot", back_populates="concept")
    questions = relationship("QuestionConcept", back_populates="concept")
    exam_frequencies = relationship("ExamTopicFrequency", back_populates="concept")

class ConceptDependency(Base):
    """Directed edges in the Knowledge Graph."""
    __tablename__ = 'concept_dependencies'
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    graph_version_id = Column(UUID(as_uuid=True), ForeignKey('graph_versions.id'), nullable=False)
    from_concept_id = Column(UUID(as_uuid=True), ForeignKey('concepts.id'), nullable=False)
    to_concept_id = Column(UUID(as_uuid=True), ForeignKey('concepts.id'), nullable=False)
    reason = Column(Text)
    confidence = Column(Float) # 0-1

    graph_version = relationship("GraphVersion", back_populates="dependencies")

class ConceptResource(Base):
    """Junction table for Concepts and Resources."""
    __tablename__ = 'concept_resources'
    concept_id = Column(UUID(as_uuid=True), ForeignKey('concepts.id'), primary_key=True)
    resource_id = Column(UUID(as_uuid=True), ForeignKey('resources.id'), primary_key=True)
    
    concept = relationship("Concept", back_populates="resources")
    resource = relationship("Resource", back_populates="concepts")

# --- Resources & Ingestion ---

class Resource(Base):
    """Base study materials (PDF, etc.)."""
    __tablename__ = 'resources'
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    file_name = Column(String, nullable=False)
    file_path = Column(String, nullable=False)
    mime_type = Column(String, nullable=False)
    file_size = Column(Integer, nullable=False)
    sha256 = Column(String, nullable=False, index=True)
    status = Column(String, nullable=False, default='UPLOADED') # UPLOADED, PARSING, etc.
    subject_id = Column(UUID(as_uuid=True), ForeignKey('subjects.id'), nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    subject = relationship("Subject", back_populates="resources")
    chunks = relationship("ResourceChunk", back_populates="resource", cascade="all, delete-orphan")
    concepts = relationship("ConceptResource", back_populates="resource", cascade="all, delete-orphan")
    jobs = relationship("ProcessingJob", back_populates="resource", cascade="all, delete-orphan")

class ResourceChunk(Base):
    """Fragments for vector retrieval."""
    __tablename__ = 'resource_chunks'
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    resource_id = Column(UUID(as_uuid=True), ForeignKey('resources.id'), nullable=False)
    chunk_index = Column(Integer, nullable=False)
    page_number = Column(Integer)
    text = Column(Text, nullable=False)
    embedding_id = Column(String) # Qdrant ref

    resource = relationship("Resource", back_populates="chunks")

class ProcessingJob(Base):
    """State machine for background tasks."""
    __tablename__ = 'processing_jobs'
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    resource_id = Column(UUID(as_uuid=True), ForeignKey('resources.id'), nullable=False)
    job_type = Column(String, nullable=False) # OCR, EMBED, PARSE
    status = Column(String, nullable=False) # PENDING, RUNNING, COMPLETED, FAILED
    progress = Column(Float, default=0.0) # 0-100
    started_at = Column(DateTime(timezone=True))
    completed_at = Column(DateTime(timezone=True))
    error_message = Column(Text)

    resource = relationship("Resource", back_populates="jobs")

# --- Learning Analytics ---

class LearningEvent(Base):
    """Interaction audit log (append-only)."""
    __tablename__ = 'learning_events'
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    student_id = Column(UUID(as_uuid=True), ForeignKey('students.id'), nullable=False)
    subject_id = Column(UUID(as_uuid=True), ForeignKey('subjects.id'), nullable=True)
    concept_id = Column(UUID(as_uuid=True), ForeignKey('concepts.id'), nullable=True)
    resource_id = Column(UUID(as_uuid=True), ForeignKey('resources.id'), nullable=True)
    event_type = Column(String, nullable=False) # opened, searched, quizzed, etc.
    score = Column(Float)
    duration_seconds = Column(Integer)
    metadata_ = Column("metadata", JSONB, nullable=True)
    occurred_at = Column(DateTime(timezone=True), server_default=func.now())
    timestamp = Column(DateTime(timezone=True), server_default=func.now())

    student = relationship("Student", back_populates="learning_events")

class MasteryRecord(Base):
    """Latest state of knowledge (SM-2 spaced repetition)."""
    __tablename__ = 'mastery_records'
    __table_args__ = (
        UniqueConstraint('student_id', 'concept_id', name='uq_student_concept_mastery'),
    )
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    concept_id = Column(UUID(as_uuid=True), ForeignKey('concepts.id'), nullable=False)
    student_id = Column(UUID(as_uuid=True), ForeignKey('students.id'), nullable=False)
    score = Column(Float, nullable=False) # 0-1
    quiz_count = Column(Integer, default=0)
    failure_count = Column(Integer, default=0)
    last_quizzed = Column(DateTime(timezone=True))
    last_reviewed_at = Column(DateTime(timezone=True), nullable=True)
    forgetting_risk = Column(Float) # 0-1
    easiness_factor = Column(Float, default=2.5)
    interval_days = Column(Integer, default=1)
    next_review_at = Column(DateTime(timezone=True), nullable=True)
    total_review_count = Column(Integer, default=0)

    student = relationship("Student", back_populates="mastery_records")
    concept = relationship("Concept", back_populates="mastery_records")

class ConceptMasterySnapshot(Base):
    """Time-series data for learning curves."""
    __tablename__ = 'concept_mastery_snapshots'
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    student_id = Column(UUID(as_uuid=True), ForeignKey('students.id'), nullable=False)
    concept_id = Column(UUID(as_uuid=True), ForeignKey('concepts.id'), nullable=False)
    score = Column(Float, nullable=False)
    timestamp = Column(DateTime(timezone=True), server_default=func.now())

    student = relationship("Student", back_populates="mastery_snapshots")
    concept = relationship("Concept", back_populates="mastery_snapshots")

class ConfusionPattern(Base):
    """Detected confusion patterns from learning events."""
    __tablename__ = 'confusion_patterns'
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    student_id = Column(UUID(as_uuid=True), ForeignKey('students.id'), nullable=False)
    concept_id = Column(UUID(as_uuid=True), ForeignKey('concepts.id'), nullable=False)
    consecutive_failures = Column(Integer, default=0)
    flagged_for_review = Column(Boolean, default=False)
    detected_reason = Column(String, nullable=True)
    first_seen_at = Column(DateTime(timezone=True), server_default=func.now())
    last_seen_at = Column(DateTime(timezone=True), nullable=True)

    student = relationship("Student")
    concept = relationship("Concept")

class MemoryInsight(Base):
    """Auto-generated insights (offline only)."""
    __tablename__ = 'memory_insights'
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    student_id = Column(UUID(as_uuid=True), ForeignKey('students.id'), nullable=False)
    concept_id = Column(UUID(as_uuid=True), ForeignKey('concepts.id'), nullable=True)
    insight_type = Column(String, nullable=False)  # past_struggle, review_due, confusion_detected, milestone
    payload = Column(JSONB, nullable=True)
    surface_text = Column(Text, nullable=True)
    shown_to_student = Column(Boolean, default=False)
    generated_at = Column(DateTime(timezone=True), server_default=func.now())

    student = relationship("Student")
    concept = relationship("Concept")

# --- Exams & Goals ---

class ExamPaper(Base):
    """Past academic papers."""
    __tablename__ = 'exam_papers'
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    subject_id = Column(UUID(as_uuid=True), ForeignKey('subjects.id'), nullable=False)
    year = Column(Integer)
    file_path = Column(String, nullable=False)
    analyzed_at = Column(DateTime(timezone=True))

    subject = relationship("Subject", back_populates="exam_papers")
    questions = relationship("Question", back_populates="paper")
    frequencies = relationship("ExamTopicFrequency", back_populates="paper")

class Question(Base):
    """Extracted questions."""
    __tablename__ = 'questions'
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    paper_id = Column(UUID(as_uuid=True), ForeignKey('exam_papers.id'), nullable=False)
    text = Column(Text, nullable=False)
    difficulty = Column(Integer)
    marks = Column(Integer)

    paper = relationship("ExamPaper", back_populates="questions")
    concepts = relationship("QuestionConcept", back_populates="question")

class QuestionConcept(Base):
    """Junction table for Questions and Concepts."""
    __tablename__ = 'question_concepts'
    question_id = Column(UUID(as_uuid=True), ForeignKey('questions.id'), primary_key=True)
    concept_id = Column(UUID(as_uuid=True), ForeignKey('concepts.id'), primary_key=True)

    question = relationship("Question", back_populates="concepts")
    concept = relationship("Concept", back_populates="questions")

class ExamTopicFrequency(Base):
    """Analytics on exam trends."""
    __tablename__ = 'exam_topic_frequencies'
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    paper_id = Column(UUID(as_uuid=True), ForeignKey('exam_papers.id'), nullable=False)
    concept_id = Column(UUID(as_uuid=True), ForeignKey('concepts.id'), nullable=False)
    frequency_count = Column(Integer, default=1)

    paper = relationship("ExamPaper", back_populates="frequencies")
    concept = relationship("Concept", back_populates="exam_frequencies")

class Goal(Base):
    """Student defined objectives."""
    __tablename__ = 'goals'
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    student_id = Column(UUID(as_uuid=True), ForeignKey('students.id'), nullable=False)
    type = Column(String, nullable=False) # exam, career, project
    target_text = Column(Text, nullable=False)
    deadline = Column(DateTime)

    student = relationship("Student", back_populates="goals")
    gaps = relationship("GoalConceptGap", back_populates="goal")

class GoalConceptGap(Base):
    """Missing knowledge for a goal."""
    __tablename__ = 'goal_concept_gaps'
    goal_id = Column(UUID(as_uuid=True), ForeignKey('goals.id'), primary_key=True)
    concept_id = Column(UUID(as_uuid=True), ForeignKey('concepts.id'), primary_key=True)

    goal = relationship("Goal", back_populates="gaps")

class GraphFeedback(Base):
    """Audit log for human corrections to the AI graph."""
    __tablename__ = 'graph_feedback'
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    student_id = Column(UUID(as_uuid=True), ForeignKey('students.id'), nullable=False)
    subject_id = Column(UUID(as_uuid=True), ForeignKey('subjects.id'), nullable=False)
    action = Column(String, nullable=False) # add_dep, remove_dep, etc.
    before_state = Column(JSONB)
    after_state = Column(JSONB)
    timestamp = Column(DateTime(timezone=True), server_default=func.now())

    student = relationship("Student", back_populates="graph_feedbacks")
    subject = relationship("Subject", back_populates="graph_feedbacks")

# --- AI Observability ---

class AIModelRun(Base):
    """Mandatory audit trail for every AI model call."""
    __tablename__ = 'ai_model_runs'
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    model_name = Column(String, nullable=False)
    model_version = Column(String)
    task_type = Column(String, nullable=False) # EXTRACTION, EMBEDDING, etc.
    input_hash = Column(String)
    output_hash = Column(String)
    resource_id = Column(UUID(as_uuid=True), ForeignKey('resources.id'), nullable=True)
    subject_id = Column(UUID(as_uuid=True), ForeignKey('subjects.id'), nullable=True)
    execution_time_ms = Column(Integer)
    token_count = Column(Integer)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
