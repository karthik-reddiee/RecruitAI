import json

import httpx


OLLAMA_URL = "http://localhost:11434/api/chat"
MODEL_NAME = "gemma3:4b"


async def extract_candidate_facts(messages: list[dict]) -> dict:
    transcript = "\n".join(
        f"{item['role']}: {item['content']}"
        for item in messages
        if item.get("role") in {"user", "assistant"} and item.get("content")
    )
    if not transcript.strip():
        raise ValueError("The interview has no messages to analyze.")
    prompt = """Extract only facts explicitly stated by the candidate in this interview transcript. Return valid JSON with exactly these keys: skills (array of strings), experience (string or null), availability (string or null), interests (array of strings), summary (string). Never infer, guess, or add facts from the assistant. Use null or [] when unknown.\n\nTRANSCRIPT:\n""" + transcript
    async with httpx.AsyncClient(timeout=45.0) as client:
        response = await client.post(OLLAMA_URL, json={"model": MODEL_NAME, "messages": [{"role": "user", "content": prompt}], "stream": False, "format": "json", "options": {"temperature": 0, "num_predict": 300}})
        response.raise_for_status()
    content = response.json().get("message", {}).get("content", "")
    result = json.loads(content)
    return {
        "skills": result.get("skills") if isinstance(result.get("skills"), list) else [],
        "experience": result.get("experience"),
        "availability": result.get("availability"),
        "interests": result.get("interests") if isinstance(result.get("interests"), list) else [],
        "summary": result.get("summary") if isinstance(result.get("summary"), str) else "No explicit candidate facts were identified.",
    }
