# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

Background service that monitors Todoist tasks labeled `@ai` and preprocesses them using Claude Agent SDK — searches products on marketplaces, drafts messages, researches topics. Communicates with the user via Todoist comments (prefixed `[AI]`). All output in Russian.

## Commands

```bash
# Setup
python3 -m venv .venv && source .venv/bin/activate && pip install -e .

# Run (requires .env with TODOIST_API_TOKEN)
python -m todoist_helper

# Quick import check
.venv/bin/python3 -c "from todoist_helper.processor import process_task"
```

No test suite exists yet.

## Architecture

**Data flow:** Todoist API ←polling→ Poller → Claude Agent SDK (with MCP tools + WebSearch/WebFetch) → updates task description/comments via Todoist API.

**State machine** — task state is tracked entirely via Todoist labels:
```
@ai → @ai-processing → @ai-done
                     → @ai-waiting → (user replies in comment) → @ai-processing → ...
                     → @ai-error
```

**Key modules:**

- `__main__.py` — entry point, wires config → TodoistClient → MCP server → Poller, sets up signal handlers
- `poller.py` — async polling loop with interruptible sleep; fetches tasks by label, dispatches to processor, manages label transitions
- `processor.py` — builds `ClaudeAgentOptions` with system prompt and MCP server, runs `ClaudeSDKClient` in streaming mode. Uses `can_use_tool` callback for per-tool permission control (no `bypassPermissions`)
- `tools.py` — 5 MCP tools exposed to Claude via `@tool` + `create_sdk_mcp_server`. TodoistClient is captured via closure
- `prompts.py` — builds Russian system prompt with task-type rules and marketplace list from config
- `todoist_client.py` — sync wrapper over `todoist-api-python` with retry/backoff for 429/5xx
- `config.py` — loads `.env` (secrets) + `config.yaml` (behavior) into dataclasses

**Tool permission model:** `ALLOWED_TOOLS` set in `processor.py` defines exactly which tools Claude can use. The `_can_use_tool` async callback grants/denies each tool call. Currently allowed: WebSearch, WebFetch, and 5 `mcp__todoist__*` tools.

**Claude comments identification:** API comments go under the token owner's name. AI comments are distinguished by `[AI]` prefix in content.

## Configuration

- `.env` — `TODOIST_API_TOKEN` (required)
- `config.yaml` — polling intervals, label names, Claude model, max_turns, marketplace URLs
