"""
Azure OpenAI Agentic Interview Prep Assistant
──────────────────────────────────────────────
Uses Azure OpenAI (function-calling / tool-use) as the reasoning engine and
the shared MCP tool functions from tools.py as the action layer.

Agentic loop:
  User message → Azure OpenAI → tool_calls? → execute → feed results back → repeat
  until the model produces a final text answer.

Run:  python agent.py
"""

import asyncio
import json
import os
import sys
from pathlib import Path

from dotenv import load_dotenv
from openai import AzureOpenAI
from openai.types.chat import ChatCompletionMessage


from tools import tool_list_companies, tool_get_interview_questions, tool_get_random_question, fetch_question_description

# ─── Tool definitions (sent to Azure OpenAI) ─────────────────────────────────

TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "get_question_description",
            "description": (
                "Fetch and return the coding question description from a LeetCode problem link. "
                "Provide the link from the interview question list."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "link": {
                        "type": "string",
                        "description": "The LeetCode problem URL (from the question list).",
                    },
                },
                "required": ["link"],
            },
        },
    },
]

# ─── Load credentials ────────────────────────────────────────────────────────

load_dotenv(dotenv_path=Path(__file__).parent.parent / ".env")

client = AzureOpenAI(
    api_key=os.environ["AZURE_OPENAI_API_KEY"],
    azure_endpoint=os.environ["AZURE_OPENAI_ENDPOINT"],
    api_version=os.getenv("AZURE_OPENAI_API_VERSION", "2024-12-01-preview"),
)
DEPLOYMENT = os.getenv("AZURE_OPENAI_CHAT_DEPLOYMENT_NAME", "gpt-4o")

# ─── Tool definitions (sent to Azure OpenAI) ─────────────────────────────────

TOOLS = [
        {
            "type": "function",
            "function": {
                "name": "get_random_question",
                "description": (
                    "Fetch a single random coding interview question for a specific company from GitHub. "
                    "Optionally filter by difficulty ('easy', 'medium', 'hard'). "
                    "Returns the question's Title, Difficulty, Frequency, Acceptance Rate, Topics, and LeetCode link."
                ),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "company": {
                            "type": "string",
                            "description": "Company name, e.g. 'Amazon', 'Google'. Case-insensitive.",
                        },
                        "difficulty_filter": {
                            "type": "string",
                            "enum": ["", "easy", "medium", "hard"],
                            "description": (
                                "Restrict to a specific difficulty tier. Use 'easy', 'medium', or 'hard'. "
                                "Leave empty (default) for all difficulties."
                            ),
                            "default": "",
                        },
                    },
                    "required": ["company"],
                },
            },
        },
    {
        "type": "function",
        "function": {
            "name": "list_companies",
            "description": (
                "List all companies available in the interview questions repository. "
                "Call this when the user wants to know which companies are available."
            ),
            "parameters": {"type": "object", "properties": {}, "required": []},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_interview_questions",
            "description": (
                "Fetch, rerank, and return the top coding interview questions for a "
                "specific company from GitHub.\n\n"
                "Two-stage reranking pipeline:\n"
                "  Stage 1 (always) — RRF: Reciprocal Rank Fusion across Frequency, "
                "Difficulty, and Acceptance Rate. Each signal ranks independently so "
                "no single dimension dominates.\n"
                "  Stage 2 (optional) — Semantic: if `query` is provided, Azure OpenAI "
                "embeddings score each question against the query; blended 50/50 with "
                "stage-1.\n\n"
                "Returns each question's Title, Difficulty, Frequency, Acceptance Rate, "
                "Topics, LeetCode link, and composite rerank score."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "company": {
                        "type": "string",
                        "description": "Company name, e.g. 'Amazon', 'Google'. Case-insensitive.",
                    },
                    "query": {
                        "type": "string",
                        "description": (
                            "Optional topic/focus to steer semantic reranking. "
                            "Examples: 'dynamic programming', 'graphs BFS DFS', "
                            "'hard string manipulation'. Leave empty for pure RRF ranking."
                        ),
                    },
                    "offset": {
                        "type": "integer",
                        "description": "Start index (0-based) for pagination. Default 0.",
                        "default": 0,
                    },
                    "limit": {
                        "type": "integer",
                        "description": "Number of questions to return. Default 10, max 50.",
                        "default": 10,
                    },
                    "difficulty_filter": {
                        "type": "string",
                        "enum": ["", "easy", "medium", "hard"],
                        "description": (
                            "Restrict the pool to a specific difficulty tier before ranking. "
                            "Use 'easy', 'medium', or 'hard'. Leave empty (default) for all difficulties."
                        ),
                        "default": "",
                    },
                    "raw_table": {
                        "type": "boolean",
                        "description": "If true, return only a table of Difficulty, Title, Frequency, Acceptance Rate, Link, Topics. No extra text.",
                        "default": False,
                    },
                },
                "required": ["company"],
            },
        },
    },
]

# ─── System prompt ────────────────────────────────────────────────────────────

SYSTEM_PROMPT = """You are an expert interview preparation assistant.
You have access to a GitHub repository of company-wise coding interview questions.

When a user asks about interview questions for a company:
1. Use get_interview_questions to fetch the raw data.
2. Analyse the results and respond with:
   - Total question count and difficulty breakdown (Easy / Medium / Hard)
   - Top recurring topics (e.g. Arrays, Graphs, DP)
   - Highest-frequency questions to prioritise
   - A concise study strategy tailored to that company

When a user asks which companies are available, call list_companies.

Always be specific, data-driven, and encouraging.
Do not make up information. If the data is insufficient, say so and suggest general study tips.
If the user asks for something outside the scope of the data, politely decline and suggest they ask about interview questions for a specific company.
Do not include any additional information.
"""

# ─── Tool dispatcher ──────────────────────────────────────────────────────────

async def dispatch_tool(name: str, args: dict) -> str:
    """Execute the named MCP tool function and return its string output."""
    if name == "get_question_description":
        link = args.get("link", "")
        return await fetch_question_description(link)
    if name == "list_companies":
        return await tool_list_companies()
    if name == "get_interview_questions":
        company = args.get("company", "")
        if not company:
            return "Error: 'company' argument is required."
        query = args.get("query", "")
        offset = int(args.get("offset", 0))
        limit = int(args.get("limit", 10))
        difficulty_filter = args.get("difficulty_filter", "")
        raw_table = bool(args.get("raw_table", False))
        return await tool_get_interview_questions(
            company,
            query=query,
            offset=offset,
            limit=limit,
            difficulty_filter=difficulty_filter,
            raw_table=raw_table,
        )
    if name == "get_random_question":
        company = args.get("company", "")
        if not company:
            return "Error: 'company' argument is required."
        difficulty_filter = args.get("difficulty_filter", "")
        return await tool_get_random_question(company, difficulty_filter=difficulty_filter)
    return f"Unknown tool: {name}"


# ─── Agentic loop ─────────────────────────────────────────────────────────────

def _assistant_dict(msg: ChatCompletionMessage) -> dict:
    """Convert the SDK message object to a plain dict for the messages list."""
    d: dict = {"role": "assistant"}
    if msg.content:
        d["content"] = msg.content
    if msg.tool_calls:
        d["tool_calls"] = [
            {
                "id": tc.id,
                "type": "function",
                "function": {
                    "name": tc.function.name,
                    "arguments": tc.function.arguments,
                },
            }
            for tc in msg.tool_calls
        ]
    return d


async def agent_turn(user_message: str, history: list[dict]) -> str:
    """
    Run one full agentic turn:
      - may call tools multiple times before producing a final answer.
    Returns the final assistant text response.
    """
    messages = (
        [{"role": "system", "content": SYSTEM_PROMPT}]
        + history
        + [{"role": "user", "content": user_message}]
    )

    while True:
        response = client.chat.completions.create(
            model=DEPLOYMENT,
            messages=messages,
            tools=TOOLS,
            tool_choice="auto",
        )
        msg = response.choices[0].message

        # No tool calls → final answer
        if not msg.tool_calls:
            return msg.content or "(no response)"

        # Append assistant message that contains tool_calls
        messages.append(_assistant_dict(msg))

        # Execute every requested tool call in order
        for tc in msg.tool_calls:
            fn_name = tc.function.name
            fn_args: dict = json.loads(tc.function.arguments or "{}")

            print(f"\n  🔧 [{fn_name}] {fn_args if fn_args else ''}", flush=True)
            result = await dispatch_tool(fn_name, fn_args)

            messages.append(
                {
                    "role": "tool",
                    "tool_call_id": tc.id,
                    "content": result,
                }
            )
        # Loop back: send tool results to the model


# ─── Interactive CLI ──────────────────────────────────────────────────────────

async def main() -> None:
    print("╔═══════════════════════════════════════════════════════════╗")
    print("║   Interview Prep AI Agent  —  Azure OpenAI               ║")
    print("║                                                           ║")
    print("║   Ask anything, e.g.:                                    ║")
    print("║     'Show me Google interview questions'                  ║")
    print("║     'What are the hardest Amazon questions?'              ║")
    print("║     'Which companies are available?'                      ║")
    print("║                                                           ║")
    print("║   Commands:  'clear' = reset history  |  'exit' = quit   ║")
    print("╚═══════════════════════════════════════════════════════════╝\n")
    print(f"  Model : {DEPLOYMENT}")
    print(f"  Endpoint : {os.getenv('AZURE_OPENAI_ENDPOINT', 'not set')}\n")

    history: list[dict] = []

    while True:
        try:
            user_input = input("  You > ").strip()
        except (KeyboardInterrupt, EOFError):
            print("\n  Goodbye!\n")
            sys.exit(0)

        if not user_input:
            continue

        if user_input.lower() == "exit":
            print("\n  Goodbye!\n")
            break

        if user_input.lower() == "clear":
            history.clear()
            print("  ✓ Conversation history cleared.\n")
            continue

        print()
        try:
            answer = await agent_turn(user_input, history)
            # Update history
            history.append({"role": "user", "content": user_input})
            history.append({"role": "assistant", "content": answer})
            print(f"\n  Agent > {answer}\n")
        except Exception as exc:
            print(f"\n  ✗ Error: {exc}\n")


if __name__ == "__main__":
    asyncio.run(main())
