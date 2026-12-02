from dataclasses import dataclass, field


@dataclass(frozen=True)
class OrderOption:
    """一名学员在一个班次上的可选证据，按适配度从高到低排列。"""

    key: str
    score: float
    rank: int
    prior_impressions: int


@dataclass(frozen=True)
class OrderChoices:
    """一单请求的全部可选班次，顺序即业务裁决给出的适配名次。"""

    index: int
    request: str
    options: tuple[OrderOption, ...]


@dataclass(frozen=True)
class Assignment:
    index: int
    request: str
    key: str
    option_rank: int
    score: float
    reassigned: bool
    prior_impressions: int


@dataclass(frozen=True)
class OrderError:
    index: int
    request: str | None
    error: str
    field: str | None = None


@dataclass(frozen=True)
class SeatPlan:
    assignments: tuple[Assignment, ...]
    unassigned: tuple[int, ...]
    errors: tuple[OrderError, ...]
    remaining_seats: dict = field(default_factory=dict)
    initial_seats: dict = field(default_factory=dict)
