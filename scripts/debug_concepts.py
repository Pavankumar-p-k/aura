"""Debug concept ID alignment between Qdrant and Postgres"""
import sys; sys.path.insert(0, 'apps/backend')
from database import SessionLocal; import uuid; from sqlalchemy import text
from config import settings; from qdrant_client import QdrantClient
import psycopg2

db = SessionLocal()

# Get resources
resources = db.execute(text('SELECT * FROM resources')).fetchall()
print(f'Found {len(resources)} resources')
for r in resources:
    rid = str(r[0])
    rname = str(r[1]) if len(r) > 1 else ''
    rsid = str(r[4]) if len(r) > 4 else str(r[-1])
    print(f'  id={rid[:16]}... name={rname[:30]} subject_id={rsid[:20]}...')

# Get Qdrant concept info
print()
print('Qdrant points:')
qdrant = QdrantClient(host=settings.QDRANT_HOST, port=settings.QDRANT_PORT)
pts, _ = qdrant.scroll(collection_name='aura_resources', limit=10, with_payload=True, with_vectors=False)
for p in pts:
    pl = p.payload or {}
    rid = pl.get('resource_id', '')
    cid = pl.get('concept_id', '')
    cid_display = str(cid)[:16] if cid else 'EMPTY'
    rid_str = str(rid)
    pid_str = str(p.id)
    print(f'  point_id={pid_str[:12]} resource_id={rid_str[:16]} concept_id={cid_display}')

# Try psycopg2 for old concept IDs
print()
conn = psycopg2.connect(settings.DATABASE_URL)
cur = conn.cursor()
old_ids = [
    'daf22ca3-d08b-46c7-8de1-bbaabf0de1aa',
    '58fa517d-9580-41c2-8bcf-b248d2b24a52',
    '53d5c52e-8810-41c1-a654-467692b37014',
    '6ccd06ae-d6a3-49f0-bece-fdbb2b2f3ac2',
    '91569b58-3851-49a9-aa42-1a0a78e7a46d',
]
for cid in old_ids:
    cur.execute('SELECT id, name, subject_id FROM concepts WHERE id = %s', (cid,))
    r = cur.fetchone()
    if r:
        print(f'  psycopg2 FOUND: {str(r[0])[:16]} -> {r[1]} (subject={str(r[2])[:16]})')
    else:
        print(f'  psycopg2 NOT FOUND: {cid[:16]}')

# Also try SQLAlchemy
print()
for cid in old_ids:
    uid = uuid.UUID(cid)
    r = db.execute(text('SELECT id, name, subject_id FROM concepts WHERE id = :id'), {'id': uid}).fetchone()
    if r:
        print(f'  SQLA FOUND: {str(r[0])[:16]} -> {r[1]} (subject={str(r[2])[:16]})')
    else:
        print(f'  SQLA NOT FOUND: {cid[:16]}')

# Check the subject for the 38-concept set
print()
subjects = db.execute(text('SELECT DISTINCT subject_id FROM concepts ORDER BY subject_id')).fetchall()
for (sid,) in subjects:
    cnt = db.execute(text('SELECT COUNT(*) FROM concepts WHERE subject_id = :sid'), {'sid': sid}).scalar()
    if cnt in [15, 38, 500]:
        print(f'  Subject {str(sid)[:20]}... has {cnt} concepts')

cur.close()
conn.close()
db.close()
