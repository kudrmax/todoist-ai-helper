from __future__ import annotations

import asyncio
import logging
import signal
import sys

from todoist_helper.clients.claude_client import ClaudeClient
from todoist_helper.clients.todoist_client import TodoistClient
from todoist_helper.config import load_config
from todoist_helper.services.poller import Poller
from todoist_helper.services.task_processor import TaskProcessor
from todoist_helper.tools import create_tools_server


def main() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )
    logger = logging.getLogger("todoist_helper")

    logger.info("Loading configuration...")
    config = load_config()

    # Clients
    todoist_client = TodoistClient(config.todoist_api_token)
    claude_client = ClaudeClient(config.claude)

    # Validate Todoist connection
    logger.info("Connecting to Todoist...")
    try:
        todoist_client.get_tasks_by_label(config.labels.trigger)
        logger.info("Todoist connection OK")
    except Exception as e:
        logger.error("Failed to connect to Todoist: %s", e)
        sys.exit(1)

    # MCP tools server
    mcp_server = create_tools_server(todoist_client)

    # Services
    processor = TaskProcessor(claude_client, config, mcp_server)
    poller = Poller(config, todoist_client, processor)

    # Run
    logger.info("Starting todoist-helper...")

    async def _run():
        loop = asyncio.get_running_loop()
        for sig in (signal.SIGINT, signal.SIGTERM):
            loop.add_signal_handler(sig, poller.stop)
        await poller.run()

    try:
        asyncio.run(_run())
    finally:
        logger.info("Goodbye!")


if __name__ == "__main__":
    main()
