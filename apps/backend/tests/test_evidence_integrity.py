# Regression tests for evidence integrity fixes
# BUG-1: complete_intervention idempotency guard
# BUG-2: record_outcome idempotency guard + unique constraint
# BUG-3: Campaign experiments created with correct status
# BUG-4: Mann-Whitney U tie correction
import sys, os, uuid as uuid_mod
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from database import SessionLocal
from models import (
    LearningIntervention, LearningExperiment, ExperimentAssignment,
    ExperimentResult,
)
from services.effectiveness_engine import EffectivenessEngine
from services.experiment_platform import ExperimentPlatform
from services.experiment_expansion import ExperimentCampaigns
from sqlalchemy import text

db = SessionLocal()
engine = EffectivenessEngine()
platform = ExperimentPlatform()

pass_count = 0
fail_count = 0

# Create test student and concept (required by FK constraints)
from models import Student, Concept, Subject

test_student = Student(
    id=uuid_mod.uuid4(),
    name="Test Evidence Student",
    email=f"evidence_test_{uuid_mod.uuid4().hex[:8]}@test.aura",
    degree="Test",
    semester=1,
)
db.add(test_student)
db.commit()

test_subject = Subject(
    id=uuid_mod.uuid4(),
    student_id=test_student.id,
    name="Test Subject",
)
db.add(test_subject)
db.commit()

test_concept = Concept(
    id=uuid_mod.uuid4(),
    name=f"Test Concept {uuid_mod.uuid4().hex[:8]}",
    subject_id=test_subject.id,
)
db.add(test_concept)
db.commit()

TEST_STUDENT = str(test_student.id)
TEST_CONCEPT = str(test_concept.id)

def check(label, condition, detail=""):
    global pass_count, fail_count
    if condition:
        print(f"  PASS: {label}")
        pass_count += 1
    else:
        print(f"  FAIL: {label} {detail}")
        fail_count += 1

# ── BUG-1: complete_intervention idempotency ─────────────────

print("=" * 60)
print("BUG-1: complete_intervention rejects double-completion")

# Create an intervention
rec = engine.record_intervention(TEST_STUDENT, TEST_CONCEPT, "lesson")
iv_id = rec["id"]
check("intervention created", "id" in rec)

# Complete it once
result1 = engine.complete_intervention(iv_id, quiz_accuracy_gain=0.5)
check("first completion succeeds", result1.get("ok") is True)

# Complete it again — should fail
result2 = engine.complete_intervention(iv_id, quiz_accuracy_gain=0.8)
check("second completion rejected", "error" in result2)
check("error message mentions already completed", "already" in result2.get("error", "").lower())

# Verify ELG was not overwritten by second call
iv = db.query(LearningIntervention).filter(
    LearningIntervention.id == uuid_mod.UUID(iv_id)
).first()
check("success_score preserved", iv.success_score == result1["success_score"])
check("completed_at preserved", iv.completed_at is not None)

# ── BUG-2: record_outcome idempotency ────────────────────────

print()
print("=" * 60)
print("BUG-2: record_outcome rejects double-link")

# Create a temporary experiment
exp = LearningExperiment(
    id=uuid_mod.uuid4(),
    name=f"test_integrity_{uuid_mod.uuid4().hex[:8]}",
    control_arm="lesson",
    treatment_arm="quiz",
    status="running",
    min_samples=30,
    confidence_threshold=0.05,
)
db.add(exp)
db.commit()
eid = str(exp.id)

# Create an assignment
ct_count = db.query(ExperimentAssignment).filter(
    ExperimentAssignment.experiment_id == exp.id,
    ExperimentAssignment.arm == "control",
).count()

assign = ExperimentAssignment(
    id=uuid_mod.uuid4(),
    experiment_id=exp.id,
    student_id=uuid_mod.UUID(TEST_STUDENT),
    concept_id=uuid_mod.UUID(TEST_CONCEPT),
    arm="control",
)
db.add(assign)
db.commit()
aid1 = str(assign.id)

# Record outcome once
outcome1 = platform.record_outcome(aid1, iv_id)
check("first outcome recording succeeds",
      outcome1.get("ok") is True)

# Record same outcome again — should fail
outcome2 = platform.record_outcome(aid1, iv_id)
check("duplicate assignment outcome rejected",
      "error" in outcome2)

# Create a second assignment and try to link the same intervention
assign2 = ExperimentAssignment(
    id=uuid_mod.uuid4(),
    experiment_id=exp.id,
    student_id=uuid_mod.UUID(TEST_STUDENT),
    concept_id=uuid_mod.UUID(TEST_CONCEPT),
    arm="treatment",
)
db.add(assign2)
db.commit()
aid2 = str(assign2.id)

outcome3 = platform.record_outcome(aid2, iv_id)
check("same intervention to different assignment rejected",
      "error" in outcome3)
check("error mentions different assignment",
      "different assignment" in outcome3.get("error", "").lower())

# Cleanup experiment
db.query(ExperimentResult).filter(
    ExperimentResult.experiment_id == exp.id
).delete()
db.query(ExperimentAssignment).filter(
    ExperimentAssignment.experiment_id == exp.id
).delete()
db.query(LearningExperiment).filter(
    LearningExperiment.id == exp.id
).delete()
db.commit()

# ── BUG-3: Campaign experiments created with correct status ──

print()
print("=" * 60)
print("BUG-3: Campaign experiments use draft->running lifecycle")

# Remove any existing campaign experiments for clean test
CAMPAIGN_NAMES = [
    "Lesson vs Teaching Session",
    "Lesson vs Lesson + Diagram",
    "Quiz Before vs After Lesson",
    "Review vs Study",
]
ec = ExperimentCampaigns()
for cname in CAMPAIGN_NAMES:
    existing = db.query(LearningExperiment).filter(
        LearningExperiment.name == cname
    ).all()
    for e in existing:
        db.query(ExperimentResult).filter(
            ExperimentResult.experiment_id == e.id
        ).delete()
        db.query(ExperimentAssignment).filter(
            ExperimentAssignment.experiment_id == e.id
        ).delete()
        db.delete(e)
db.commit()

created = ec.create_experiments_for_campaigns()
check("campaign experiments created", len(created) > 0, detail=f"got {len(created)}")

CAMPAIGN_NAME_MAP = {
    "campaign_lesson_vs_teaching": "Lesson vs Teaching Session",
    "campaign_diagram_effect": "Lesson vs Lesson + Diagram",
    "campaign_quiz_timing": "Quiz Before vs After Lesson",
    "campaign_review_vs_study": "Review vs Study",
}
for cid in created:
    cname = CAMPAIGN_NAME_MAP.get(cid)
    if cname:
        campaign_exp = db.query(LearningExperiment).filter(
            LearningExperiment.name == cname,
        ).first()
        if campaign_exp:
            check(f"campaign '{cid}' status is running",
                  campaign_exp.status == "running",
                  detail=f"got '{campaign_exp.status}'")
        else:
            print(f"  DEBUG: experiment '{cname}' not found in DB")

# Cleanup campaign experiments
for cname in CAMPAIGN_NAMES:
    existing = db.query(LearningExperiment).filter(
        LearningExperiment.name == cname
    ).all()
    for e in existing:
        db.query(ExperimentResult).filter(
            ExperimentResult.experiment_id == e.id
        ).delete()
        db.query(ExperimentAssignment).filter(
            ExperimentAssignment.experiment_id == e.id
        ).delete()
        db.delete(e)
db.commit()
ec.close()

# ── BUG-4: Mann-Whitney U tie correction ─────────────────────

print()
print("=" * 60)
print("BUG-4: Mann-Whitney U handles ties without error")

# Test with tied values
g1 = [0.5, 0.5, 0.5, 0.6, 0.7]
g2 = [0.5, 0.5, 0.6, 0.7, 0.8]
p = platform._mann_whitney_u(g1, g2)
check("p-value is valid float (0-1)", 0 <= p <= 1, detail=f"p={p}")

# Test with identical groups (many ties)
g1 = [0.5, 0.5, 0.5, 0.5]
g2 = [0.5, 0.5, 0.5, 0.5]
p = platform._mann_whitney_u(g1, g2)
check("p-value=1.0 for identical groups", abs(p - 1.0) < 0.01, detail=f"p={p}")

# Test with clearly different groups
g1 = [0.1, 0.1, 0.2, 0.1]
g2 = [0.9, 0.8, 0.9, 0.9]
p = platform._mann_whitney_u(g1, g2)
check("p-value small for different groups", p < 0.05, detail=f"p={p}")

# Test with small n (n=1 each)
g1 = [0.5]
g2 = [0.7]
p = platform._mann_whitney_u(g1, g2)
check("p-value valid for n=1 each", 0 <= p <= 1, detail=f"p={p}")

# ── Summary ──────────────────────────────────────────────────

print()
print("=" * 60)
total = pass_count + fail_count
print(f"RESULTS: {pass_count}/{total} passed, {fail_count}/{total} failed")
if fail_count > 0:
    print("SOME TESTS FAILED")
    sys.exit(1)
else:
    print("ALL TESTS PASSED")

engine.close()
platform.close()

# Cleanup test data (order matters: FK constraints)
db.query(LearningIntervention).filter(
    LearningIntervention.student_id == test_student.id
).delete()
db.query(Concept).filter(Concept.id == test_concept.id).delete()
db.query(Subject).filter(Subject.id == test_subject.id).delete()
db.query(Student).filter(Student.id == test_student.id).delete()
db.commit()
db.close()
