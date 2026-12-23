import json

import httpx

from services.job_service import get_job_by_id


OLLAMA_URL = "http://localhost:11434/api/chat"
MODEL_NAME = "gemma3:4b"
DECISIONS = {"FOLLOW_UP", "CLARIFICATION", "NEXT_QUESTION", "INSUFFICIENT_INFORMATION"}
DIFFICULTIES = ("EASY", "MEDIUM", "HARD")


def _bounded_score(value):
    return value if isinstance(value, int) and 0 <= value <= 5 else None


def validate_evaluation(payload: dict) -> dict:
    if not isinstance(payload, dict):
        raise ValueError("AI evaluation must be an object.")
    scores = {key: _bounded_score(payload.get(key)) for key in ("technical_correctness", "conceptual_understanding", "practical_application", "completeness", "communication_clarity")}
    if any(value is None for value in scores.values()):
        raise ValueError("AI evaluation contains invalid scores.")
    decision = payload.get("recommended_action")
    if decision not in DECISIONS:
        raise ValueError("AI evaluation contains an invalid recommended action.")
    return {**scores, "assessment": str(payload.get("assessment") or "Insufficient information."), "strengths": payload.get("strengths") if isinstance(payload.get("strengths"), list) else [], "missing_concepts": payload.get("missing_concepts") if isinstance(payload.get("missing_concepts"), list) else [], "incorrect_statements": payload.get("incorrect_statements") if isinstance(payload.get("incorrect_statements"), list) else [], "recommended_action": decision, "follow_up_question": payload.get("follow_up_question") if isinstance(payload.get("follow_up_question"), str) else None}


def fallback_evaluation(answer: str) -> dict:
    return validate_evaluation({"technical_correctness": 0, "conceptual_understanding": 0, "practical_application": 0, "completeness": 0, "communication_clarity": 0, "assessment": "Insufficient information for an AI assessment.", "recommended_action": "INSUFFICIENT_INFORMATION", "strengths": [], "missing_concepts": [], "incorrect_statements": []})


def adaptive_difficulty(evaluations: list[dict], experience_years: float | None = None) -> str:
    if len(evaluations) < 3:
        return "EASY" if (experience_years or 0) < 1 else "MEDIUM"
    scores = [sum(item.get(key, 0) for key in ("technical_correctness", "conceptual_understanding", "practical_application", "completeness", "communication_clarity")) / 5 for item in evaluations[-3:]]
    average = sum(scores) / len(scores)
    if average >= 4.0:
        return "HARD"
    if average <= 2.0:
        return "EASY"
    return "MEDIUM"


def job_context(job: dict) -> dict:
    return {"title": job.get("title"), "description": job.get("description"), "required_skills": job.get("required_skills", []), "preferred_skills": job.get("preferred_skills", []), "experience": job.get("experience"), "responsibilities": job.get("responsibilities", [])}


def fallback_question(job: dict, stage: str, difficulty: str = "MEDIUM") -> tuple[str, str, str | None]:
    skills = job.get("required_skills") or []
    skill = skills[0] if skills else None
    if stage == "Technical assessment" and skill:
        text = f"How have you used {skill} in a project, and what trade-offs did you consider?"
    elif stage == "Problem solving":
        text = "Describe a technical problem you solved, the options you considered, and how you validated the result."
    elif stage == "Background":
        text = f"Which part of your experience is most relevant to the {job.get('title', 'role')} position?"
    else:
        text = f"What interests you about the {job.get('title', 'role')} opportunity?"
    return text, stage.lower().replace(" ", "_"), skill


async def generate_question(job: dict, stage: str, difficulty: str, previous_questions: list[str]) -> tuple[str, str, str | None]:
    fallback = fallback_question(job, stage, difficulty)
    skills = job.get("required_skills") or []
    if not job.get("description") and not skills:
        return fallback
    prompt = {"job": job_context(job), "stage": stage, "difficulty": difficulty, "previous_questions": previous_questions[-20:]}
    system = "Generate exactly one interview question as JSON with keys question, category, related_skill. Use only the supplied job skills and description. Do not mention unrelated technologies. Avoid previous questions. Keep it appropriate to the stage and difficulty."
    try:
        async with httpx.AsyncClient(timeout=30.0) as client:
            response = await client.post(OLLAMA_URL, json={"model": MODEL_NAME, "messages": [{"role": "system", "content": system}, {"role": "user", "content": json.dumps(prompt)}], "stream": False, "format": "json", "options": {"temperature": 0, "num_predict": 120}})
            response.raise_for_status()
            data = json.loads(response.json().get("message", {}).get("content", ""))
        question = data.get("question")
        skill = data.get("related_skill") if data.get("related_skill") in skills else fallback[2]
        if not isinstance(question, str) or len(question.strip()) < 10 or question.strip() in previous_questions:
            return fallback
        return question.strip(), str(data.get("category") or stage.lower()), skill
    except (httpx.HTTPError, httpx.TimeoutException, json.JSONDecodeError, ValueError, TypeError):
        return fallback


async def evaluate_answer(job_id: str, stage: str, question: str, answer: str, history: list[dict]) -> dict:
    job = get_job_by_id(job_id)
    if job is None:
        raise ValueError("Job not found.")
    prompt = {"job": job, "stage": stage, "question": question, "candidate_answer": answer, "recent_history": history[-6:]}
    system = "Evaluate only the candidate answer against the supplied job and question. Return JSON with five integer scores from 0 to 5, assessment, strengths, missing_concepts, incorrect_statements, recommended_action (FOLLOW_UP, CLARIFICATION, NEXT_QUESTION, or INSUFFICIENT_INFORMATION), and follow_up_question. Do not infer protected characteristics or unstated facts. Use INSUFFICIENT_INFORMATION when evidence is inadequate."
    try:
        async with httpx.AsyncClient(timeout=45.0) as client:
            response = await client.post(OLLAMA_URL, json={"model": MODEL_NAME, "messages": [{"role": "system", "content": system}, {"role": "user", "content": json.dumps(prompt, ensure_ascii=False)}], "stream": False, "format": "json", "options": {"temperature": 0, "num_predict": 300}})
            response.raise_for_status()
            content = response.json().get("message", {}).get("content", "")
        return validate_evaluation(json.loads(content))
    except (httpx.HTTPError, httpx.TimeoutException, json.JSONDecodeError, ValueError):
        return fallback_evaluation(answer)
