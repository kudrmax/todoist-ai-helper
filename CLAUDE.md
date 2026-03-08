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
.venv/bin/python3 -c "from todoist_helper.services.task_processor import TaskProcessor"
```

No test suite exists yet.

## Architecture

Layered architecture with clear separation of concerns:

```
src/todoist_helper/
├── __main__.py              # Entry point — wires dependencies
├── config.py                # Configuration (split by concern)
├── models.py                # Domain models
├── prompts.py               # System prompt builder
├── tools.py                 # MCP tools for Claude
├── clients/                 # Layer 1: External dependency wrappers
│   ├── todoist_client.py    # Todoist API wrapper (retry/backoff)
│   └── claude_client.py     # Claude Agent SDK wrapper (timeout/logging/permissions)
└── services/                # Layer 2: Business logic
    ├── task_processor.py    # Task processing orchestration
    └── poller.py            # Polling loop & state machine
```

**Data flow:** Todoist API ←polling→ Poller → TaskProcessor → ClaudeClient (with MCP tools) → updates task via TodoistClient.

**State machine** — task state is tracked entirely via Todoist labels:
```
@ai → @ai-processing → @ai-done
                     → @ai-waiting → (user replies in comment) → @ai-processing → ...
                     → @ai-error
```

**Modifier label:** `@rename` — работает только в связке с `@ai`. Если у задачи оба тега, Claude дополнительно переименовывает задачу по критериям Дорофеева (сохраняя старое название в комментарии) и при необходимости создаёт подзадачи. Тег `@rename` снимается при завершении (DONE/ERROR), но сохраняется при WAITING.

**Layers:**

- **`clients/`** — thin wrappers around external SDKs. `TodoistClient` adds retry/backoff over `todoist-api-python`. `ClaudeClient` wraps `ClaudeSDKClient` with timeout handling, message logging, and permission callback factory.
- **`services/`** — business logic. `TaskProcessor` builds prompts, manages tool permissions (from config), runs Claude, extracts signals. `Poller` runs the async polling loop, manages label transitions, handles timeouts.
- **`tools.py`** — 7 MCP tools exposed to Claude via `@tool` + `create_sdk_mcp_server`
- **`prompts.py`** — builds Russian system prompt using config values
- **`config.py`** — loads `.env` (secrets) + `config.yaml` (behavior) into typed dataclasses

## Runtime Behavior (KEEP UP TO DATE — update this section when changing polling/processing logic)

### Polling Model

Очереди нет. Poller — простой цикл опроса:

1. Каждые `interval_seconds` запрашивает задачи из Todoist API
2. Задачи с `@ai` обрабатываются **последовательно** (`for task in trigger_tasks` → `await process_task`)
3. Каждый вызов `process_task` блокирующий — следующая задача ждёт завершения текущей

Состояние задач: лейблы в Todoist + in-memory словарь `_task_contexts` (не персистентный).

### Crash / Restart

- **`@ai`** — подхватится заново, обработается повторно
- **`@ai-processing`** — **зависнет навсегда**. `_handle_stale_processing` не сработает без `_task_contexts` в памяти (нет `processing_started_at`). Требует ручного вмешательства (сменить лейбл на `@ai` или `@ai-error`)
- **`@ai-waiting`** — продолжит корректно работать после рестарта
- **`@ai-done` / `@ai-error`** — уже завершены, ничего не произойдёт

### Edit During Processing

- `task.content` и `task.description` передаются в промпт один раз при вызове `process_task`. Изменения в Todoist **не подтянутся** в текущий запуск.
- Claude может увидеть свежие данные, если обращается к Todoist через MCP-тулы (например, `get_task_comments`).
- Удаление лейбла `@ai-processing` во время обработки не остановит процесс — `_apply_result` попытается сменить лейбл, что может привести к некорректному состоянию.

## Configuration

- `.env` — `TODOIST_API_TOKEN` (required)
- `config.yaml` — split into sections:
  - `polling` — intervals, processing timeout
  - `labels` — Todoist label names for state machine
  - `claude` — model, max_turns, message timeout
  - `tools` — allowed built-in tools, todoist tool names, tool prefix
  - `output` — AI comment prefix, results header, language
  - `marketplaces` — marketplace names and search URL templates
