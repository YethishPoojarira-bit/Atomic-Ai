"""
Python MCP Server — Interview Questions
Exposes two tools via stdio so any MCP client (Claude Desktop, VS Code, etc.) can call them.

Run directly:  python server.py
Claude Desktop: add to claude_desktop_config.json (see README section below)
"""

from mcp.server.fastmcp import FastMCP

from tools import tool_list_companies, tool_get_interview_questions, tool_get_random_question, fetch_question_description

@mcp.tool()
async def get_question_description(link: str) -> str:
    """
    Fetch and return the coding question description from a LeetCode problem link.
    Args:
        link: The LeetCode problem URL.
    """
    return await fetch_question_description(link)

@mcp.tool()
async def get_random_question(
    company: str,
    difficulty_filter: str = "",
) -> str:
    """
    Fetch a single random question for a company (optionally filtered by difficulty).
    Args:
        company: Company name, e.g. 'Amazon', 'Google', 'Microsoft'.
        difficulty_filter: Restrict to 'easy', 'medium', or 'hard'. Leave empty for all.
    """
    df = difficulty_filter.strip().lower()
    if df not in ("", "easy", "medium", "hard"):
        df = ""
    return await tool_get_random_question(company, difficulty_filter=df)


mcp = FastMCP("interview-questions-server")


@mcp.tool()
async def list_companies() -> str:
    """List all companies available in the interview questions repository."""
    return await tool_list_companies()


@mcp.tool()
async def get_interview_questions(
    company: str,
    query: str = "",
    offset: int = 0,
    limit: int = 10,
    difficulty_filter: str = "",
    raw_table: bool = False,
) -> str:
    """
    Fetch coding interview questions for a specific company from GitHub, rerank, and return a paginated slice.
    Args:
        company:          Company name, e.g. 'Amazon', 'Google', 'Microsoft'.
        query:            Optional topic/focus to steer semantic reranking.
        offset:           Start index (0-based) for pagination.
        limit:            Number of questions to return (default 10, max 50).
        difficulty_filter: Restrict results to a specific difficulty tier before ranking — 'easy', 'medium', or 'hard'.
        raw_table:        If True, return only a table of Difficulty, Title, Frequency, Acceptance Rate, Link, Topics.
    """
    limit = max(1, min(limit, 50))
    df = difficulty_filter.strip().lower()
    if df not in ("", "easy", "medium", "hard"):
        df = ""
    return await tool_get_interview_questions(
        company,
        query=query,
        offset=offset,
        limit=limit,
        difficulty_filter=df,
        raw_table=raw_table,
    )


# ─── Claude Desktop config (copy into %APPDATA%/Claude/claude_desktop_config.json) ─────
#
#  {
#    "mcpServers": {
#      "interview-questions": {
#        "command": "python",
#        "args": ["C:/TimePass/Atomic Ai/GitHub Mcp/server.py"],
#        "env": { "GITHUB_TOKEN": "<optional-token>" }
#      }
#    }
#  }
#
# ────────────────────────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    mcp.run()
