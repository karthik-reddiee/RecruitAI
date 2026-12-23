import httpx

TTS_URL = "http://127.0.0.1:8001"
SUPPORTED_LANGUAGES = {"English", "Hindi", "Telugu"}
DEFAULT_SPEAKERS = {"English": None, "Hindi": "Amit", "Telugu": "Sravani"}


async def synthesize_speech(text: str, language: str) -> bytes:
    if language not in SUPPORTED_LANGUAGES:
        raise ValueError("Unsupported language. Choose English, Hindi, or Telugu.")
    if not text or not text.strip():
        raise ValueError("Text to synthesize cannot be empty.")

    payload = {
        "text": text.strip(),
        "language": language,
        "speaker": DEFAULT_SPEAKERS[language],
    }
    async with httpx.AsyncClient(timeout=45.0) as client:
        response = await client.post(f"{TTS_URL}/synthesize", json=payload)
        response.raise_for_status()
        return response.content
