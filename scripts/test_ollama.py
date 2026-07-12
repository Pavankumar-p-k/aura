import httpx, json
r = httpx.post("http://localhost:11434/api/generate",
    json={"model":"qwen2.5:7b","prompt":"Say hello world in 5 words","stream":False}, timeout=30)
print(r.status_code)
print(r.text[:500])
