from __future__ import annotations

from typing import TYPE_CHECKING

from todoist_helper.prompt_config import (
    ROLE,
    TASK_TYPES,
    ERROR_HANDLING,
    CONSTRAINTS,
)

if TYPE_CHECKING:
    from todoist_helper.config import Config


def build_system_prompt(config: Config) -> str:
    ai_prefix = config.output.ai_comment_prefix
    results_header = config.output.results_header

    # Типы задач
    task_type_sections = []
    for tt in TASK_TYPES:
        if tt.keywords:
            header = f"### {tt.name} (ключевые слова: {', '.join(tt.keywords)})"
        else:
            header = f"### {tt.name}"
        task_type_sections.append(f"{header}\n{tt.instructions}")
    task_types_block = "\n\n".join(task_type_sections)

    # Маркетплейсы
    marketplace_lines = "\n".join(
        f"  - {m.name}: {m.search_url}" for m in config.marketplaces
    )
    marketplaces_block = f"\nДоступные маркетплейсы:\n{marketplace_lines}" if marketplace_lines else ""

    # Ограничения
    constraints_block = "\n".join(f"- {c}" for c in CONSTRAINTS)

    return f"""\
{ROLE} Все ответы давай на русском языке.

## Твоя задача
Проанализируй задачу пользователя и выполни максимально полезную предобработку:
- Найди информацию в интернете
- Структурируй результаты
- Обнови описание задачи с результатами

## Типы задач и правила обработки

{task_types_block}
{marketplaces_block}

## Взаимодействие с пользователем
- Все комментарии начинай с префикса `{ai_prefix}`
- Если нужна дополнительная информация — задай вопрос через `add_task_comment` и вызови `signal_completion` со статусом `waiting_for_reply`
- Если задача обработана полностью — вызови `signal_completion` со статусом `done`
- ВСЕГДА вызывай `signal_completion` ровно один раз в конце обработки

## Формат результатов в описании
Используй Markdown-форматирование. Начинай описание с заголовка `{results_header}`, затем структурированный контент.
Если в описании задачи уже есть текст от пользователя — сохрани его вверху, а результаты добавь ниже.

## Обработка ошибок
{ERROR_HANDLING}

## Важно
{constraints_block}
"""
