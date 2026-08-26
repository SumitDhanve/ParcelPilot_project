from __future__ import annotations

import json
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .auth import require
from .models import PendingAction, Principal


class EscalationTool:
    def __init__(self, storage: Path) -> None:
        self.storage = storage
        self.pending: dict[str, PendingAction] = {}

    def prepare(self, principal: Principal, title: str, summary: str) -> dict[str, str]:
        require(principal, "escalation:prepare")
        action = PendingAction(uuid.uuid4().hex, principal.user_id, "create_escalation", {"title": title, "summary": summary}, datetime.now(timezone.utc))
        self.pending[action.action_id] = action
        return {"action_id": action.action_id, "kind": action.kind, **action.payload, "confirmation_required": "Reply by clicking Confirm; this has not been created."}

    def confirm(self, principal: Principal, action_id: str) -> dict[str, str]:
        require(principal, "escalation:confirm")
        action = self.pending.get(action_id)
        if not action or action.actor_id != principal.user_id or datetime.now(timezone.utc) - action.created_at > timedelta(minutes=10):
            raise ValueError("This proposed action is missing, belongs to another user, or has expired.")
        self.storage.mkdir(parents=True, exist_ok=True)
        record = {"escalation_id": f"ESC-{uuid.uuid4().hex[:8].upper()}", "created_at": datetime.now(timezone.utc).isoformat(), "actor": principal.user_id, **action.payload}
        with (self.storage / "escalations.jsonl").open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(record) + "\n")
        del self.pending[action_id]
        return record
