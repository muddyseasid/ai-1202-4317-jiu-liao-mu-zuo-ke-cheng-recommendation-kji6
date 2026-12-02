from dataclasses import dataclass, field
from typing import Mapping

from ..primitives import Problem, integer, real, text, words


@dataclass(frozen=True)
class Decision:
    hit: object
    eligible: bool
    reason: str
    value: float = 0.0
    details: Mapping = field(default_factory=dict)

    def alternatives(self):
        return self.hit.row['key'], self.reason


def allow(hit, reason, value, **evidence):
    return Decision(hit, True, reason, value, evidence)


def refuse(hit, reason, **evidence):
    return Decision(hit, False, reason, 0.0, evidence)


@dataclass(frozen=True)
class ReuseProfile:
    materials: tuple[str, ...]
    tools: tuple[str, ...]
    skill: int
    hours: int
    frequency_cap: int
    profile: str

    @classmethod
    def read(cls, values):
        supported = {'frequency_cap', 'hours', 'locale', 'materials', 'profile', 'skill', 'tools'}
        unknown = sorted(values.keys() - supported)
        if unknown:
            raise Problem('UNKNOWN_QUERY_FACT', unknown[0])
        parsed = cls(
            materials=words(values.get('materials'), 'materials'),
            tools=words(values.get('tools'), 'tools'),
            skill=integer(values.get('skill'), 'skill'),
            hours=integer(values.get('hours'), 'hours'),
            frequency_cap=integer(values.get('frequency_cap'), 'frequency_cap', 1, 20),
            profile=text(values.get('profile'), 'profile'),
        )
        return parsed
