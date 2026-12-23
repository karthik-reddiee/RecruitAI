
import json
from pathlib import Path
from typing import Optional


JOBS_DIRECTORY = (
    Path(__file__).resolve().parents[2] / "data" / "jobs"
)


def load_all_jobs() -> list[dict]:
    """Load all job descriptions from the JSON knowledge base."""

    if not JOBS_DIRECTORY.exists():
        raise FileNotFoundError(
            f"Jobs directory not found: {JOBS_DIRECTORY}"
        )

    jobs = []

    for file_path in sorted(JOBS_DIRECTORY.glob("*.json")):
        with file_path.open("r", encoding="utf-8") as file:
            job = json.load(file)

        if not isinstance(job, dict):
            raise ValueError(f"Invalid job data in {file_path.name}")

        if not job.get("job_id") or not job.get("title"):
            raise ValueError(
                f"Missing job_id or title in {file_path.name}"
            )

        jobs.append(job)

    return jobs


def get_job_by_id(job_id: str) -> Optional[dict]:
    """Retrieve a job using its unique job ID."""

    for job in load_all_jobs():
        if job["job_id"].lower() == job_id.lower():
            return job

    return None


def get_job_by_title(title: str) -> Optional[dict]:
    """Retrieve a job using its exact title."""

    normalized_title = title.strip().lower()

    for job in load_all_jobs():
        if job["title"].strip().lower() == normalized_title:
            return job

    return None


def get_available_jobs() -> list[dict]:
    """Return a concise list of available job descriptions."""

    jobs = load_all_jobs()

    return [
        {
            "job_id": job["job_id"],
            "title": job["title"],
            "category": job.get("category"),
            "experience": job.get("experience"),
            "demo": job.get("demo_metadata", {}).get(
                "is_real_company_job", False
            ),
        }
        for job in sorted(jobs, key=lambda item: item["job_id"])
    ]


def search_jobs(keyword: str) -> list[dict]:
    """
    Search job descriptions and rank results by relevance.

    Title matches receive the highest priority.
    """

    keyword = keyword.strip().lower()

    if not keyword:
        return []

    matching_jobs = []

    for job in load_all_jobs():

        title = job.get("title", "").lower()
        category = job.get("category", "").lower()

        description = job.get("description", "").lower()

        required_skills = [
            skill.lower()
            for skill in job.get("required_skills", [])
        ]

        preferred_skills = [
            skill.lower()
            for skill in job.get("preferred_skills", [])
        ]

        responsibilities = [
            item.lower()
            for item in job.get("responsibilities", [])
        ]

        score = 0

        if keyword == title:
            score += 100
        elif keyword in title:
            score += 80

        if keyword in category:
            score += 30

        if any(keyword in skill for skill in required_skills):
            score += 20

        if any(keyword in skill for skill in preferred_skills):
            score += 10

        if keyword in description:
            score += 5

        if any(keyword in item for item in responsibilities):
            score += 3

        if score > 0:
            matching_jobs.append((score, job))

    matching_jobs.sort(
        key=lambda item: (-item[0], item[1]["job_id"])
    )

    return [
        job for score, job in matching_jobs
    ]
