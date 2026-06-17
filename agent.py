from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Dict, List

from dotenv import load_dotenv
from openai import OpenAI

from tools import AVAILABLE_TOOLS


BASE_DIR = Path(__file__).resolve().parent
SYSTEM_PROMPT_PATH = BASE_DIR / "prompts" / "system_prompt.md"


def load_system_prompt() -> str:
    """Load the system prompt that defines StudyMate Agent's behavior."""
    if SYSTEM_PROMPT_PATH.exists():
        return SYSTEM_PROMPT_PATH.read_text(encoding="utf-8")

    return (
        "You are StudyMate Agent. Help students study from local course materials. "
        "Use tools whenever local files, exam dates, or saved review materials are involved."
    )


def get_tool_schemas() -> List[Dict[str, Any]]:
    """
    Define the tools that the LLM can call.

    These schemas are the function-calling interface between the LLM
    and our local Python functions in tools.py.
    """
    return [
        {
            "type": "function",
            "function": {
                "name": "list_study_files",
                "description": "List supported study material files in the local study_materials folder.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "folder": {
                            "type": "string",
                            "description": "Folder to list. Usually use study_materials.",
                            "default": "study_materials",
                        }
                    },
                    "required": [],
                    "additionalProperties": False,
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "read_study_file",
                "description": "Read text content from a local study file. Supports txt, md, pptx, docx, and pdf.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "file_path": {
                            "type": "string",
                            "description": "Relative file path, such as study_materials/Week 13-15.pptx.",
                        },
                        "max_chars": {
                            "type": "integer",
                            "description": "Maximum number of characters to return from the file.",
                            "default": 12000,
                        },
                    },
                    "required": ["file_path"],
                    "additionalProperties": False,
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "search_study_materials",
                "description": "Search all local study materials for a keyword and return relevant snippets.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "query": {
                            "type": "string",
                            "description": "Keyword or short phrase to search for, such as thrashing or paging.",
                        },
                        "max_results": {
                            "type": "integer",
                            "description": "Maximum number of matching snippets to return.",
                            "default": 8,
                        },
                        "context_chars": {
                            "type": "integer",
                            "description": "Number of surrounding characters to include around each match.",
                            "default": 500,
                        },
                    },
                    "required": ["query"],
                    "additionalProperties": False,
                },
            },
        },
                {
            "type": "function",
            "function": {
                "name": "analyze_study_materials",
                "description": (
                    "Analyze the local study materials folder, classify files as slides or exercises, "
                    "estimate topic difficulty, and provide planning recommendations."
                ),
                "parameters": {
                    "type": "object",
                    "properties": {},
                    "required": [],
                    "additionalProperties": False,
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "calculate_days_until_exam",
                "description": "Calculate how many days are left until an exam or deadline date.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "exam_date": {
                            "type": "string",
                            "description": "Exam or deadline date in YYYY-MM-DD format.",
                        }
                    },
                    "required": ["exam_date"],
                    "additionalProperties": False,
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "save_review_material",
                "description": "Save generated study notes, review plans, or quizzes to the local outputs folder.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "file_name": {
                            "type": "string",
                            "description": "Output file name, such as os_review_plan.md or quiz.md.",
                        },
                        "content": {
                            "type": "string",
                            "description": "The markdown or text content to save.",
                        },
                    },
                    "required": ["file_name", "content"],
                    "additionalProperties": False,
                },
            },
        },
    ]


def execute_tool_call(tool_call: Any) -> Dict[str, Any]:
    """
    Execute one tool call requested by the LLM.

    The model only decides the tool name and arguments.
    This function maps that request to the actual Python function.
    """
    tool_name = tool_call.function.name
    raw_arguments = tool_call.function.arguments or "{}"

    try:
        arguments = json.loads(raw_arguments)
    except json.JSONDecodeError:
        return {
            "ok": False,
            "error": f"Invalid JSON arguments for tool {tool_name}: {raw_arguments}",
        }

    if tool_name not in AVAILABLE_TOOLS:
        return {
            "ok": False,
            "error": f"Unknown tool: {tool_name}",
        }

    try:
        result = AVAILABLE_TOOLS[tool_name](**arguments)
        return result
    except Exception as exc:
        return {
            "ok": False,
            "error": f"Tool {tool_name} failed: {exc}",
        }


def run_agent(user_input: str) -> str:
    """
    Run one user request through the StudyMate Agent.

    This supports multi-step tool use:
    the model can call a tool, receive the result, and then call another tool
    before producing the final answer.
    """
    load_dotenv()

    api_key = os.getenv("OPENAI_API_KEY")
    model_name = os.getenv("MODEL_NAME", "gpt-4o-mini")

    if not api_key:
        raise RuntimeError(
            "OPENAI_API_KEY is missing. Please create a .env file based on .env.example."
        )

    client = OpenAI(api_key=api_key)
    system_prompt = load_system_prompt()
    tool_schemas = get_tool_schemas()

    messages: List[Dict[str, Any]] = [
        {
            "role": "system",
            "content": system_prompt,
        },
        {
            "role": "user",
            "content": user_input,
        },
    ]

    # Limit the number of tool rounds to avoid infinite loops.
    max_tool_rounds = 6

    for round_index in range(max_tool_rounds):
        response = client.chat.completions.create(
            model=model_name,
            messages=messages,
            tools=tool_schemas,
            tool_choice="auto",
        )

        assistant_message = response.choices[0].message
        messages.append(assistant_message)

        tool_calls = assistant_message.tool_calls

        if not tool_calls:
            return assistant_message.content or ""

        print(f"\n[Tool round {round_index + 1}] The agent requested {len(tool_calls)} tool call(s).")

        for tool_call in tool_calls:
            tool_name = tool_call.function.name
            print(f"[Tool call] {tool_name}")
            print(f"[Arguments] {tool_call.function.arguments}")

            tool_result = execute_tool_call(tool_call)

            print("[Tool result]")
            print(json.dumps(tool_result, ensure_ascii=False, indent=2)[:2000])

            messages.append(
                {
                    "role": "tool",
                    "tool_call_id": tool_call.id,
                    "name": tool_name,
                    "content": json.dumps(tool_result, ensure_ascii=False),
                }
            )

    return (
        "The agent reached the maximum number of tool-calling rounds. "
        "Please try a more specific request."
    )


def main() -> None:
    print("=" * 60)
    print("StudyMate Agent")
    print("Type your study request. Type 'exit' or 'quit' to stop.")
    print("=" * 60)

    while True:
        user_input = input("\nYou: ").strip()

        if user_input.lower() in {"exit", "quit"}:
            print("Goodbye!")
            break

        if not user_input:
            continue

        try:
            answer = run_agent(user_input)
            print("\nStudyMate:")
            print(answer)
        except Exception as exc:
            print("\n[Error]")
            print(exc)


if __name__ == "__main__":
    main()