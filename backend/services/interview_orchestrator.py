from dataclasses import dataclass


@dataclass(frozen=True)
class Stage:
    name: str
    questions: tuple[tuple[str, str], ...]


STAGES = (
    Stage("Introduction", (("intro_interest", "Please introduce yourself and tell me what interests you about this opportunity."),)),
    Stage("Background", (("background_experience", "Could you describe your most relevant experience for this role?"),)),
    Stage("Technical assessment", (("technical_skills", "Which technical skills have you used most recently in your work or projects?"),)),
    Stage("Problem solving", (("problem_solving", "Tell me about a challenging problem you solved and how you approached it."),)),
    Stage("Closing", (("closing_availability", "Is there anything else you would like us to know, and when could you be available to start?"),)),
)


def stage_for(index: int) -> Stage:
    return STAGES[min(max(index, 0), len(STAGES) - 1)]


def next_stage_index(index: int) -> int | None:
    return index + 1 if index + 1 < len(STAGES) else None


def is_meaningful_answer(content: str) -> bool:
    return len(content.strip()) >= 3
