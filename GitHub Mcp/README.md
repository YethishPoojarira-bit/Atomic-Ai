# Atomic AI Interview Questions System

## Overview
This project provides an AI-powered coding interview question assistant, combining:
- A **Model Context Protocol (MCP) server** for programmatic access to company-wise coding questions from a GitHub repo.
- An **Azure OpenAI agent** that can answer, rerank, and analyze questions, and fetch full problem statements from LeetCode.

---

## Directory Structure

```
GitHub Mcp/
├── agent.py                # Azure OpenAI agentic CLI (function-calling, tool-use)
├── server.py               # MCP server (FastMCP stdio, for VS Code/Claude Desktop)
├── tools.py                # Core logic: GitHub fetch, CSV parse, rerank, LeetCode scrape
├── requirements.txt        # Python dependencies
├── .env                    # Azure OpenAI and GitHub credentials
├── README.md               # (this file)
└── ...
```

---

## Connecting to the MCP Server

1. **Install dependencies:**
   ```sh
   python -m venv .venv
   .venv/Scripts/pip install -r requirements.txt
   ```
2. **Configure `.env`:**
   - Add your Azure OpenAI and (optionally) GitHub credentials.
3. **Start the MCP server:**
   ```sh
   .venv/Scripts/python server.py
   ```
4. **Connect from VS Code or Claude Desktop:**
   - Use the MCP extension or Claude Desktop's custom server config.
   - The server exposes tools:
     - `list_companies`
     - `get_interview_questions` (with pagination, filtering, raw table mode)
     - `get_random_question`
     - `get_question_description`

---

## Agent Types

### 1. MCP Server (`server.py`)
- **Type:** FastMCP stdio server
- **Purpose:** Exposes tools for any MCP-compatible client (VS Code, Claude Desktop, etc.)
- **Tools:**
  - `list_companies`: List all available companies
  - `get_interview_questions`: Fetch, rerank, and paginate questions (supports filtering, raw table)
  - `get_random_question`: Fetch a random question (optionally by difficulty)
  - `get_question_description`: Fetch full LeetCode problem statement by link

### 2. Azure OpenAI Agent (`agent.py`)
- **Type:** Function-calling agentic CLI (uses Azure OpenAI, supports tool-use)
- **Purpose:** Natural language Q&A, reranking, topic analysis, and LeetCode scraping
- **Features:**
  - Conversational CLI
  - Calls MCP tools as functions
  - Can fetch and display full LeetCode problem statements
  - Supports pagination, filtering, and raw table output

---

## Example Usage

### List Companies
```
You > Which companies are available?
```

### Get Top 10 Questions (with table)
```
You > Show me the top 10 Google interview questions as a table
```

### Paginate (11–20)
```
You > Show me Google questions 11–20 as a table
```

### Get Full Problem Statement
```
You > Show me the full question for https://leetcode.com/problems/two-sum
```

---

## Directory Link

- [GitHub Mcp/](./)

---

## Requirements
- Python 3.9+
- Azure OpenAI API credentials
- (Optional) GitHub token for higher API rate limits
- See `requirements.txt` for all dependencies

---

## License
MIT
