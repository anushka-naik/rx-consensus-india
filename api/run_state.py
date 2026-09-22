"""In-memory store for pipeline run state. No persistence -- a run
lives only as long as the server process, consistent with this being
throwaway demo tooling (see spec section 5/9)."""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field


@dataclass
class RunState:
    run_id: str
    events: list[dict] = field(default_factory=list)
    complete: bool = False


_RUNS: dict[str, RunState] = {}


def create_run() -> RunState:
    run_id = str(uuid.uuid4())
    state = RunState(run_id=run_id)
    _RUNS[run_id] = state
    return state


def get_run(run_id: str) -> RunState | None:
    return _RUNS.get(run_id)


def record_event(run_id: str, event: dict) -> None:
    state = _RUNS[run_id]
    state.events.append(event)
    if event.get("status") == "complete":
        state.complete = True
