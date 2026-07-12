"""Check which concept names are tagged in Qdrant chunks"""
import sys; sys.path.insert(0, 'apps/backend')
from config import settings
from qdrant_client import QdrantClient
import psycopg2

qdrant = QdrantClient(host=settings.QDRANT_HOST, port=settings.QDRANT_PORT)
conn = psycopg2.connect(settings.DATABASE_URL)
cur = conn.cursor()

pts, _ = qdrant.scroll(collection_name='aura_resources', limit=20, with_payload=True, with_vectors=False)
for p in pts:
    pl = p.payload or {}
    cid = pl.get('concept_id', '')
    if cid:
        cur.execute('SELECT name FROM concepts WHERE id = %s', (cid,))
        r = cur.fetchone()
        name = r[0] if r else 'NOT FOUND'
    else:
        name = 'EMPTY'
    print(f'  point_id={str(p.id)[:12]} concept_id={cid[:16] if cid else "EMPTY"} -> {name}')

cur.close()
conn.close()
