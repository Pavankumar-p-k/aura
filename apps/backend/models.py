from sqlalchemy import Column, String, Integer, ForeignKey, DateTime, Float, ARRAY, JSON, Boolean, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID, JSONB
from sqlalchemy.orm import relationship, backref, declarative_base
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
    chunk_count = Column(Integer, default=0)
    last_centroid_update = Column(DateTime(timezone=True))
    page_rank = Column(Float, default=0.0)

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

# --- Phase 9.1 — Knowledge Source Registry ---

SOURCE_STAGES = [
    "REGISTERED", "EXTRACTING", "CHUNKING", "EMBEDDING",
    "CONCEPT_ROUTING", "GRAPH_UPDATE", "CURRICULUM_UPDATE", "COMPLETE",
]

SOURCE_TYPES = ["pdf", "website", "video", "paper", "code", "notebook", "documentation", "lecture", "textbook", "article", "book"]


class KnowledgeSource(Base):
    """Every source AURA learns from — books, papers, websites, videos, code."""
    __tablename__ = 'knowledge_sources'
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    source_type = Column(String, nullable=False)
    title = Column(String, nullable=False)
    url = Column(Text)
    author = Column(String)
    publisher = Column(String)
    year = Column(Integer)
    language = Column(String, default="en")

    status = Column(String, default="REGISTERED")
    processing_stage = Column(String, default="REGISTERED")

    confidence = Column(Float, default=0.5)
    chunk_count = Column(Integer, default=0)
    concept_count = Column(Integer, default=0)
    metadata_json = Column(JSONB, default=dict)

    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())

    chunks = relationship("KnowledgeSourceChunk", back_populates="source",
                          cascade="all, delete-orphan")
    relationships = relationship("SourceRelationship",
                                 foreign_keys="SourceRelationship.source_id",
                                 back_populates="source",
                                 cascade="all, delete-orphan")


class KnowledgeSourceChunk(Base):
    """Links chunks back to their source with position metadata."""
    __tablename__ = 'knowledge_source_chunks'
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    source_id = Column(UUID(as_uuid=True), ForeignKey('knowledge_sources.id'), nullable=False)
    chunk_index = Column(Integer, nullable=False)
    text = Column(Text, nullable=False)
    embedding_id = Column(String)
    page_number = Column(Integer)
    section = Column(String)
    token_count = Column(Integer)

    concept_id = Column(UUID(as_uuid=True), ForeignKey('concepts.id'), nullable=True)

    source = relationship("KnowledgeSource", back_populates="chunks")
    concept = relationship("Concept")


class SourceRelationship(Base):
    """Relationships between sources — agreement, contradiction, extension."""
    __tablename__ = 'source_relationships'
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    source_id = Column(UUID(as_uuid=True), ForeignKey('knowledge_sources.id'), nullable=False)
    related_source_id = Column(UUID(as_uuid=True), ForeignKey('knowledge_sources.id'), nullable=False)
    relationship_type = Column(String, nullable=False)
    # similar, contradicts, extends, prerequisite, supersedes

    strength = Column(Float, default=0.5)
    evidence = Column(Text)
    discovered_by = Column(String, default="manual")

    created_at = Column(DateTime(timezone=True), server_default=func.now())

    source = relationship("KnowledgeSource",
                          foreign_keys=[source_id],
                          back_populates="relationships")
    related_source = relationship("KnowledgeSource",
                                   foreign_keys=[related_source_id])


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

class CandidateConcept(Base):
    """Unassigned concept candidates from semantic routing below confidence threshold.
    Created when a chunk embedding doesn't match any existing concept centroid closely enough.
    Queued for LLM review during next graph generation cycle."""
    __tablename__ = 'candidate_concepts'
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    subject_id = Column(UUID(as_uuid=True), ForeignKey('subjects.id'), nullable=False)
    suggested_name = Column(String, nullable=True)
    chunk_text_sample = Column(Text, nullable=False)
    chunk_id = Column(UUID(as_uuid=True), nullable=False)
    nearest_concept_id = Column(UUID(as_uuid=True), ForeignKey('concepts.id'), nullable=True)
    similarity_score = Column(Float, nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    reviewed = Column(Boolean, default=False)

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

# --- Daily Learning Planner ---

class DailyLearningPlan(Base):
    """A daily mission: structured plan of tasks for a student."""
    __tablename__ = 'daily_learning_plans'
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    student_id = Column(UUID(as_uuid=True), ForeignKey('students.id'), nullable=False)
    date = Column(DateTime(timezone=True), nullable=False)
    status = Column(String, default="active")  # active, completed, cancelled
    total_minutes = Column(Integer, default=0)
    completion_percent = Column(Float, default=0.0)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())

    student = relationship("Student")
    tasks = relationship("DailyLearningTask", back_populates="plan", cascade="all, delete-orphan")


class DailyLearningTask(Base):
    """A single actionable item in a daily learning plan."""
    __tablename__ = 'daily_learning_tasks'
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    plan_id = Column(UUID(as_uuid=True), ForeignKey('daily_learning_plans.id'), nullable=False)
    concept_id = Column(UUID(as_uuid=True), ForeignKey('concepts.id'), nullable=False)
    action_type = Column(String, nullable=False)  # review, study, quiz, explore
    title = Column(String, nullable=False)
    description = Column(Text)
    estimated_minutes = Column(Integer, default=5)
    priority = Column(String, default="B")  # A, B, C, D
    completed = Column(Boolean, default=False)
    completed_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    plan = relationship("DailyLearningPlan", back_populates="tasks")
    concept = relationship("Concept")


# --- Multi-Book Curriculum ---

class ConceptSource(Base):
    """Tracks which resources contribute to each concept with quality metrics."""
    __tablename__ = 'concept_sources'
    concept_id = Column(UUID(as_uuid=True), ForeignKey('concepts.id'), primary_key=True)
    resource_id = Column(UUID(as_uuid=True), ForeignKey('resources.id'), primary_key=True)
    chunk_count = Column(Integer, default=0)
    coverage_score = Column(Float, default=0.0)
    confidence_score = Column(Float, default=0.0)

    concept = relationship("Concept")
    resource = relationship("Resource")


class Curriculum(Base):
    """A structured course curriculum built from graph dependencies."""
    __tablename__ = 'curricula'
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    subject_id = Column(UUID(as_uuid=True), ForeignKey('subjects.id'), nullable=False)
    name = Column(String, nullable=False)
    description = Column(Text)
    source_count = Column(Integer, default=0)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    subject = relationship("Subject")
    concepts = relationship("CurriculumConcept", back_populates="curriculum", cascade="all, delete-orphan")


class CurriculumConcept(Base):
    """Ordered concept within a curriculum with sequencing metadata."""
    __tablename__ = 'curriculum_concepts'
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    curriculum_id = Column(UUID(as_uuid=True), ForeignKey('curricula.id'), nullable=False)
    concept_id = Column(UUID(as_uuid=True), ForeignKey('concepts.id'), nullable=False)
    sequence_order = Column(Integer, nullable=False)
    required = Column(Boolean, default=True)
    estimated_minutes = Column(Integer, default=15)

    curriculum = relationship("Curriculum", back_populates="concepts")
    concept = relationship("Concept")


# --- Reflection Agent ---

class TeachingReflection(Base):
    """Record of a teaching session outcome with computed effectiveness."""
    __tablename__ = 'teaching_reflections'
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    student_id = Column(UUID(as_uuid=True), ForeignKey('students.id'), nullable=False)
    concept_id = Column(UUID(as_uuid=True), ForeignKey('concepts.id'), nullable=False)
    session_id = Column(String, nullable=True)

    mastery_before = Column(Float, default=0.0)
    mastery_after = Column(Float, default=0.0)
    improvement_score = Column(Float, default=0.0)

    tiers_reached = Column(Integer, default=0)
    total_attempts = Column(Integer, default=0)
    correct_answers = Column(Integer, default=0)
    accuracy = Column(Float, default=0.0)

    teaching_style = Column(String, nullable=True)
    difficulty_level = Column(String, nullable=True)
    session_passed = Column(Boolean, default=False)
    misconceptions = Column(JSONB, nullable=True)
    duration_minutes = Column(Float, default=0.0)

    created_at = Column(DateTime(timezone=True), server_default=func.now())

    student = relationship("Student")
    concept = relationship("Concept")


class StudentTeachingProfile(Base):
    """Learned preferences for how this student learns best."""
    __tablename__ = 'student_teaching_profiles'
    student_id = Column(UUID(as_uuid=True), ForeignKey('students.id'), primary_key=True)

    preferred_style = Column(String, default="balanced")
    preferred_difficulty = Column(String, default="medium")

    analogy_score = Column(Float, default=0.5)
    visual_score = Column(Float, default=0.5)
    technical_score = Column(Float, default=0.5)
    socratic_score = Column(Float, default=0.5)
    practice_score = Column(Float, default=0.5)

    total_sessions = Column(Integer, default=0)
    avg_improvement = Column(Float, default=0.0)
    confidence = Column(Float, default=0.0)

    updated_at = Column(DateTime(timezone=True), onupdate=func.now())

    student = relationship("Student")


class ConceptTeachingProfile(Base):
    """Learned preferences for how a concept should be taught."""
    __tablename__ = 'concept_teaching_profiles'
    concept_id = Column(UUID(as_uuid=True), ForeignKey('concepts.id'), primary_key=True)

    best_style = Column(String, default="balanced")
    best_difficulty = Column(String, default="medium")

    success_rate = Column(Float, default=0.0)
    total_sessions = Column(Integer, default=0)
    avg_improvement = Column(Float, default=0.0)

    updated_at = Column(DateTime(timezone=True), onupdate=func.now())

    concept = relationship("Concept")


class TeachingExperiment(Base):
    """Tracks experimental teaching strategy choices and outcomes."""
    __tablename__ = 'teaching_experiments'
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    student_id = Column(UUID(as_uuid=True), ForeignKey('students.id'), nullable=False)
    concept_id = Column(UUID(as_uuid=True), ForeignKey('concepts.id'), nullable=False)
    reflection_id = Column(UUID(as_uuid=True), ForeignKey('teaching_reflections.id'), nullable=True)

    chosen_style = Column(String, nullable=False)
    chosen_difficulty = Column(String, nullable=False)

    is_exploration = Column(Boolean, default=False)
    baseline_style = Column(String, nullable=True)
    improvement_score = Column(Float, default=0.0)
    outperformed_baseline = Column(Boolean, nullable=True)

    created_at = Column(DateTime(timezone=True), server_default=func.now())

    student = relationship("Student")
    concept = relationship("Concept")


class LearningTrajectory(Base):
    """Cached longitudinal learning metrics per student/concept."""
    __tablename__ = 'learning_trajectories'
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    student_id = Column(UUID(as_uuid=True), ForeignKey('students.id'), nullable=False)
    concept_id = Column(UUID(as_uuid=True), ForeignKey('concepts.id'), nullable=False)

    velocity_7d = Column(Float, default=0.0)
    velocity_30d = Column(Float, default=0.0)
    acceleration = Column(Float, default=0.0)
    retention_stability = Column(Float, default=0.0)
    projected_30d = Column(Float, default=0.0)
    projected_90d = Column(Float, default=0.0)
    session_count = Column(Integer, default=0)
    avg_improvement = Column(Float, default=0.0)

    computed_at = Column(DateTime(timezone=True), server_default=func.now())

    student = relationship("Student")
    concept = relationship("Concept")


class ConceptDifficulty(Base):
    """Objective difficulty derived from aggregate student outcomes."""
    __tablename__ = 'concept_difficulties'
    concept_id = Column(UUID(as_uuid=True), ForeignKey('concepts.id'), primary_key=True)
    difficulty_score = Column(Float, default=0.5)
    avg_attempts = Column(Float, default=0.0)
    avg_retention = Column(Float, default=0.0)
    student_count = Column(Integer, default=0)
    computed_at = Column(DateTime(timezone=True), server_default=func.now())

    concept = relationship("Concept")


class TeachingPolicy(Base):
    """Learned teaching policy parameters per student."""
    __tablename__ = 'teaching_policies'
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    student_id = Column(UUID(as_uuid=True), ForeignKey('students.id'), nullable=False)

    exploration_rate = Column(Float, default=0.20)
    style_weights = Column(JSONB, default=dict)
    difficulty_bias = Column(String, default="medium")

    low_mastery_strategy = Column(String, default="analogy_first")
    high_forgetting_strategy = Column(String, default="practice_heavy")

    total_decisions = Column(Integer, default=0)
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())

    student = relationship("Student")


class PolicyDecision(Base):
    """Records each policy decision and its outcome for learning."""
    __tablename__ = 'policy_decisions'
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    student_id = Column(UUID(as_uuid=True), ForeignKey('students.id'), nullable=False)
    concept_id = Column(UUID(as_uuid=True), ForeignKey('concepts.id'), nullable=True)
    policy_id = Column(UUID(as_uuid=True), ForeignKey('teaching_policies.id'), nullable=True)

    state_snapshot = Column(JSONB, nullable=True)
    chosen_style = Column(String, nullable=False)
    chosen_difficulty = Column(String, nullable=False)
    is_exploration = Column(Boolean, default=False)

    outcome_improvement = Column(Float, nullable=True)
    outcome_passed = Column(Boolean, nullable=True)
    outcome_mastery_after = Column(Float, nullable=True)

    created_at = Column(DateTime(timezone=True), server_default=func.now())

    student = relationship("Student")
    concept = relationship("Concept")


# --- Research Agent ---

class ResearchRun(Base):
    """Tracks a knowledge expansion research run."""
    __tablename__ = 'research_runs'
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    resource_id = Column(UUID(as_uuid=True), ForeignKey('resources.id'), nullable=False)
    student_id = Column(UUID(as_uuid=True), ForeignKey('students.id'), nullable=False)
    subject_id = Column(UUID(as_uuid=True), ForeignKey('subjects.id'), nullable=False)
    status = Column(String, default="running")  # running, completed, failed
    total_chunks = Column(Integer, default=0)
    matched_chunks = Column(Integer, default=0)
    new_concepts = Column(Integer, default=0)
    new_edges = Column(Integer, default=0)
    confidence = Column(Float, default=0.0)
    summary = Column(Text)
    started_at = Column(DateTime(timezone=True), server_default=func.now())
    completed_at = Column(DateTime(timezone=True), nullable=True)

    resource = relationship("Resource")
    changes = relationship("KnowledgeChange", back_populates="run", cascade="all, delete-orphan")


class KnowledgeChange(Base):
    """Records each change made by a research run."""
    __tablename__ = 'knowledge_changes'
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    research_run_id = Column(UUID(as_uuid=True), ForeignKey('research_runs.id'), nullable=False)
    change_type = Column(String, nullable=False)  # new_concept, new_edge, concept_expanded
    entity_type = Column(String, nullable=False)  # concept, dependency
    entity_id = Column(UUID(as_uuid=True), nullable=True)
    entity_name = Column(String, nullable=True)
    description = Column(Text)
    confidence = Column(Float, default=0.0)

    run = relationship("ResearchRun", back_populates="changes")


class ConceptEvolution(Base):
    """Tracks concept metrics changes over time."""
    __tablename__ = 'concept_evolution'
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    concept_id = Column(UUID(as_uuid=True), ForeignKey('concepts.id'), nullable=False)
    research_run_id = Column(UUID(as_uuid=True), ForeignKey('research_runs.id'), nullable=True)
    old_chunk_count = Column(Integer, default=0)
    new_chunk_count = Column(Integer, default=0)
    old_pagerank = Column(Float, default=0.0)
    new_pagerank = Column(Float, default=0.0)
    timestamp = Column(DateTime(timezone=True), server_default=func.now())

    concept = relationship("Concept")
    run = relationship("ResearchRun")


class CurriculumMutation(Base):
    """Tracks adaptive changes made to a curriculum based on student outcomes."""
    __tablename__ = 'curriculum_mutations'
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    curriculum_id = Column(UUID(as_uuid=True), ForeignKey('curricula.id'), nullable=False)
    concept_id = Column(UUID(as_uuid=True), ForeignKey('concepts.id'), nullable=True)

    mutation_type = Column(String, nullable=False)
    # add_prerequisite, adjust_time, reorder, split_concept, add_review_node, remove_concept

    evidence = Column(JSONB, nullable=True)
    previous_state = Column(JSONB, nullable=True)
    new_state = Column(JSONB, nullable=True)

    applied = Column(Boolean, default=False)
    outcome_score = Column(Float, nullable=True)
    applied_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    curriculum = relationship("Curriculum")
    concept = relationship("Concept")


class SemesterCoachState(Base):
    """Autonomous semester coach tracking and interventions."""
    __tablename__ = 'semester_coach_states'
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    student_id = Column(UUID(as_uuid=True), ForeignKey('students.id'), nullable=False)

    at_risk = Column(Boolean, default=False)
    risk_factors = Column(JSONB, nullable=True)

    last_checkin = Column(DateTime(timezone=True), nullable=True)
    consecutive_missed_days = Column(Integer, default=0)
    streak_days = Column(Integer, default=0)

    intervention_count = Column(Integer, default=0)
    last_intervention_at = Column(DateTime(timezone=True), nullable=True)

    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())

    student = relationship("Student")


class CoachIntervention(Base):
    """Records each proactive intervention by the semester coach."""
    __tablename__ = 'coach_interventions'
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    student_id = Column(UUID(as_uuid=True), ForeignKey('students.id'), nullable=False)

    intervention_type = Column(String, nullable=False)
    # at_risk_alert, missed_sessions, falling_behind, achievement, recommendation

    severity = Column(String, default="info")  # info, warning, critical
    title = Column(String, nullable=False)
    message = Column(Text, nullable=False)
    actionable = Column(Boolean, default=False)

    related_plan_id = Column(UUID(as_uuid=True), nullable=True)
    acked = Column(Boolean, default=False)
    acked_at = Column(DateTime(timezone=True), nullable=True)

    created_at = Column(DateTime(timezone=True), server_default=func.now())

    student = relationship("Student")


# --- Phase 9.2 — Universal Ingestion ---

class IngestionRun(Base):
    """Tracks one full ingestion pipeline execution for a source."""
    __tablename__ = 'ingestion_runs'
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    source_id = Column(UUID(as_uuid=True), ForeignKey('knowledge_sources.id'), nullable=False)

    status = Column(String, default="RUNNING")
    stage = Column(String, default="EXTRACTOR")

    started_at = Column(DateTime(timezone=True), server_default=func.now())
    completed_at = Column(DateTime(timezone=True), nullable=True)

    error_message = Column(Text, nullable=True)
    chunks_created = Column(Integer, default=0)
    concepts_created = Column(Integer, default=0)
    duration_ms = Column(Integer, nullable=True)

    source = relationship("KnowledgeSource")


class ExtractionArtifact(Base):
    """Raw extracted content stored for reprocessing without re-downloading."""
    __tablename__ = 'extraction_artifacts'
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    source_id = Column(UUID(as_uuid=True), ForeignKey('knowledge_sources.id'), nullable=False)

    artifact_type = Column(String, nullable=False)
    # transcript, parsed_html, extracted_text, raw_markdown, parsed_code

    raw_content = Column(Text, nullable=True)
    metadata_json = Column(JSONB, default=dict)

    created_at = Column(DateTime(timezone=True), server_default=func.now())

    source = relationship("KnowledgeSource")


# --- Phase 9.3 — Concept Discovery v2 ---

DISCOVERY_STATUSES = ["candidate", "reviewing", "promoted", "rejected", "merged"]
LIFECYCLE_STAGES = ["candidate", "emerging", "established", "core"]


class DiscoveredConcept(Base):
    """Candidate concepts discovered from unlinked chunks."""
    __tablename__ = 'discovered_concepts'
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)

    proposed_name = Column(String, nullable=False)
    description = Column(Text)
    chunk_count = Column(Integer, default=0)
    source_count = Column(Integer, default=0)
    avg_similarity = Column(Float, default=0.0)
    confidence = Column(Float, default=0.0)

    status = Column(String, default="candidate")

    promoted_concept_id = Column(UUID(as_uuid=True), ForeignKey('concepts.id'), nullable=True)
    rejection_reason = Column(String)

    chunk_ids = Column(JSONB, default=list)
    source_ids = Column(JSONB, default=list)

    lifecycle_stage = Column(String, default="candidate")
    pagerank = Column(Float, default=0.0)
    curriculum_count = Column(Integer, default=0)
    teaching_count = Column(Integer, default=0)
    exam_count = Column(Integer, default=0)

    created_at = Column(DateTime(timezone=True), server_default=func.now())
    promoted_at = Column(DateTime(timezone=True), nullable=True)

    promoted_concept = relationship("Concept")


class ConceptEvidence(Base):
    """Links evidence chunks to discovered concepts with weights."""
    __tablename__ = 'concept_evidence'
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    discovered_concept_id = Column(UUID(as_uuid=True),
                                   ForeignKey('discovered_concepts.id'), nullable=False)
    chunk_id = Column(UUID(as_uuid=True), ForeignKey('knowledge_source_chunks.id'), nullable=False)
    source_id = Column(UUID(as_uuid=True), ForeignKey('knowledge_sources.id'), nullable=False)
    similarity = Column(Float, default=0.0)
    evidence_weight = Column(Float, default=0.5)

    discovered_concept = relationship("DiscoveredConcept")
    chunk = relationship("KnowledgeSourceChunk")
    source = relationship("KnowledgeSource")


# --- Phase 9.4 — Evidence Engine ---

EVIDENCE_RELATION_TYPES = ["support", "contradict", "refine", "example"]
CLAIM_STATUSES = ["proposed", "accepted", "disputed", "rejected"]


class KnowledgeClaim(Base):
    """A factual statement extracted from a source chunk."""
    __tablename__ = 'knowledge_claims'
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    claim_text = Column(Text, nullable=False)
    embedding_id = Column(String)
    status = Column(String, default="proposed")
    confidence = Column(Float, default=0.5)
    created_at = Column(DateTime(timezone=True), server_default=func.now())


class EvidenceRecord(Base):
    """Links a claim to a concept with a relation type and confidence."""
    __tablename__ = 'evidence_records'
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    concept_id = Column(UUID(as_uuid=True), ForeignKey('concepts.id'), nullable=False)
    source_id = Column(UUID(as_uuid=True), ForeignKey('knowledge_sources.id'), nullable=False)
    chunk_id = Column(UUID(as_uuid=True), ForeignKey('knowledge_source_chunks.id'), nullable=False)
    claim_id = Column(UUID(as_uuid=True), ForeignKey('knowledge_claims.id'), nullable=True)

    claim_text = Column(Text, nullable=False)
    relation_type = Column(String, nullable=False)
    confidence_score = Column(Float, default=0.5)
    weight = Column(Float, default=1.0)

    created_at = Column(DateTime(timezone=True), server_default=func.now())

    concept = relationship("Concept")
    source = relationship("KnowledgeSource")
    chunk = relationship("KnowledgeSourceChunk")
    claim = relationship("KnowledgeClaim")


class ConceptConfidence(Base):
    """Aggregate confidence for a concept based on all evidence."""
    __tablename__ = 'concept_confidences'
    concept_id = Column(UUID(as_uuid=True), ForeignKey('concepts.id'), primary_key=True)

    support_count = Column(Integer, default=0)
    contradiction_count = Column(Integer, default=0)
    refine_count = Column(Integer, default=0)
    total_evidence = Column(Integer, default=0)

    confidence_score = Column(Float, default=0.0)
    source_count = Column(Integer, default=0)
    last_updated = Column(DateTime(timezone=True), server_default=func.now())

    concept = relationship("Concept")


# --- Phase 9.5 — Research Validation ---

class ResearchValidation(Base):
    """Tracks a research validation run for a concept."""
    __tablename__ = 'research_validations'
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    concept_id = Column(UUID(as_uuid=True), ForeignKey('concepts.id'), nullable=False)

    status = Column(String, default="RUNNING")
    tier = Column(String, default="internal")
    sources_scanned = Column(Integer, default=0)
    new_evidence = Column(Integer, default=0)

    confidence_before = Column(Float, default=0.0)
    confidence_after = Column(Float, default=0.0)

    source_diversity_score = Column(Float, default=0.0)
    cross_source_agreement = Column(Float, default=0.0)
    recency_score = Column(Float, default=0.0)

    started_at = Column(DateTime(timezone=True), server_default=func.now())
    completed_at = Column(DateTime(timezone=True), nullable=True)

    concept = relationship("Concept")


class EvidenceLineage(Base):
    """Tracks parent-child relationships between evidence records."""
    __tablename__ = 'evidence_lineage'
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    parent_evidence_id = Column(UUID(as_uuid=True), ForeignKey('evidence_records.id'), nullable=False)
    child_evidence_id = Column(UUID(as_uuid=True), ForeignKey('evidence_records.id'), nullable=False)
    reason = Column(String)  # validation, contradiction_resolution, refinement
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    parent = relationship("EvidenceRecord", foreign_keys=[parent_evidence_id])
    child = relationship("EvidenceRecord", foreign_keys=[child_evidence_id])


# --- Phase 9.6 — Knowledge Conflict Resolution ---

CONFLICT_TYPES = ["true_contradiction", "scope_difference", "terminology_difference",
                   "outdated_evidence", "unresolved"]
RESOLUTION_STATUSES = ["open", "resolved", "dismissed"]
RESOLUTION_TYPES = ["merge", "supersede", "conditional_accept", "reject_one", "acknowledge_both"]


class KnowledgeConflict(Base):
    """Detected conflict between two evidence claims about a concept."""
    __tablename__ = 'knowledge_conflicts'
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    concept_id = Column(UUID(as_uuid=True), ForeignKey('concepts.id'), nullable=False)

    claim_a_id = Column(UUID(as_uuid=True), ForeignKey('evidence_records.id'), nullable=False)
    claim_b_id = Column(UUID(as_uuid=True), ForeignKey('evidence_records.id'), nullable=False)

    conflict_type = Column(String, nullable=False)
    severity = Column(String, default="medium")
    resolution_status = Column(String, default="open")

    shared_terms = Column(JSONB, default=list)
    analysis = Column(Text)

    created_at = Column(DateTime(timezone=True), server_default=func.now())

    concept = relationship("Concept")
    claim_a = relationship("EvidenceRecord", foreign_keys=[claim_a_id])
    claim_b = relationship("EvidenceRecord", foreign_keys=[claim_b_id])


class ConflictResolution(Base):
    """Resolution applied to a knowledge conflict."""
    __tablename__ = 'conflict_resolutions'
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    conflict_id = Column(UUID(as_uuid=True), ForeignKey('knowledge_conflicts.id'), nullable=False)

    resolution_type = Column(String, nullable=False)
    explanation = Column(Text)
    confidence = Column(Float, default=0.5)

    created_at = Column(DateTime(timezone=True), server_default=func.now())

    conflict = relationship("KnowledgeConflict")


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


# --- Phase 13.1 — Build Benchmark + ActivityGraph + Calibration ---

class ActivityNode(Base):
    """Node in the activity dependency graph.

    Types: benchmark_session, build_project_run, automated_build_run,
           promotion_decision, planning, validation, packaging
    """
    __tablename__ = 'activity_nodes'
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    type = Column(String, nullable=False, index=True)
    status = Column(String, default="pending")  # pending, running, completed, failed
    metadata_ = Column("metadata", JSONB, default=dict)
    parent_id = Column(UUID(as_uuid=True), ForeignKey('activity_nodes.id'), nullable=True, index=True)
    started_at = Column(DateTime(timezone=True))
    completed_at = Column(DateTime(timezone=True))
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    parent = relationship("ActivityNode", remote_side=[id], backref="children")


class ActivityEdge(Base):
    """Directed edge between activity nodes.

    Edge types: sequence, contains, produces, decides
    """
    __tablename__ = 'activity_edges'
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    source_id = Column(UUID(as_uuid=True), ForeignKey('activity_nodes.id'), nullable=False, index=True)
    target_id = Column(UUID(as_uuid=True), ForeignKey('activity_nodes.id'), nullable=False, index=True)
    edge_type = Column(String, default="sequence")
    created_at = Column(DateTime(timezone=True), server_default=func.now())


class BenchmarkRun(Base):
    """A single builder execution recorded during a benchmark."""
    __tablename__ = 'benchmark_runs'
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    benchmark_id = Column(String, nullable=False, index=True)
    builder = Column(String, nullable=False)  # build_project | automated_build
    goal = Column(Text, nullable=False)
    predicted_duration = Column(Float)
    actual_duration = Column(Float)
    predicted_success = Column(Float)
    actual_success = Column(Boolean)
    artifact_count = Column(Integer, default=0)
    repair_iterations = Column(Integer, default=0)
    score = Column(Float, default=0.0)
    created_at = Column(DateTime(timezone=True), server_default=func.now())


class CalibrationEntry(Base):
    """Centralized calibration parameter history.

    Every system stores tunable parameters here for audit and stability analysis.
    """
    __tablename__ = 'calibration_entries'
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    domain = Column(String, nullable=False, index=True)
    param_name = Column(String, nullable=False)
    param_value = Column(JSONB, nullable=False)
    version = Column(Integer, default=1)
    context = Column(JSONB, default=dict)
    created_at = Column(DateTime(timezone=True), server_default=func.now())


# --- Phase 8.6 — Learning Effectiveness ---

class LearningIntervention(Base):
    """Every teaching intervention with pre/post state for effectiveness measurement.

    Creates the causal link: Intervention → State Change → Learning Outcome
    """
    __tablename__ = 'learning_interventions'
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    student_id = Column(UUID(as_uuid=True), ForeignKey('students.id'), nullable=False, index=True)
    concept_id = Column(UUID(as_uuid=True), ForeignKey('concepts.id'), nullable=False, index=True)

    intervention_type = Column(String, nullable=False)
    # lesson, quiz, diagram, revision_plan, teaching_session, review, study

    intervention_source = Column(String, nullable=False)
    # planner, orchestrator, policy_engine, agent

    started_at = Column(DateTime(timezone=True), nullable=False)
    completed_at = Column(DateTime(timezone=True))

    # — Pre-state snapshot —
    pre_mastery = Column(Float, nullable=False)
    pre_forgetting_risk = Column(Float, nullable=False)
    pre_velocity = Column(Float, default=0.0)

    # — Post-state snapshot —
    post_mastery = Column(Float)
    post_forgetting_risk = Column(Float)
    post_velocity = Column(Float)

    # — Outcome —
    success_score = Column(Float)  # ELG: 0–1, computed

    # Phase 8.96B: raw ELG + component breakdown for calibration diagnosis
    raw_elg = Column(Float)  # unbounded raw value before normalization
    elg_component_mastery = Column(Float)  # mastery_gain * W_MASTERY
    elg_component_retention = Column(Float)  # retention_gain * W_RETENTION
    elg_component_velocity = Column(Float)  # velocity_gain * W_VELOCITY
    elg_component_quiz = Column(Float)  # quiz_gain * W_QUIZ

    quiz_accuracy_gain = Column(Float)

    # — Foreign keys to related entities —
    session_id = Column(String)
    lesson_id = Column(String)
    quiz_id = Column(String)

    created_at = Column(DateTime(timezone=True), server_default=func.now())

    student = relationship("Student")
    concept = relationship("Concept")


# --- Phase 8.7 — Outcome Analytics ---

class InterventionAnalytic(Base):
    """Pre-computed effectiveness metrics per intervention."""
    __tablename__ = 'intervention_analytics'
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    intervention_id = Column(UUID(as_uuid=True), ForeignKey('learning_interventions.id'), nullable=False, unique=True)

    elg = Column(Float)
    mastery_gain = Column(Float)
    retention_gain = Column(Float)
    velocity_gain = Column(Float)

    beginner_session = Column(Boolean, default=False)
    advanced_session = Column(Boolean, default=False)

    computed_at = Column(DateTime(timezone=True), server_default=func.now())

    intervention = relationship("LearningIntervention")


class CohortOutcome(Base):
    """Group-level analytics: what works for which student cohort."""
    __tablename__ = 'cohort_outcomes'
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    cohort_key = Column(String, nullable=False, index=True)
    intervention_type = Column(String, nullable=False)
    concept_id = Column(UUID(as_uuid=True), ForeignKey('concepts.id'), nullable=True)
    intervention_source = Column(String)

    count = Column(Integer, default=0)
    avg_elg = Column(Float)
    std_elg = Column(Float)
    min_elg = Column(Float)
    max_elg = Column(Float)
    avg_mastery_gain = Column(Float)
    avg_retention_gain = Column(Float)
    high_impact_pct = Column(Float)

    computed_at = Column(DateTime(timezone=True), server_default=func.now())


class StrategyRanking(Base):
    """Cached rankings of intervention strategies by effectiveness."""
    __tablename__ = 'strategy_rankings'
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    rank_type = Column(String, nullable=False, index=True)
    dimension_key = Column(String, index=True)
    intervention_type = Column(String, nullable=False)
    rank = Column(Integer)
    avg_elg = Column(Float)
    count = Column(Integer)
    trend = Column(String)

    computed_at = Column(DateTime(timezone=True), server_default=func.now())


# --- Phase 8.8 — Learning Experiment Platform ---

class LearningExperiment(Base):
    """A controlled experiment comparing two teaching strategies."""
    __tablename__ = 'learning_experiments'
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name = Column(String, nullable=False)
    description = Column(Text)
    hypothesis = Column(Text)

    control_arm = Column(String, nullable=False)
    treatment_arm = Column(String, nullable=False)

    status = Column(String, default="draft")  # draft, running, completed, stopped

    assignment_strategy = Column(String, default="random")
    min_samples = Column(Integer, default=30)
    confidence_threshold = Column(Float, default=0.05)

    concept_filter = Column(String)
    cohort_filter = Column(String)

    created_at = Column(DateTime(timezone=True), server_default=func.now())
    completed_at = Column(DateTime(timezone=True))


class ExperimentAssignment(Base):
    """A single assignment of a student+concept to an experiment arm."""
    __tablename__ = 'experiment_assignments'
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    experiment_id = Column(UUID(as_uuid=True), ForeignKey('learning_experiments.id'), nullable=False)
    student_id = Column(UUID(as_uuid=True), ForeignKey('students.id'), nullable=False)
    concept_id = Column(UUID(as_uuid=True), ForeignKey('concepts.id'), nullable=False)

    arm = Column(String, nullable=False)
    intervention_type = Column(String)
    intervention_id = Column(UUID(as_uuid=True), ForeignKey('learning_interventions.id'), unique=True)

    assigned_at = Column(DateTime(timezone=True), server_default=func.now())

    experiment = relationship("LearningExperiment")


class ExperimentResult(Base):
    """Aggregated outcome comparison between arms."""
    __tablename__ = 'experiment_results'
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    experiment_id = Column(UUID(as_uuid=True), ForeignKey('learning_experiments.id'), nullable=False)

    arm = Column(String, nullable=False)
    sample_size = Column(Integer, default=0)

    avg_elg = Column(Float)
    avg_mastery_gain = Column(Float)
    avg_retention_gain = Column(Float)
    completion_rate = Column(Float)

    statistically_significant = Column(Boolean, default=False)
    p_value = Column(Float)
    effect_size = Column(Float)

    computed_at = Column(DateTime(timezone=True), server_default=func.now())

    experiment = relationship("LearningExperiment")


# --- Phase 8.9 — Policy Learner (Bayesian Thompson Sampling) ---

class LearningPolicy(Base):
    """Bayesian policy state for a student+concept+strategy.

    Uses Beta-Binomial model: alpha = effective successes, beta = effective failures.
    Thompson Sampling draws from Beta(alpha, beta) to select strategies.
    """
    __tablename__ = 'learning_policies'
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    student_id = Column(UUID(as_uuid=True), ForeignKey('students.id'), nullable=False, index=True)
    concept_id = Column(UUID(as_uuid=True), ForeignKey('concepts.id'), nullable=False, index=True)
    strategy = Column(String, nullable=False)

    alpha = Column(Float, default=1.0)  # Beta prior: successes
    beta = Column(Float, default=1.0)   # Beta prior: failures

    sample_count = Column(Integer, default=0)
    avg_elg = Column(Float)
    total_elg = Column(Float, default=0.0)

    policy_type = Column(String, default="bayesian")  # rule, bayesian, experiment, random

    last_updated = Column(DateTime(timezone=True), server_default=func.now())

    student = relationship("Student")
    concept = relationship("Concept")


# --- Phase 8.96 — Learning Data Warehouse ---

class DimStudent(Base):
    """Student dimension for warehouse analytics."""
    __tablename__ = 'dim_students'
    id = Column(UUID(as_uuid=True), primary_key=True)
    name = Column(String)
    degree = Column(String)
    semester = Column(Integer)
    created_at = Column(DateTime(timezone=True))


class DimConcept(Base):
    """Concept dimension for warehouse analytics."""
    __tablename__ = 'dim_concepts'
    id = Column(UUID(as_uuid=True), primary_key=True)
    name = Column(String)
    subject_id = Column(UUID(as_uuid=True))
    difficulty = Column(Float)


class DimStrategy(Base):
    """Strategy dimension (intervention type + source)."""
    __tablename__ = 'dim_strategies'
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    intervention_type = Column(String, nullable=False)
    intervention_source = Column(String)


class FactIntervention(Base):
    """Central fact table: every teaching intervention with full context."""
    __tablename__ = 'fact_interventions'
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)

    intervention_id = Column(UUID(as_uuid=True), unique=True)
    student_id = Column(UUID(as_uuid=True), ForeignKey('dim_students.id'), nullable=False, index=True)
    concept_id = Column(UUID(as_uuid=True), ForeignKey('dim_concepts.id'), nullable=False, index=True)
    strategy_id = Column(UUID(as_uuid=True), ForeignKey('dim_strategies.id'))

    intervention_type = Column(String, nullable=False)
    intervention_source = Column(String)
    policy_type = Column(String)

    pre_mastery = Column(Float)
    pre_forgetting_risk = Column(Float)
    pre_velocity = Column(Float)

    post_mastery = Column(Float)
    post_forgetting_risk = Column(Float)
    post_velocity = Column(Float)

    mastery_gain = Column(Float)
    retention_gain = Column(Float)
    velocity_gain = Column(Float)
    quiz_accuracy_gain = Column(Float)
    elg = Column(Float)

    cohort = Column(String)

    duration_minutes = Column(Float)
    started_at = Column(DateTime(timezone=True))
    completed_at = Column(DateTime(timezone=True))
    created_at = Column(DateTime(timezone=True), server_default=func.now())


class FactExperimentAssignment(Base):
    """Fact table: experiment assignments with outcomes."""
    __tablename__ = 'fact_experiment_assignments'
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)

    experiment_id = Column(UUID(as_uuid=True), nullable=False, index=True)
    assignment_id = Column(UUID(as_uuid=True), unique=True)
    student_id = Column(UUID(as_uuid=True), ForeignKey('dim_students.id'))
    concept_id = Column(UUID(as_uuid=True), ForeignKey('dim_concepts.id'))

    arm = Column(String, nullable=False)
    experiment_name = Column(String)
    intervention_type = Column(String)
    elg = Column(Float)
    mastery_gain = Column(Float)

    assigned_at = Column(DateTime(timezone=True))


class FactPolicyDecision(Base):
    """Fact table: policy recommendations with outcomes."""
    __tablename__ = 'fact_policy_decisions'
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)

    policy_id = Column(UUID(as_uuid=True))
    student_id = Column(UUID(as_uuid=True), ForeignKey('dim_students.id'))
    concept_id = Column(UUID(as_uuid=True), ForeignKey('dim_concepts.id'))

    strategy = Column(String)
    policy_type = Column(String)
    expected_elg = Column(Float)
    actual_elg = Column(Float)

    was_exploration = Column(Boolean)
    calibration_error = Column(Float)

    decided_at = Column(DateTime(timezone=True))
