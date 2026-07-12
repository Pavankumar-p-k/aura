"""Warm up Ollama models"""
import httpx, json, sys

with httpx.Client(timeout=300.0) as client:
    # Check if nomic-embed-text is available
    r = client.get("http://localhost:11434/api/tags")
    models = [m['name'] for m in r.json().get('models', [])]
    print(f"Available models: {models}")

    # Test embedding
    print("Testing nomic-embed-text embedding...")
    r = client.post("http://localhost:11434/api/embed", json={
        "model": "nomic-embed-text",
        "input": ["What is a process in operating systems?"]
    }, timeout=300.0)
    if r.status_code == 200:
        print(f"Embedding OK: {len(r.json()['embeddings'][0])} dimensions")
    else:
        print(f"Embedding FAILED: {r.status_code} {r.text[:200]}")

    # Test generation
    print("Testing qwen2.5:7b generation...")
    r = client.post("http://localhost:11434/api/generate", json={
        "model": "qwen2.5:7b",
        "prompt": "What is a process? Answer in one sentence.",
        "options": {"num_predict": 100},
        "stream": False
    }, timeout=300.0)
    if r.status_code == 200:
        print(f"Generation OK: {r.json().get('response','')[:100]}")
    else:
        print(f"Generation FAILED: {r.status_code} {r.text[:200]}")
