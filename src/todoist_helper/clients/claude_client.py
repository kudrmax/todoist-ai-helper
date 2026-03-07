from __future__ import annotations

import asyncio
import logging
from typing import Any, Callable, TYPE_CHECKING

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

if TYPE_CHECKING:
    from todoist_helper.config import ClaudeConfig

logger = logging.getLogger(__name__)


class ClaudeClient:
    """Wrapper around Claude Agent SDK with timeout and logging."""

    def __init__(self, config: ClaudeConfig) -> None:
        self._config = config

    async def run(
        self,
        prompt: str,
        system_prompt: str,
        mcp_servers: dict[str, Any],
        allowed_tools: list[str],
        can_use_tool: Callable | None = None,
    ) -> list[Any]:
        """Run Claude agent with given prompt and return collected messages."""
        options = ClaudeAgentOptions(
            model=self._config.model,
            system_prompt=system_prompt,
            max_turns=self._config.max_turns,
            mcp_servers=mcp_servers,
            allowed_tools=allowed_tools,
            can_use_tool=can_use_tool,
        )

        messages: list[Any] = []
        timeout = self._config.message_timeout_seconds

        async with ClaudeSDKClient(options) as client:
            await client.query(prompt)
            response_iter = client.receive_response().__aiter__()
            while True:
                try:
                    message = await asyncio.wait_for(
                        response_iter.__anext__(), timeout=timeout
                    )
                except StopAsyncIteration:
                    break
                except asyncio.TimeoutError:
                    logger.error(
                        "Timeout (%ds) waiting for Claude response", timeout
                    )
                    break
                messages.append(message)
                self._log_message(message)

        return messages

    @staticmethod
    def create_permission_callback(allowed_tools: set[str]) -> Callable:
        """Create a tool permission callback for the given allowed tools set."""

        async def can_use_tool(
            tool_name: str, tool_input: dict, context: Any
        ) -> PermissionResultAllow | PermissionResultDeny:
            if tool_name in allowed_tools:
                logger.info("[Permission] Allowing tool: %s", tool_name)
                return PermissionResultAllow()
            logger.warning("[Permission] Denying tool: %s", tool_name)
            return PermissionResultDeny(
                reason=f"Tool '{tool_name}' is not in the allowed list"
            )

        return can_use_tool

    @staticmethod
    def _log_message(message: Any) -> None:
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
