from __future__ import annotations

import asyncio
import logging
import time

from todoist_helper.config import Config
from todoist_helper.models import ProcessingState, TaskContext
from todoist_helper.processor import continue_task, process_task
from todoist_helper.todoist_client import TodoistClient

logger = logging.getLogger(__name__)

PROCESSING_TIMEOUT_SECONDS = 15 * 60  # 15 minutes
AI_COMMENT_PREFIX = "[AI]"


class Poller:
    def __init__(self, config: Config, client: TodoistClient, mcp_server) -> None:
        self._config = config
        self._client = client
        self._mcp_server = mcp_server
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

        # Fetch tasks with any of the relevant labels
        trigger_tasks = self._fetch_tasks(labels.trigger)
        waiting_tasks = self._fetch_tasks(labels.waiting)
        processing_tasks = self._fetch_tasks(labels.processing)

        # Handle new tasks
        for task in trigger_tasks:
            await self._handle_new_task(task)

        # Handle tasks waiting for user reply
        for task in waiting_tasks:
            await self._handle_waiting_task(task)

        # Handle stale processing tasks (timeout)
        for task in processing_tasks:
            self._handle_stale_processing(task)

    def _fetch_tasks(self, label: str) -> list:
        try:
            return self._client.get_tasks_by_label(label)
        except Exception:
            logger.exception("Failed to fetch tasks with label '%s'", label)
            return []

    async def _handle_new_task(self, task) -> None:
        labels = self._config.labels
        task_id = task.id
        logger.info("New task found: %s (%s)", task.content, task_id)

        # Transition: trigger -> processing
        try:
            self._client.set_task_label(task_id, labels.trigger, labels.processing)
        except Exception:
            logger.exception("Failed to update label for task %s", task_id)
            return

        ctx = TaskContext(task_id=task_id, state=ProcessingState.PROCESSING, processing_started_at=time.time())
        self._task_contexts[task_id] = ctx

        try:
            result = await process_task(task, self._config, self._mcp_server)
            self._apply_result(task_id, result)
        except Exception:
            logger.exception("Error processing task %s", task_id)
            self._set_error(task_id, "Internal processing error")

    async def _handle_waiting_task(self, task) -> None:
        labels = self._config.labels
        task_id = task.id

        try:
            comments = self._client.get_task_comments(task_id)
        except Exception:
            logger.exception("Failed to fetch comments for task %s", task_id)
            return

        # Find the last AI comment
        last_ai_idx = -1
        for i, c in enumerate(comments):
            if c.content.startswith(AI_COMMENT_PREFIX):
                last_ai_idx = i

        # Check if there are user comments after the last AI comment
        if last_ai_idx == -1:
            return

        user_replied = any(
            not c.content.startswith(AI_COMMENT_PREFIX)
            for c in comments[last_ai_idx + 1:]
        )

        if not user_replied:
            return

        logger.info("User replied to task %s, continuing processing", task_id)

        # Transition: waiting -> processing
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
            result = await continue_task(task, comments, self._config, self._mcp_server)
            self._apply_result(task_id, result)
        except Exception:
            logger.exception("Error continuing task %s", task_id)
            self._set_error(task_id, "Internal processing error during continuation")

    def _handle_stale_processing(self, task) -> None:
        task_id = task.id
        ctx = self._task_contexts.get(task_id)
        if ctx and ctx.processing_started_at:
            elapsed = time.time() - ctx.processing_started_at
            if elapsed > PROCESSING_TIMEOUT_SECONDS:
                logger.warning("Task %s timed out after %.0fs", task_id, elapsed)
                self._set_error(task_id, "Processing timed out")

    def _apply_result(self, task_id: str, result: ProcessingState) -> None:
        labels = self._config.labels
        ctx = self._task_contexts.get(task_id, TaskContext(task_id=task_id))

        if result == ProcessingState.DONE:
            self._client.set_task_label(task_id, labels.processing, labels.done)
            ctx.state = ProcessingState.DONE
            logger.info("Task %s completed", task_id)
        elif result == ProcessingState.WAITING:
            self._client.set_task_label(task_id, labels.processing, labels.waiting)
            ctx.state = ProcessingState.WAITING
            logger.info("Task %s waiting for user reply", task_id)
        else:
            self._client.set_task_label(task_id, labels.processing, labels.done)
            ctx.state = ProcessingState.DONE

        ctx.processing_started_at = None
        self._task_contexts[task_id] = ctx

    def _set_error(self, task_id: str, message: str) -> None:
        labels = self._config.labels
        try:
            self._client.add_task_comment(task_id, f"{AI_COMMENT_PREFIX} Error: {message}")
            self._client.set_task_label(task_id, labels.processing, labels.error)
        except Exception:
            logger.exception("Failed to set error state for task %s", task_id)

        ctx = self._task_contexts.get(task_id, TaskContext(task_id=task_id))
        ctx.state = ProcessingState.ERROR
        ctx.processing_started_at = None
        self._task_contexts[task_id] = ctx
