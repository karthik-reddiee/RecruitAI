
from pydantic import BaseModel, Field
from typing import Optional


class CandidateCreate(BaseModel):
    candidate_name: str = Field(min_length=2)
    phone_number: str = Field(min_length=10)
    email: Optional[str] = None
    position: str
    experience: float = Field(ge=0)
    preferred_language: str = "English"
    contact_consent: bool


class CandidateResponse(BaseModel):
    candidate_id: int
    candidate_name: str
    phone_number: str
    email: Optional[str]
    position: str
    experience: float
    preferred_language: str
    contact_consent: bool
    status: str
