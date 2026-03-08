from __future__ import annotations

import os
import sys
from dataclasses import dataclass, field
from pathlib import Path

import yaml
from dotenv import load_dotenv


@dataclass
class PollingConfig:
    interval_seconds: int = 10
    error_retry_seconds: int = 60
    processing_timeout_seconds: int = 900


@dataclass
class LabelsConfig:
    trigger: str = "ai"
    processing: str = "ai-processing"
    waiting: str = "ai-waiting"
    done: str = "ai-done"
    error: str = "ai-error"
    rename: str = "rename"


@dataclass
class ClaudeConfig:
    model: str = "claude-sonnet-4-6"
    max_turns: int = 25
    message_timeout_seconds: int = 120


@dataclass
class ToolsConfig:
    allowed_builtin: list[str] = field(default_factory=lambda: ["WebSearch"])
    todoist_tools: list[str] = field(default_factory=lambda: [
        "add_task_comment",
        "get_task_comments",
        "get_task_details",
        "signal_completion",
        "web_fetch",
    ])
    tool_prefix: str = "mcp__todoist__"


@dataclass
class OutputConfig:
    ai_comment_prefix: str = "[AI]"
    results_header: str = "## Результаты AI-обработки"
    language: str = "ru"


@dataclass
class TaskTypeConfig:
    name: str
    instructions: str
    keywords: list[str] = field(default_factory=list)
    template: str = ""


@dataclass
class RenameConfig:
    instruction: str = ""


@dataclass
class PromptConfig:
    role: str = "Ты — AI-ассистент для предобработки задач в Todoist."
    response_format: list[str] = field(default_factory=list)
    task_types: list[TaskTypeConfig] = field(default_factory=list)
    error_handling: str = ""
    constraints: list[str] = field(default_factory=list)
    rename: RenameConfig = field(default_factory=RenameConfig)


@dataclass
class Marketplace:
    name: str
    search_url: str


@dataclass
class Config:
    todoist_api_token: str
    polling: PollingConfig = field(default_factory=PollingConfig)
    labels: LabelsConfig = field(default_factory=LabelsConfig)
    claude: ClaudeConfig = field(default_factory=ClaudeConfig)
    tools: ToolsConfig = field(default_factory=ToolsConfig)
    output: OutputConfig = field(default_factory=OutputConfig)
    prompt: PromptConfig = field(default_factory=PromptConfig)
    marketplaces: list[Marketplace] = field(default_factory=list)


def load_config(config_path: str | Path | None = None) -> Config:
    load_dotenv()

    token = os.getenv("TODOIST_API_TOKEN")
    if not token:
        print("TODOIST_API_TOKEN not set in environment or .env file", file=sys.stderr)
        sys.exit(1)

    if config_path is None:
        config_path = Path("config.yaml")

    raw: dict = {}
    config_file = Path(config_path)
    if config_file.exists():
        with open(config_file) as f:
            raw = yaml.safe_load(f) or {}

    polling_raw = raw.get("polling", {})
    polling = PollingConfig(
        interval_seconds=polling_raw.get("interval_seconds", 10),
        error_retry_seconds=polling_raw.get("error_retry_seconds", 60),
        processing_timeout_seconds=polling_raw.get("processing_timeout_seconds", 900),
    )

    labels_raw = raw.get("labels", {})
    labels = LabelsConfig(
        trigger=labels_raw.get("trigger", "ai"),
        processing=labels_raw.get("processing", "ai-processing"),
        waiting=labels_raw.get("waiting", "ai-waiting"),
        done=labels_raw.get("done", "ai-done"),
        error=labels_raw.get("error", "ai-error"),
        rename=labels_raw.get("rename", "rename"),
    )

    claude_raw = raw.get("claude", {})
    claude = ClaudeConfig(
        model=claude_raw.get("model", "claude-sonnet-4-6"),
        max_turns=claude_raw.get("max_turns", 25),
        message_timeout_seconds=claude_raw.get("message_timeout_seconds", 120),
    )

    tools_raw = raw.get("tools", {})
    tools = ToolsConfig(
        allowed_builtin=tools_raw.get("allowed_builtin", ["WebSearch"]),
        todoist_tools=tools_raw.get("todoist_tools", [
            "add_task_comment",
            "get_task_comments",
            "get_task_details",
            "signal_completion",
            "web_fetch",
        ]),
        tool_prefix=tools_raw.get("tool_prefix", "mcp__todoist__"),
    )

    output_raw = raw.get("output", {})
    output = OutputConfig(
        ai_comment_prefix=output_raw.get("ai_comment_prefix", "[AI]"),
        results_header=output_raw.get("results_header", "## Результаты AI-обработки"),
        language=output_raw.get("language", "ru"),
    )

    prompt_raw = raw.get("prompt", {})
    rename_raw = prompt_raw.get("rename", {})
    rename_config = RenameConfig(
        instruction=rename_raw.get("instruction", ""),
    )

    prompt = PromptConfig(
        role=prompt_raw.get("role", "Ты — AI-ассистент для предобработки задач в Todoist."),
        response_format=prompt_raw.get("response_format", []),
        task_types=[
            TaskTypeConfig(
                name=t["name"],
                instructions=t.get("instructions", ""),
                keywords=t.get("keywords", []),
                template=t.get("template", ""),
            )
            for t in prompt_raw.get("task_types", [])
        ],
        error_handling=prompt_raw.get("error_handling", ""),
        constraints=prompt_raw.get("constraints", []),
        rename=rename_config,
    )

    marketplaces = [
        Marketplace(name=m["name"], search_url=m["search_url"])
        for m in raw.get("marketplaces", [])
    ]

    return Config(
        todoist_api_token=token,
        polling=polling,
        labels=labels,
        claude=claude,
        tools=tools,
        output=output,
        prompt=prompt,
        marketplaces=marketplaces,
    )
