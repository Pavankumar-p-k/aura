"""Daily evidence monitor — run from root or backend dir."""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "apps", "backend"))
os.chdir(os.path.join(os.path.dirname(__file__), "..", "apps", "backend"))

from database import SessionLocal
from sqlalchemy import text

db = SessionLocal()
print("=== AURA OS — Daily Evidence Check ===")
print()

r = db.execute(text("""
SELECT 'interventions' k, count(*)::int v FROM learning_interventions
UNION ALL SELECT 'min_strat_samples' k, min(c)::int FROM (select count(*) c from learning_interventions group by intervention_type) _
UNION ALL SELECT 'evidence_debt' k, sum(greatest(0,20-c))::int FROM (select count(*) c from learning_interventions group by intervention_type) _
UNION ALL SELECT 'running_exp' k, count(*)::int FROM learning_experiments WHERE status='running'
UNION ALL SELECT 'completed_exp' k, count(*)::int FROM learning_experiments WHERE status='completed'
""")).all()
for k, v in r:
    print(f"  {k:20s} {v}")

print()
print("  Per intervention_type:")
r2 = db.execute(text("""
SELECT intervention_type, count(*) samples FROM learning_interventions GROUP BY intervention_type ORDER BY intervention_type
""")).all()
for s, c in r2:
    print(f"    {s:20s} {c:3d}")

db.close()

print()
print("  Thresholds: evidence_debt=0 | min_strat_samples>=20 | Alpha=100%")
print()
