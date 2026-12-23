from dataclasses import dataclass, field, asdict
from typing import Optional

@dataclass
class Job:
    job_id: str
    company: str
    title: str
    location: str
    url: str
    description: str
    provider: str
    published_date: Optional[str] = None
    date_kind: str = "unknown"  # published | updated | created | unknown
    employment_type: str = ""
    score: int = 0
    eligibility: str = "REVIEW"
    reason: str = ""
    matched_skills: list[str] = field(default_factory=list)
    experience: str = "Not specified"
    status: str = "DISCOVERED"
    def to_dict(self):
        return asdict(self)
