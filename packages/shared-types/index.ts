export type UUID = string;

// --- Core Domain ---

export interface Student {
  id: UUID;
  name: string;
  email: string;
  degree: string;
  semester: number;
  created_at: string;
}

export interface StudentPreference {
  id: UUID;
  student_id: UUID;
  preferred_learning_style?: 'visual' | 'text' | 'auditory';
  daily_study_target_minutes: number;
  career_goal?: string;
  notification_settings: Record<string, any>;
}

export interface Subject {
  id: UUID;
  name: string;
  student_id: UUID;
  syllabus_text?: string;
}

export interface Professor {
  id: UUID;
  name: string;
}

export interface ProfessorSubject {
  professor_id: UUID;
  subject_id: UUID;
}

// --- Knowledge Graph ---

export interface GraphVersion {
  id: UUID;
  subject_id: UUID;
  version_number: number;
  created_at: string;
  created_by: 'AI' | 'User';
  change_reason?: string;
}

export interface Concept {
  id: UUID;
  name: string;
  description?: string;
  subject_id: UUID;
  difficulty?: number;
  mastery_score: number;
  last_reviewed?: string;
}

export interface ConceptDependency {
  id: UUID;
  graph_version_id: UUID;
  from_concept_id: UUID;
  to_concept_id: UUID;
  reason?: string;
  confidence?: number;
}

export interface ConceptResource {
  concept_id: UUID;
  resource_id: UUID;
}

// --- Resources & Ingestion ---

export type ResourceStatus = 
  | 'UPLOADED' 
  | 'PARSING' 
  | 'CHUNKING' 
  | 'EMBEDDING' 
  | 'STORING' 
  | 'READY' 
  | 'FAILED_PARSING' 
  | 'FAILED_EMBEDDING' 
  | 'FAILED_STORAGE';

export interface Resource {
  id: UUID;
  file_name: string;
  file_path: string;
  mime_type: string;
  file_size: number;
  sha256: string;
  status: ResourceStatus;
  subject_id: UUID;
  created_at: string;
}

export interface ResourceChunk {
  id: UUID;
  resource_id: UUID;
  chunk_index: number;
  page_number?: number;
  text: string;
  embedding_id?: string;
}

export type JobStatus = 'PENDING' | 'RUNNING' | 'COMPLETED' | 'FAILED';

export interface ProcessingJob {
  id: UUID;
  resource_id: UUID;
  job_type: 'OCR' | 'EMBED' | 'PARSE';
  status: JobStatus;
  progress: number;
  started_at?: string;
  completed_at?: string;
  error_message?: string;
}

// --- Learning Analytics ---

export interface LearningEvent {
  id: UUID;
  student_id: UUID;
  concept_id?: UUID;
  resource_id?: UUID;
  event_type: string;
  score?: number;
  duration_seconds?: number;
  timestamp: string;
}

export interface MasteryRecord {
  id: UUID;
  concept_id: UUID;
  student_id: UUID;
  score: number;
  quiz_count: number;
  last_quizzed?: string;
  forgetting_risk?: number;
}

export interface ConceptMasterySnapshot {
  id: UUID;
  student_id: UUID;
  concept_id: UUID;
  score: number;
  timestamp: string;
}

// --- Exams & Goals ---

export interface ExamPaper {
  id: UUID;
  subject_id: UUID;
  year?: number;
  file_path: string;
  analyzed_at?: string;
}

export interface Question {
  id: UUID;
  paper_id: UUID;
  text: string;
  difficulty?: number;
  marks?: number;
}

export interface QuestionConcept {
  question_id: UUID;
  concept_id: UUID;
}

export interface ExamTopicFrequency {
  id: UUID;
  paper_id: UUID;
  concept_id: UUID;
  frequency_count: number;
}

export interface Goal {
  id: UUID;
  student_id: UUID;
  type: 'exam' | 'career' | 'project';
  target_text: string;
  deadline?: string;
}

export interface GoalConceptGap {
  goal_id: UUID;
  concept_id: UUID;
}

export interface GraphFeedback {
  id: UUID;
  student_id: UUID;
  subject_id: UUID;
  action: string;
  before_state?: Record<string, any>;
  after_state?: Record<string, any>;
  timestamp: string;
}

// --- AI Observability ---

export interface AIModelRun {
  id: UUID;
  model_name: string;
  model_version?: string;
  task_type: string;
  input_hash?: string;
  output_hash?: string;
  resource_id?: UUID;
  subject_id?: UUID;
  execution_time_ms?: number;
  token_count?: number;
  created_at: string;
}
