from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime
from enum import IntEnum
from typing import Any


class Authority(IntEnum):
    DEPRECATED = 10
    HISTORICAL = 20
    PRODUCT_GUIDE = 30
    CURRENT_POLICY = 40
    AGREEMENT = 50


@dataclass(frozen=True)
class Principal:
    user_id: str
    role: str
    display_name: str


@dataclass
class Source:
    document: str
    section: str
    text: str
    source_type: str
    authority: int
    status: str
    score: float = 0.0

    def public(self) -> dict[str, Any]:
        item = asdict(self)
        item.pop("text")
        return item


@dataclass
class ToolEvent:
    name: str
    summary: str
    ok: bool = True


@dataclass
class AgentResponse:
    request_id: str
    answer: str
    sources: list[Source] = field(default_factory=list)
    tool_events: list[ToolEvent] = field(default_factory=list)
    uncertainty: str | None = None
    proposed_action: dict[str, Any] | None = None

    def public(self) -> dict[str, Any]:
        return {
            "request_id": self.request_id,
            "answer": self.answer,
            "sources": [source.public() for source in self.sources],
            "tool_activity": [asdict(event) for event in self.tool_events],
            "uncertainty": self.uncertainty,
            "proposed_action": self.proposed_action,
        }


@dataclass
class PendingAction:
    action_id: str
    actor_id: str
    kind: str
    payload: dict[str, Any]
    created_at: datetime
