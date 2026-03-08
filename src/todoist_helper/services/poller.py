from __future__ import annotations

import asyncio
import logging
import time
from typing import TYPE_CHECKING

from todoist_helper.models import ProcessingState, TaskContext

if TYPE_CHECKING:
    from todoist_helper.clients.todoist_client import TodoistClient
    from todoist_helper.config import Config
    from todoist_helper.services.task_processor import TaskProcessor

logger = logging.getLogger(__name__)


def _safe_comment_content(comment: object) -> str:
    """Safely extract comment content as a string."""
    try:
        content = comment.content
        return content if isinstance(content, str) else str(content)
    except Exception:
        return ""


class Poller:
    def __init__(self, config: Config, client: TodoistClient, processor: TaskProcessor) -> None:
        self._config = config
        self._client = client
        self._processor = processor
        self._task_contexts: dict[str, TaskContext] = {}
        self._running = False

    def stop(self) -> None:
        self._running = False
        self._stop_event.set()

    async def run(self) -> None:
        self._running = True
        self._stop_event = asyncio.Event()
        labels = self._config.labels
        logger.info("Poller started, watching for label '%s'", labels.trigger)

        while self._running:
            try:
                await self._poll_cycle()
            except Exception:
                logger.exception("Error during poll cycle")
                await self._interruptible_sleep(self._config.polling.error_retry_seconds)
                continue

            await self._interruptible_sleep(self._config.polling.interval_seconds)

        logger.info("Poller stopped")

    async def _interruptible_sleep(self, seconds: float) -> None:
        try:
            await asyncio.wait_for(self._stop_event.wait(), timeout=seconds)
        except asyncio.TimeoutError:
            pass

    async def _poll_cycle(self) -> None:
        labels = self._config.labels

        trigger_tasks = self._fetch_tasks(labels.trigger)
        waiting_tasks = self._fetch_tasks(labels.waiting)
        processing_tasks = self._fetch_tasks(labels.processing)

        for task in trigger_tasks:
            try:
                await self._handle_new_task(task)
            except Exception:
                logger.exception("Unhandled error processing new task %s", task.id)
                self._set_error(task.id, "Unexpected error", current_label=labels.trigger)

        for task in waiting_tasks:
            try:
                await self._handle_waiting_task(task)
            except Exception:
                logger.exception("Unhandled error processing waiting task %s", task.id)
                self._set_error(task.id, "Unexpected error", current_label=labels.waiting)

        for task in processing_tasks:
            try:
                self._handle_stale_processing(task)
            except Exception:
                logger.exception("Unhandled error checking stale task %s", task.id)
                self._set_error(task.id, "Unexpected error", current_label=labels.processing)

    def _fetch_tasks(self, label: str) -> list:
        try:
            return self._client.get_tasks_by_label(label)
        except Exception:
            logger.exception("Failed to fetch tasks with label '%s'", label)
            return []

    async def _handle_new_task(self, task) -> None:
        labels = self._config.labels
        task_id = task.id
        rename = labels.rename in task.labels
        logger.info("New task found: %s (%s) rename=%s", task.content, task_id, rename)

        try:
            self._client.set_task_label(task_id, labels.trigger, labels.processing)
        except Exception:
            logger.exception("Failed to update label for task %s", task_id)
            return

        ctx = TaskContext(task_id=task_id, state=ProcessingState.PROCESSING, processing_started_at=time.time())
        self._task_contexts[task_id] = ctx

        try:
            result = await self._processor.process_task(task, rename=rename)
            self._apply_result(task_id, result)
        except Exception:
            logger.exception("Error processing task %s", task_id)
            self._set_error(task_id, "Internal processing error")

    async def _handle_waiting_task(self, task) -> None:
        labels = self._config.labels
        task_id = task.id
        rename = labels.rename in task.labels
        ai_prefix = self._config.output.ai_comment_prefix

        try:
            comments = self._client.get_task_comments(task_id)
        except Exception:
            logger.exception("Failed to fetch comments for task %s", task_id)
            return

        last_ai_idx = -1
        for i, c in enumerate(comments):
            if _safe_comment_content(c).startswith(ai_prefix):
                last_ai_idx = i

        if last_ai_idx == -1:
            return

        user_replied = any(
            not _safe_comment_content(c).startswith(ai_prefix)
            for c in comments[last_ai_idx + 1:]
        )

        if not user_replied:
            return

        logger.info("User replied to task %s, continuing processing", task_id)

        try:
            self._client.set_task_label(task_id, labels.waiting, labels.processing)
        except Exception:
            logger.exception("Failed to update label for task %s", task_id)
            return

        ctx = self._task_contexts.get(task_id, TaskContext(task_id=task_id))
        ctx.state = ProcessingState.PROCESSING
        ctx.processing_started_at = time.time()
        self._task_contexts[task_id] = ctx

        try:
            result = await self._processor.continue_task(task, comments, rename=rename)
            self._apply_result(task_id, result)
        except Exception:
            logger.exception("Error continuing task %s", task_id)
            self._set_error(task_id, "Internal processing error during continuation")

    def _handle_stale_processing(self, task) -> None:
        task_id = task.id
        ctx = self._task_contexts.get(task_id)
        if ctx and ctx.processing_started_at:
            elapsed = time.time() - ctx.processing_started_at
            timeout = self._config.polling.processing_timeout_seconds
            if elapsed > timeout:
                logger.warning("Task %s timed out after %.0fs", task_id, elapsed)
                self._set_error(task_id, "Processing timed out")

    def _apply_result(self, task_id: str, result: ProcessingState) -> None:
        labels = self._config.labels
        ctx = self._task_contexts.get(task_id, TaskContext(task_id=task_id))

        if result == ProcessingState.DONE:
            self._client.set_task_label(task_id, labels.processing, labels.done)
            self._remove_rename_label(task_id)
            ctx.state = ProcessingState.DONE
            logger.info("Task %s completed", task_id)
        elif result == ProcessingState.WAITING:
            self._client.set_task_label(task_id, labels.processing, labels.waiting)
            ctx.state = ProcessingState.WAITING
            logger.info("Task %s waiting for user reply", task_id)
        else:
            self._client.set_task_label(task_id, labels.processing, labels.done)
            self._remove_rename_label(task_id)
            ctx.state = ProcessingState.DONE

        ctx.processing_started_at = None
        self._task_contexts[task_id] = ctx

    def _remove_rename_label(self, task_id: str) -> None:
        rename_label = self._config.labels.rename
        try:
            task = self._client.get_task(task_id)
            if rename_label in task.labels:
                new_labels = [l for l in task.labels if l != rename_label]
                self._client.update_task_labels(task_id, new_labels)
        except Exception:
            logger.exception("Failed to remove rename label from task %s", task_id)

    def _set_error(self, task_id: str, message: str, current_label: str | None = None) -> None:
        labels = self._config.labels
        ai_prefix = self._config.output.ai_comment_prefix
        from_label = current_label or labels.processing
        try:
            self._client.add_task_comment(task_id, f"{ai_prefix} Error: {message}")
            self._client.set_task_label(task_id, from_label, labels.error)
            self._remove_rename_label(task_id)
        except Exception:
            logger.exception("Failed to set error state for task %s", task_id)

        ctx = self._task_contexts.get(task_id, TaskContext(task_id=task_id))
        ctx.state = ProcessingState.ERROR
        ctx.processing_started_at = None
        self._task_contexts[task_id] = ctx
