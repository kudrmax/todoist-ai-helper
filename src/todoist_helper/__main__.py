from __future__ import annotations

import asyncio
import logging
import signal
import sys

from todoist_helper.config import load_config
from todoist_helper.poller import Poller
from todoist_helper.todoist_client import TodoistClient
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

    # Validate Todoist connection
    logger.info("Connecting to Todoist...")
    client = TodoistClient(config.todoist_api_token)
    try:
        client.get_tasks_by_label(config.labels.trigger)
        logger.info("Todoist connection OK")
    except Exception as e:
        logger.error("Failed to connect to Todoist: %s", e)
        sys.exit(1)

    # Create MCP tools server
    mcp_server = create_tools_server(client)

    # Create poller
    poller = Poller(config, client, mcp_server)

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
