import json, sys, urllib.request
r = urllib.request.urlopen("http://localhost:8000/api/resources", timeout=5)
data = json.load(r)
for res in data:
    print(f"  {res['file_name'][:50]:50s} status={res['status']:15s} id={res['id'][:12]}...")
print(f"\nTotal: {len(data)} resources")
