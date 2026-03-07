from __future__ import annotations

import asyncio
import logging
from typing import TYPE_CHECKING

from claude_agent_sdk import (
    ClaudeAgentOptions,
    ClaudeSDKClient,
    AssistantMessage,
    ResultMessage,
    SystemMessage,
    UserMessage,
    TextBlock,
    ToolUseBlock,
    ToolResultBlock,
    PermissionResultAllow,
    PermissionResultDeny,
)

from todoist_helper.models import ProcessingState
from todoist_helper.prompts import build_system_prompt

if TYPE_CHECKING:
    from todoist_helper.config import Config

logger = logging.getLogger(__name__)

TOOL_PREFIX = "mcp__todoist__"

ALLOWED_TOOLS = {
    "WebSearch",
    "WebFetch",
    f"{TOOL_PREFIX}update_task_description",
    f"{TOOL_PREFIX}add_task_comment",
    f"{TOOL_PREFIX}get_task_comments",
    f"{TOOL_PREFIX}get_task_details",
    f"{TOOL_PREFIX}signal_completion",
}


async def _can_use_tool(tool_name: str, tool_input: dict, context) -> PermissionResultAllow | PermissionResultDeny:
    if tool_name in ALLOWED_TOOLS:
        logger.info("[Permission] Allowing tool: %s", tool_name)
        return PermissionResultAllow()
    logger.warning("[Permission] Denying tool: %s", tool_name)
    return PermissionResultDeny(reason=f"Tool '{tool_name}' is not in the allowed list")


def _build_options(config: Config, mcp_server) -> ClaudeAgentOptions:
    return ClaudeAgentOptions(
        model=config.claude.model,
        system_prompt=build_system_prompt(config),
        max_turns=config.claude.max_turns,
        mcp_servers={"todoist": mcp_server},
        allowed_tools=list(ALLOWED_TOOLS),
        can_use_tool=_can_use_tool,
    )


def _log_message(message) -> None:
    """Log all message types."""
    if isinstance(message, AssistantMessage):
        for block in message.content:
            if isinstance(block, TextBlock):
                logger.info("[Claude] %s", block.text[:500])
            elif isinstance(block, ToolUseBlock):
                logger.info("[Claude] Tool call: %s(%s)", block.name, block.input)
    elif isinstance(message, UserMessage):
        for block in message.content:
            if isinstance(block, TextBlock):
                logger.info("[User] %s", block.text[:300])
            elif isinstance(block, ToolResultBlock):
                content = block.content
                if isinstance(content, list):
                    content = " ".join(
                        b.get("text", "") if isinstance(b, dict) else str(b)
                        for b in content
                    )
                logger.info("[ToolResult] %s", str(content)[:300])
    elif isinstance(message, SystemMessage):
        logger.info("[System] %s: %s", message.subtype, str(message.data)[:300])
    elif isinstance(message, ResultMessage):
        logger.info(
            "[Result] turns=%d, duration=%dms, cost=$%.4f",
            message.num_turns,
            message.duration_ms,
            message.total_cost_usd or 0,
        )


def _extract_signal(messages: list) -> ProcessingState:
    """Extract the signal_completion status from the agent's tool calls."""
    for msg in reversed(messages):
        if isinstance(msg, AssistantMessage):
            for block in msg.content:
                if isinstance(block, ToolUseBlock) and block.name == f"{TOOL_PREFIX}signal_completion":
                    status = block.input.get("status", "")
                    if status == "done":
                        return ProcessingState.DONE
                    elif status == "waiting_for_reply":
                        return ProcessingState.WAITING
    logger.warning("No signal_completion found in messages, defaulting to DONE")
    return ProcessingState.DONE


async def process_task(task, config: Config, mcp_server) -> ProcessingState:
    """Process a new task with Claude."""
    task_id = task.id
    title = task.content
    description = task.description or ""

    prompt = (
        f"Обработай задачу из Todoist.\n"
        f"Task ID: {task_id}\n"
        f"Название: {title}\n"
        f"Описание: {description}\n"
    )

    logger.info("Processing task %s: %s", task_id, title)
    logger.info("Prompt:\n%s", prompt)

    return await _run_claude(prompt, config, mcp_server, task_id)


async def continue_task(task, comments: list, config: Config, mcp_server) -> ProcessingState:
    """Continue processing a task after user reply in comments."""
    task_id = task.id
    title = task.content
    description = task.description or ""

    comment_history = "\n".join(
        f"- {'[AI] ' if c.content.startswith('[AI]') else ''}{c.content}"
        for c in comments
    )

    prompt = (
        f"Продолжи обработку задачи из Todoist. Пользователь ответил на твой вопрос.\n"
        f"Task ID: {task_id}\n"
        f"Название: {title}\n"
        f"Описание: {description}\n\n"
        f"История комментариев:\n{comment_history}\n"
    )

    logger.info("Continuing task %s: %s", task_id, title)
    logger.info("Prompt:\n%s", prompt)

    return await _run_claude(prompt, config, mcp_server, task_id)


async def _run_claude(prompt: str, config: Config, mcp_server, task_id: str) -> ProcessingState:
    options = _build_options(config, mcp_server)
    messages = []
    timeout = config.claude.message_timeout_seconds

    async with ClaudeSDKClient(options) as client:
        await client.query(prompt)
        response_iter = client.receive_response().__aiter__()
        while True:
            try:
                message = await asyncio.wait_for(response_iter.__anext__(), timeout=timeout)
            except StopAsyncIteration:
                break
            except asyncio.TimeoutError:
                logger.error(
                    "Timeout (%ds) waiting for next message from Claude for task %s",
                    timeout, task_id,
                )
                break
            messages.append(message)
            _log_message(message)

    if not messages:
        logger.warning("No messages received from Claude for task %s", task_id)

    return _extract_signal(messages)
