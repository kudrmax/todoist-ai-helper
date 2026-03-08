from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from claude_agent_sdk import tool, create_sdk_mcp_server

if TYPE_CHECKING:
    from todoist_helper.clients.todoist_client import TodoistClient

logger = logging.getLogger(__name__)


def create_tools_server(client: TodoistClient):
    """Create an in-process MCP server with Todoist tools."""

    @tool(
        "add_task_comment",
        "Add a comment to a Todoist task. Use prefix [AI] for ALL your comments — both questions and results. "
        "This is the ONLY way to communicate with the user. Never modify task description.",
        {"task_id": str, "content": str},
    )
    async def add_task_comment(args: dict) -> dict:
        task_id = args["task_id"]
        content = args["content"]
        logger.info("Adding comment to task %s", task_id)
        comment = client.add_task_comment(task_id, content)
        return {"content": [{"type": "text", "text": f"Comment added (id: {comment.id})."}]}

    @tool(
        "get_task_comments",
        "Get all comments on a Todoist task. Use this to read conversation history and user replies.",
        {"task_id": str},
    )
    async def get_task_comments(args: dict) -> dict:
        task_id = args["task_id"]
        comments = client.get_task_comments(task_id)
        if not comments:
            return {"content": [{"type": "text", "text": "No comments found."}]}
        lines = []
        for c in comments:
            try:
                content = c.content if isinstance(c.content, str) else str(c.content)
                lines.append(f"[{c.id}] {c.posted_at}: {content}")
            except Exception:
                lines.append("[?] (unreadable comment)")
        return {"content": [{"type": "text", "text": "\n".join(lines)}]}

    @tool(
        "get_task_details",
        "Get full details of a Todoist task including title, description, labels, priority, and due date.",
        {"task_id": str},
    )
    async def get_task_details(args: dict) -> dict:
        task_id = args["task_id"]
        task = client.get_task(task_id)
        info = (
            f"Title: {task.content}\n"
            f"Description: {task.description or '(empty)'}\n"
            f"Labels: {', '.join(task.labels)}\n"
            f"Priority: {task.priority}\n"
            f"Due: {task.due.string if task.due else '(none)'}"
        )
        return {"content": [{"type": "text", "text": info}]}

    @tool(
        "web_fetch",
        "Fetch a web page and return its text content. Timeout is 15 seconds — "
        "if the page doesn't load in time, use WebSearch instead.",
        {"url": str},
    )
    async def web_fetch(args: dict) -> dict:
        import asyncio
        import re
        import urllib.request

        url = args["url"]
        timeout = 15

        def _fetch():
            req = urllib.request.Request(
                url,
                headers={"User-Agent": "Mozilla/5.0 (compatible; TodoistHelper/1.0)"},
            )
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return resp.read().decode("utf-8", errors="replace")

        try:
            html = await asyncio.to_thread(_fetch)
            text = re.sub(r"<script[^>]*>.*?</script>", "", html, flags=re.DOTALL)
            text = re.sub(r"<style[^>]*>.*?</style>", "", text, flags=re.DOTALL)
            text = re.sub(r"<[^>]+>", " ", text)
            text = re.sub(r"\s+", " ", text).strip()
            if len(text) > 10000:
                text = text[:10000] + "... (truncated)"
            return {"content": [{"type": "text", "text": text}]}
        except Exception as e:
            return {"content": [{"type": "text", "text": f"Error fetching {url}: {e}. Try WebSearch instead."}]}

    @tool(
        "update_task_content",
        "Rename a Todoist task by updating its title/content. "
        "IMPORTANT: Before renaming, ALWAYS save the old task name in a comment using add_task_comment. "
        "Only use this tool when the task has the @rename label.",
        {"task_id": str, "new_content": str},
    )
    async def update_task_content(args: dict) -> dict:
        task_id = args["task_id"]
        new_content = args["new_content"]
        logger.info("Renaming task %s to: %s", task_id, new_content)
        client.update_task_content(task_id, new_content)
        return {"content": [{"type": "text", "text": f"Task renamed to: {new_content}"}]}

    @tool(
        "create_subtask",
        "Create a subtask under a Todoist task. Use this for task decomposition "
        "when the parent task is too large (>30 min) and needs to be broken into concrete steps.",
        {"parent_id": str, "content": str},
    )
    async def create_subtask(args: dict) -> dict:
        parent_id = args["parent_id"]
        content = args["content"]
        logger.info("Creating subtask under %s: %s", parent_id, content)
        subtask = client.add_subtask(parent_id, content)
        return {"content": [{"type": "text", "text": f"Subtask created (id: {subtask.id}): {content}"}]}

    @tool(
        "signal_completion",
        "Signal that task processing is complete. Status must be 'done' or 'waiting_for_reply'. "
        "Call this EXACTLY ONCE at the end of processing.",
        {"task_id": str, "status": str},
    )
    async def signal_completion(args: dict) -> dict:
        task_id = args["task_id"]
        status = args["status"]
        if status not in ("done", "waiting_for_reply"):
            return {"content": [{"type": "text", "text": f"Invalid status: {status}. Use 'done' or 'waiting_for_reply'."}]}
        logger.info("Task %s signalled: %s", task_id, status)
        return {"content": [{"type": "text", "text": f"Completion signal received: {status}"}]}

    server = create_sdk_mcp_server(
        name="todoist-tools",
        version="1.0.0",
        tools=[
            add_task_comment,
            get_task_comments,
            get_task_details,
            web_fetch,
            update_task_content,
            create_subtask,
            signal_completion,
        ],
    )

    return server
