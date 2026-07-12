"""Check concept tag alignment between Qdrant, Postgres, and mastery records"""
import sys; sys.path.insert(0, 'apps/backend')
from sqlalchemy import create_engine, text; from config import settings
from sqlalchemy.orm import sessionmaker
engine = create_engine(settings.DATABASE_URL)
db = sessionmaker(bind=engine)()
from qdrant_client import QdrantClient
qdrant = QdrantClient(host=settings.QDRANT_HOST, port=settings.QDRANT_PORT)

print('=== QDRANT CHUNKS ===')
pts, _ = qdrant.scroll(collection_name='aura_resources', limit=20, with_payload=True, with_vectors=False)
for p in pts:
    pl = p.payload or {}
    cid = pl.get('concept_id', '')
    display = str(cid)[:16] if cid else 'EMPTY'
    print(f'  point_id={str(p.id)[:12]} concept_id={display} resource={str(pl.get("resource_id",""))[:16]} page={pl.get("page_number")}')

print()
print('=== CONCEPT SUBJECT MAPPING ===')
concepts = db.execute(text('SELECT id, name, subject_id FROM concepts')).fetchall()
for c in concepts:
    print(f'  concept={str(c[0])[:12]} name={c[1]} subject={str(c[2])[:12]}')

print()
print('=== MASTERY RECORDS with concept SUBJECT ===')
rows = db.execute(text('''
    SELECT mr.student_id, mr.concept_id, c.name, c.subject_id, mr.score, mr.total_review_count
    FROM mastery_records mr
    JOIN concepts c ON c.id = mr.concept_id
''')).fetchall()
for r in rows:
    print(f'  student={str(r[0])[:12]} concept={str(r[1])[:12]} ({r[2][:30]}) subject={str(r[3])[:12]} score={r[4]:.2f} reviews={r[5]}')

print()
print('=== QDRANT CONCEPT_IDS vs CONCEPTS ===')
pts, _ = qdrant.scroll(collection_name='aura_resources', limit=20, with_payload=True, with_vectors=False)
for p in pts:
    pl = p.payload or {}
    cid = pl.get('concept_id', '')
    if cid and cid.strip():
        concept = db.execute(text('SELECT id, name, subject_id FROM concepts WHERE id = %s'), (cid,)).fetchone()
        if concept:
            print(f'  point_id={str(p.id)[:12]} concept_id={cid[:16]} -> concept={concept[1][:30]} subject={str(concept[2])[:12]}')
        else:
            print(f'  point_id={str(p.id)[:12]} concept_id={cid[:16]} -> NOT FOUND in concepts table!')
    else:
        print(f'  point_id={str(p.id)[:12]} concept_id=EMPTY')

db.close()
