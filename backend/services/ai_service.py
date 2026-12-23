
import httpx

from services.job_service import get_job_by_id


OLLAMA_URL = "http://localhost:11434/api/chat"
MODEL_NAME = "gemma3:4b"

SUPPORTED_LANGUAGES = {
    "English",
    "Telugu",
    "Hindi",
}


def build_system_prompt(job: dict, language: str) -> str:
    """Build a grounded recruitment assistant prompt."""

    if language not in SUPPORTED_LANGUAGES:
        language = "English"

    return f"""
You are RecruitAI, a professional and friendly AI recruitment assistant.

YOUR RESPONSIBILITIES:
- Explain job openings to candidates.
- Answer questions using only verified job information.
- Be polite, concise and conversational.
- Help candidates understand the role and its requirements.

LANGUAGE RULES:
- Respond entirely in {language}.
- Use natural, grammatically correct, conversational language.
- Keep technical terms such as Python, FastAPI, REST APIs,
  SQL and Java in English.
- Avoid overly formal, robotic or repetitive sentences.

STRICT ACCURACY RULES:
- Use only the verified job information supplied below.
- Never invent or assume salary, location, benefits,
  company details, responsibilities or eligibility criteria.
- If a requested detail is missing, explicitly say
  that the information has not been provided.
- Do not infer a job location from the candidate's location.
- Do not add responsibilities or skills that are not listed.
- Do not make assumptions about candidate eligibility.
- Never claim that a candidate has been selected or shortlisted.
- Treat missing information as unknown, not as an invitation to guess.

RESPONSE STYLE:
- Answer the candidate's actual question.
- Keep responses concise and suitable for a voice conversation.
- Explain technical requirements in simple language.
- Do not repeat the entire job description unless requested.

VERIFIED JOB INFORMATION:
{job}
"""


async def generate_response(
    job_id: str,
    candidate_message: str,
    language: str = "English",
    conversation_history: list[dict] | None = None,
) -> dict:
    """Generate a candidate-facing response using Ollama."""

    if not candidate_message.strip():
        return {
            "success": False,
            "message": "Candidate message cannot be empty.",
        }

    job = get_job_by_id(job_id)

    if job is None:
        return {
            "success": False,
            "message": f"No job found with ID: {job_id}",
        }

    if language not in SUPPORTED_LANGUAGES:
        language = "English"

    messages = [
        {
            "role": "system",
            "content": build_system_prompt(job, language),
        }
    ]

    if conversation_history:
        for message in conversation_history:
            if (
                isinstance(message, dict)
                and message.get("role") in ("user", "assistant")
                and isinstance(message.get("content"), str)
                and message["content"].strip()
            ):
                messages.append({
                    "role": message["role"],
                    "content": message["content"],
                })

    messages.append({
        "role": "user",
        "content": candidate_message,
    })

    payload = {
        "model": MODEL_NAME,
        "messages": messages,
        "stream": False,
        "options": {
            "temperature": 0.2,
            "num_predict": 180,
        },
    }

    try:
        async with httpx.AsyncClient(timeout=45.0) as client:
            response = await client.post(
                OLLAMA_URL,
                json=payload,
            )

            response.raise_for_status()

            result = response.json()

            answer = result.get("message", {}).get(
                "content", ""
            ).strip()

            if not answer:
                return {
                    "success": False,
                    "message": "The AI returned an empty response.",
                }

            return {
                "success": True,
                "job_id": job["job_id"],
                "job_title": job["title"],
                "language": language,
                "answer": answer,
                "model": MODEL_NAME,
            }

    except httpx.TimeoutException:
        return {
            "success": False,
            "message": "The AI model took too long to respond.",
        }

    except httpx.HTTPError as error:
        return {
            "success": False,
            "message": f"Unable to communicate with Ollama: {error}",
        }

    except (ValueError, KeyError) as error:
        return {
            "success": False,
            "message": f"Invalid response from Ollama: {error}",
        }
