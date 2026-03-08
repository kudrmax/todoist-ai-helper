from __future__ import annotations

import logging
import time

from requests.exceptions import HTTPError
from todoist_api_python.api import TodoistAPI

logger = logging.getLogger(__name__)

MAX_RETRIES = 3
BACKOFF_BASE = 2


def _retry(func):
    """Decorator for retrying on HTTP 429/5xx with exponential backoff."""

    def wrapper(*args, **kwargs):
        last_exc = None
        for attempt in range(MAX_RETRIES):
            try:
                return func(*args, **kwargs)
            except HTTPError as e:
                status = e.response.status_code if e.response is not None else 0
                if status == 429 or status >= 500:
                    wait = BACKOFF_BASE ** attempt
                    logger.warning(
                        "Todoist API error %s (attempt %d/%d), retrying in %ds",
                        status, attempt + 1, MAX_RETRIES, wait,
                    )
                    time.sleep(wait)
                    last_exc = e
                else:
                    raise
        raise last_exc  # type: ignore[misc]

    return wrapper


class TodoistClient:
    def __init__(self, api_token: str) -> None:
        self._api = TodoistAPI(api_token)

    @_retry
    def get_tasks_by_label(self, label: str) -> list:
        tasks = []
        for page in self._api.get_tasks(label=label):
            tasks.extend(page)
        return tasks

    @_retry
    def get_task(self, task_id: str):
        return self._api.get_task(task_id)

    @_retry
    def get_task_comments(self, task_id: str) -> list:
        comments = []
        for page in self._api.get_comments(task_id=task_id):
            comments.extend(page)
        return comments

    @_retry
    def add_task_comment(self, task_id: str, content: str):
        return self._api.add_comment(task_id=task_id, content=content)

    @_retry
    def update_task_labels(self, task_id: str, labels: list[str]):
        return self._api.update_task(task_id=task_id, labels=labels)

    @_retry
    def update_task_content(self, task_id: str, content: str):
        return self._api.update_task(task_id=task_id, content=content)

    @_retry
    def add_subtask(self, parent_id: str, content: str):
        return self._api.add_task(content=content, parent_id=parent_id)

    def set_task_label(self, task_id: str, old_label: str | None, new_label: str):
        """Replace old_label with new_label on a task, preserving other labels."""
        task = self.get_task(task_id)
        labels = list(task.labels)
        if old_label and old_label in labels:
            labels.remove(old_label)
        if new_label not in labels:
            labels.append(new_label)
        self.update_task_labels(task_id, labels)
