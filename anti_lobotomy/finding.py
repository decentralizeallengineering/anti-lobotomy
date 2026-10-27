"""The shared finding record."""

from dataclasses import dataclass

SEVERITY = {"high": 3, "medium": 2, "low": 1}


@dataclass
class Finding:
    severity: str  # high, medium or low
    area: str  # settings, hooks or transcripts
    title: str
    detail: str
    hint: str
    weight: float = 0.0  # tie-break inside one severity: larger ranks first

    def sort_key(self):
        return (-SEVERITY[self.severity], -self.weight, self.area, self.title)
