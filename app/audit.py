from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path


def log_event(storage: Path, request_id: str, actor: str, tool: str, outcome: str, count: int = 0) -> None:
    storage.mkdir(parents=True, exist_ok=True)
    payload = {"at": datetime.now(timezone.utc).isoformat(), "request_id": request_id, "actor": actor, "tool": tool, "outcome": outcome, "count": count}
    with (storage / "audit.jsonl").open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(payload) + "\n")
