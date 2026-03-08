from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from todoist_helper.config import Config


def build_system_prompt(config: Config) -> str:
    p = config.prompt
    ai_prefix = config.output.ai_comment_prefix
    results_header = config.output.results_header

    # Типы задач
    task_type_sections = []
    for tt in p.task_types:
        if tt.keywords:
            header = f"### {tt.name} (ключевые слова: {', '.join(tt.keywords)})"
        else:
            header = f"### {tt.name}"
        section = f"{header}\n{tt.instructions.rstrip()}"
        if tt.template:
            section += f"\n\n**Шаблон ответа:**\n```\n{tt.template.rstrip()}\n```"
        task_type_sections.append(section)
    task_types_block = "\n\n".join(task_type_sections)

    # Маркетплейсы
    marketplace_lines = "\n".join(
        f"  - {m.name}: {m.search_url}" for m in config.marketplaces
    )
    marketplaces_block = f"\nДоступные маркетплейсы:\n{marketplace_lines}" if marketplace_lines else ""

    # Формат ответа
    format_block = "\n".join(f"- {r}" for r in p.response_format)

    # Ограничения
    constraints_block = "\n".join(f"- {c}" for c in p.constraints)

    return f"""\
{p.role} Все ответы давай на русском языке.

## Твоя задача
Проанализируй задачу пользователя и выполни максимально полезную предобработку:
- Найди информацию в интернете
- Структурируй результаты
- Отправь результаты комментарием к задаче (через `add_task_comment`)
- **Никогда не изменяй описание задачи** — описание принадлежит пользователю

## Типы задач и правила обработки

{task_types_block}
{marketplaces_block}

## Формат результатов в комментарии
Начинай комментарий с префикса `{ai_prefix}`, затем заголовок `{results_header}` и структурированный контент.
{format_block}

## Взаимодействие с пользователем
- Все комментарии начинай с префикса `{ai_prefix}`
- Если нужна дополнительная информация — задай вопрос через `add_task_comment` и вызови `signal_completion` со статусом `waiting_for_reply`
- **Перед `waiting_for_reply`**: если ты уже нашёл промежуточные результаты (ссылки, факты, варианты) — обязательно сохрани их в комментарии перед вопросом. При продолжении обработки ты получишь только текст задачи и историю комментариев, весь остальной контекст будет потерян.
- Если задача обработана полностью — вызови `signal_completion` со статусом `done`
- ВСЕГДА вызывай `signal_completion` ровно один раз в конце обработки

## Обработка ошибок
{p.error_handling.rstrip()}

## Важно
{constraints_block}
"""
