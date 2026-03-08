from __future__ import annotations

import logging
from typing import Any, TYPE_CHECKING

from claude_agent_sdk import AssistantMessage, ToolUseBlock

from todoist_helper.clients.claude_client import ClaudeClient
from todoist_helper.models import ProcessingState
from todoist_helper.prompts import build_system_prompt

if TYPE_CHECKING:
    from todoist_helper.config import Config

logger = logging.getLogger(__name__)


def _safe_comment_content(comment: object) -> str:
    """Safely extract comment content as a string."""
    try:
        content = comment.content
        return content if isinstance(content, str) else str(content)
    except Exception:
        return ""


class TaskProcessor:
    """Processes Todoist tasks using Claude."""

    def __init__(self, claude_client: ClaudeClient, config: Config, mcp_server: Any) -> None:
        self._claude = claude_client
        self._config = config
        self._mcp_server = mcp_server
        self._system_prompt = build_system_prompt(config)
        self._allowed_tools = self._build_allowed_tools()
        self._can_use_tool = ClaudeClient.create_permission_callback(
            set(self._allowed_tools)
        )

    def _build_allowed_tools(self) -> list[str]:
        tools_cfg = self._config.tools
        result = list(tools_cfg.allowed_builtin)
        for name in tools_cfg.todoist_tools:
            result.append(f"{tools_cfg.tool_prefix}{name}")
        return result

    async def process_task(self, task: Any, rename: bool = False) -> ProcessingState:
        """Process a new task."""
        prompt = (
            f"Обработай задачу из Todoist.\n"
            f"Task ID: {task.id}\n"
            f"Название: {task.content}\n"
            f"Описание: {task.description or ''}\n"
        )
        if rename:
            prompt += "\n" + self._build_rename_instruction(task.content)
        logger.info("Processing task %s: %s (rename=%s)", task.id, task.content, rename)
        return await self._run(prompt, task.id)

    async def continue_task(self, task: Any, comments: list, rename: bool = False) -> ProcessingState:
        """Continue processing a task after user reply."""
        prefix = self._config.output.ai_comment_prefix
        comment_history = "\n".join(
            f"- {prefix + ' ' if _safe_comment_content(c).startswith(prefix) else ''}{_safe_comment_content(c)}"
            for c in comments
        )

        prompt = (
            f"Продолжи обработку задачи из Todoist. Пользователь ответил на твой вопрос.\n"
            f"Task ID: {task.id}\n"
            f"Название: {task.content}\n"
            f"Описание: {task.description or ''}\n\n"
            f"История комментариев:\n{comment_history}\n"
        )
        if rename:
            prompt += "\n" + self._build_rename_instruction(task.content)
        logger.info("Continuing task %s: %s (rename=%s)", task.id, task.content, rename)
        return await self._run(prompt, task.id)

    def _build_rename_instruction(self, current_name: str) -> str:
        template = self._config.prompt.rename.instruction
        return template.replace("{old_name}", current_name)

    async def _run(self, prompt: str, task_id: str) -> ProcessingState:
        logger.info("Prompt:\n%s", prompt)

        messages = await self._claude.run(
            prompt=prompt,
            system_prompt=self._system_prompt,
            mcp_servers={"todoist": self._mcp_server},
            allowed_tools=self._allowed_tools,
            can_use_tool=self._can_use_tool,
        )

        if not messages:
            logger.warning("No messages received from Claude for task %s", task_id)

        return self._extract_signal(messages)

    def _extract_signal(self, messages: list) -> ProcessingState:
        signal_tool = f"{self._config.tools.tool_prefix}signal_completion"
        for msg in reversed(messages):
            if isinstance(msg, AssistantMessage):
                for block in msg.content:
                    if isinstance(block, ToolUseBlock) and block.name == signal_tool:
                        status = block.input.get("status", "")
                        if status == "done":
                            return ProcessingState.DONE
                        elif status == "waiting_for_reply":
                            return ProcessingState.WAITING
        logger.warning("No signal_completion found, defaulting to ERROR")
        return ProcessingState.ERROR
