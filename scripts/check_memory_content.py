import sys; sys.path.insert(0, "apps/backend")
from fastapi.testclient import TestClient; from main import app
c = TestClient(app); sid = "00000000-0000-0000-0000-000000000000"

r = c.get(f"/api/memory/review-queue?student_id={sid}")
print("=== REVIEW QUEUE ===")
for item in r.json():
    print(f"  {item['concept_name']:40s} score={item['mastery_score']:.2f} interval={item['interval_days']}d risk={item['forgetting_risk']:.2f}")

r = c.get(f"/api/memory/insights?student_id={sid}")
print("\n=== INSIGHTS ===")
for item in r.json():
    print(f"  {item['insight_type']:25s} text='{(item['surface_text'] or '')[:80]}'")

r = c.get(f"/api/memory/velocity?student_id={sid}")
print("\n=== VELOCITY ===")
for item in r.json():
    print(f"  week={item['week']:15s} reviewed={item['concepts_reviewed']}")
