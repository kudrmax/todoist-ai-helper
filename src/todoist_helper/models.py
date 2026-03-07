from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum


class ProcessingState(Enum):
    NEW = "new"
    PROCESSING = "processing"
    WAITING = "waiting"
    DONE = "done"
    ERROR = "error"


@dataclass
class TaskContext:
    task_id: str
    state: ProcessingState = ProcessingState.NEW
    last_claude_comment_id: str | None = None
    retry_count: int = 0
    processing_started_at: float | None = None
