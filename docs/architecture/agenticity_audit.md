# AURA OS — Agenticity Audit

> Agenticity: The degree to which the system exhibits agent-like capabilities (planning, execution, reflection, learning, autonomy).

---

## Pattern Search Results

| Pattern | Matches | Details |
|---------|---------|---------|
| `plan`/`planner` | **0** | No planning infrastructure anywhere |
| `agent` | **0** | (19 matches in npm package-lock.json — third-party HTTP libs, not AI agents) |
| `tool` (function-calling) | **0** | No Ollama `tools` param, no OpenAI function schemas, no tool registry |
| `reflection` | **0** | Pydantic validation exists but is type-checking, not self-evaluation |
| `decomposition` | **0** | No task breakdown or sub-task generation |
| `function_calling` | **0** | LLM used as text/JSON generator only |
| `multi-agent` | **0** | No agent orchestration or routing |
| `ReAct` | **0** | No chain-of-thought, no reasoning traces |
| `memory_loop` (iterative RAG) | **0** | Single-shot RAG only |
| `autonomy` (self-directed) | **0** | Cron jobs + hardcoded triggers only |

---

## Dimension Scores

### Planning: 1 / 10

No task decomposition, no execution planning, no dynamic plan generation. The system has hardcoded multi-step pipelines (e.g., `generate_graph` with fixed two-step sequence of extraction → dependencies). These are fixed workflows, not plans. The 1 point reflects that the system can sequence multiple LLM calls.

**Evidence**: `graph_service.py:66-103` (fixed pipeline), `job_manager.py:20-157` (rigid state machine). No `plan` token found anywhere.

### Execution: 5 / 10

Competent multi-step execution with state machines, progress tracking, retry logic, and SSE streaming. The `JobManager.process_resource()` implements a complete 5-stage ingestion pipeline. The `GraphService` has retry with exponential backoff.

**Evidence**: `job_manager.py:22-150` (state machine with progress), `graph_service.py:36-64` (retry logic), `resources.py:55,71-92` (SSE streaming). However, no dynamic execution engine — all flows are hardcoded.

### Reflection: 2 / 10

Pydantic schema validation of LLM JSON output exists (`graph_service.py:57-58`). Retry on JSON parse failure with exponential backoff (`graph_service.py:36-64`). Refusal prefix stripping (`search_service.py:136-154`). **Zero self-evaluation of answer quality, no hallucination detection, no output scoring.** GraphFeedback table exists but is never consumed for model improvement.

**Evidence**: `graph_service.py:57-58` (type checking, not reflection). `search_service.py:136-154` (post-processing, not self-correction).

### Learning: 4 / 10

SM-2 spaced repetition algorithm (`mastery_computer.py`) adjusts review schedules based on student performance. Confusion detector identifies struggling students via rule-based thresholds. MemoryInsightGenerator produces scheduled reminders. **But system does not learn from user feedback, does not fine-tune LLM, does not adapt prompt strategies.**

**Evidence**: `mastery_computer.py:19-64` (SM-2), `confusion_detector.py:22-59` (rule-based). `GraphFeedback` table is write-only — no code reads it to improve extraction quality.

### Autonomy: 2 / 10

Two autonomous behaviors: (1) nightly cron job for memory insight generation (`main.py:26-46`), (2) auto-triggered graph generation after resource ingestion (`job_manager.py:138-143`). **Both are hardcoded triggers. No goal-setting, no proactive outreach, no behavior adjustment based on state.**

---

## Overall Score

| Dimension | Score | Justification |
|-----------|-------|---------------|
| **Planning** | 1/10 | Zero planning infrastructure. Fixed sequential pipelines. |
| **Execution** | 5/10 | Competent multi-step execution with state machines and retries. No dynamic engine. |
| **Reflection** | 2/10 | Basic output validation and retry. No self-evaluation or quality loops. |
| **Learning** | 4/10 | SM-2 is genuine learning. No model adaptation from feedback. |
| **Autonomy** | 2/10 | Cron jobs and hardcoded triggers. No self-initiation. |
| **Total** | **14/50** | **Not an agent system. It is a pipeline-based RAG backend with analytics.** |

---

## Verdict

AURA OS is a **well-architected educational RAG backend with SM-2 analytics**, but has **zero agent-like capabilities**. It is a pipeline-based system (fixed sequences of operations) rather than an agent-based system (dynamic loops of perception, reasoning, action, and learning).

To reach agent status (score > 30/50), the system would need:
1. **Planning module**: Task decomposition + dynamic plan generation
2. **Tool-use framework**: Function-calling LLM with tool registry
3. **Reflection loops**: Self-evaluation of output quality with corrective feedback
4. **Iterative RAG**: Multi-hop retrieval with refinement
5. **Autonomous goal management**: Self-directed behavior based on student state
6. **Feedback consumption**: GraphFeedback → model fine-tuning pipeline
