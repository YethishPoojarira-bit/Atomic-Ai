import re
from typing import Optional
from bs4 import BeautifulSoup
import httpx

async def fetch_question_description(link: str) -> str:
    """
    Fetch and return the coding question description from a LeetCode problem link.
    Args:
        link: The LeetCode problem URL.
    Returns:
        The problem description as plain text, or an error message.
    """
    if not link or not link.startswith("http"):
        return "Invalid or missing problem link."
    try:
        async with httpx.AsyncClient(timeout=30.0) as client:
            resp = await client.get(link)
            resp.raise_for_status()
            html = resp.text
        # Try to extract the problem description from the HTML
        soup = BeautifulSoup(html, "html.parser")
        # LeetCode problem description is inside <div class="content__u3I1 question-content__JfgR">
        desc_div = soup.find("div", class_=re.compile(r"question-content|content__u3I1"))
        if not desc_div:
            # Try fallback: look for <div data-track-load="description_content">
            desc_div = soup.find("div", attrs={"data-track-load": "description_content"})
        if desc_div:
            # Get text, clean up excessive whitespace
            text = desc_div.get_text("\n", strip=True)
            return text
        return "Could not extract problem description from the page."
    except Exception as e:
        return f"Error fetching problem description: {e}"
import random
async def tool_get_random_question(
    company: str,
    difficulty_filter: str = "",
) -> str:
    """
    Fetch a single random question for a company (optionally filtered by difficulty).
    Args:
        company: Company name (case-insensitive).
        difficulty_filter: 'easy', 'medium', 'hard', or '' for all.
    Returns:
        Formatted string for one random question, or error message.
    """
    resolved = company
    try:
        dir_items = await fetch_github_contents(company)
    except httpx.HTTPStatusError:
        all_items = await fetch_github_contents("")
        match = next(
            (
                item for item in all_items
                if item.get("type") == "dir"
                and item["name"].lower() == company.lower()
            ),
            None,
        )
        if not match:
            return (
                f'Company "{company}" not found in the repository.\n'
                "Use list_companies to see all available companies."
            )
        resolved = match["name"]
        dir_items = await fetch_github_contents(match["name"])

    csv_files = [
        f for f in dir_items
        if f.get("type") == "file"
        and f["name"].lower().endswith(".csv")
        and f.get("download_url")
    ]

    if not csv_files:
        return f'No question CSV files found for "{resolved}".'

    all_rows: list[dict[str, str]] = []
    for f in csv_files:
        try:
            raw = await fetch_raw(f["download_url"])
            all_rows.extend(parse_csv(raw))
        except Exception:
            pass

    if not all_rows:
        return f'Could not load any questions for "{resolved}".'

    # Deduplicate by title
    seen: set[str] = set()
    unique_rows: list[dict[str, str]] = []
    for row in all_rows:
        title = _col(row, "Title", "Problem", "Question").strip().lower()
        if title and title not in seen:
            seen.add(title)
            unique_rows.append(row)

    # Apply difficulty filter if set
    pool = unique_rows
    if difficulty_filter.strip():
        target = difficulty_filter.strip().lower()
        filtered = [
            r for r in unique_rows
            if _col(r, "Difficulty", "Level").lower() == target
        ]
        if filtered:
            pool = filtered

    if not pool:
        return f'No questions found for "{resolved}" with difficulty = {difficulty_filter!r}.'

    row = random.choice(pool)
    return format_row(1, row)
"""
Shared GitHub API fetching, CSV parsing, and reranking logic.
Used by both server.py (MCP) and agent.py (Azure AI Agent).

Reranking pipeline (two stages):
  Stage 1 — Statistical scorer
      score = 0.5 × norm(frequency) + 0.3 × difficulty_weight + 0.2 × (1 − norm(acceptance))
      • High frequency  → asked often → higher priority
      • Hard difficulty  → worth more for selective companies
      • Low acceptance   → tricky, important to practise
  Stage 2 — Semantic reranker (optional, needs AZURE_OPENAI_EMBEDDING_DEPLOYMENT)
      Embed the user's query and every question title with Azure OpenAI embeddings.
      Final score = 0.5 × cosine_similarity + 0.5 × stage-1 score
      Falls back gracefully to stage-1 only if embeddings are unavailable.
"""

import csv
import io
import math
import os
from pathlib import Path
from urllib.parse import quote

import httpx
from dotenv import load_dotenv

# Try repo-level .env first, then workspace-root .env
_env_path = Path(__file__).parent / ".env"
if not _env_path.exists():
    _env_path = Path(__file__).parent.parent / ".env"
load_dotenv(dotenv_path=_env_path)

GITHUB_API = "https://api.github.com"
OWNER = "liquidslr"
REPO = "interview-company-wise-problems"


def _headers() -> dict[str, str]:
    h: dict[str, str] = {
        "Accept": "application/vnd.github.v3+json",
        "User-Agent": "MCP-Interview-Questions/1.0",
    }
    token = os.getenv("GITHUB_TOKEN")
    if token:
        h["Authorization"] = f"Bearer {token}"
    return h


async def fetch_github_contents(path: str) -> list[dict]:
    """Fetch directory/file listing from the GitHub repo at the given path."""
    segments = [s for s in path.split("/") if s]
    encoded = "/".join(quote(s, safe="") for s in segments)
    url = f"{GITHUB_API}/repos/{OWNER}/{REPO}/contents"
    if encoded:
        url += f"/{encoded}"
    async with httpx.AsyncClient(timeout=30.0) as client:
        r = await client.get(url, headers=_headers())
        r.raise_for_status()
        return r.json()


async def fetch_raw(url: str) -> str:
    """Download raw file content from a URL."""
    async with httpx.AsyncClient(timeout=30.0) as client:
        r = await client.get(url)
        r.raise_for_status()
        return r.text


def parse_csv(content: str) -> list[dict[str, str]]:
    """Parse CSV text into a list of row dicts."""
    reader = csv.DictReader(io.StringIO(content.strip()))
    return [dict(row) for row in reader]


def _col(row: dict[str, str], *names: str) -> str:
    """Case-insensitive column lookup across multiple candidate names."""
    lower = {k.strip().lower(): v.strip() for k, v in row.items()}
    for name in names:
        val = lower.get(name.lower().strip(), "")
        if val:
            return val
    return ""


def format_row(index: int, row: dict[str, str]) -> str:
    """
    Format a single question row displaying all available fields:
    Title, Difficulty, Frequency, Acceptance Rate, Topics, Link.
    """
    title      = _col(row, "Title", "Problem", "Question") or next(iter(row.values()), "Unknown")
    difficulty = _col(row, "Difficulty", "Level")
    frequency  = _col(row, "Frequency", "Freq")
    acceptance = _col(row, "Acceptance Rate", "Acceptance", "acceptance_rate")
    topics     = _col(row, "Topics", "Topic", "Tags", "Categories")
    link       = _col(row, "Link", "URL", "url", "Leetcode", "LeetCode Link")

    line = f"  {index:3}. {title}"
    if difficulty:
        line += f"  [{difficulty}]"
    if frequency:
        line += f"  | Freq: {frequency}"
    if acceptance:
        line += f"  | Acc: {acceptance}"

    extras = []
    if topics:
        extras.append(f"       📌 Topics: {topics}")
    if link and link.startswith("http"):
        extras.append(f"       🔗 {link}")

    return "\n".join([line] + extras)


# ─── Reranking ───────────────────────────────────────────────────────────────

_DIFFICULTY_WEIGHT: dict[str, float] = {
    "easy": 0.3,
    "medium": 0.6,
    "hard": 1.0,
}


def _parse_float(value: str) -> float | None:
    """Extract first numeric token from a string like '87.3%' or '0.45'."""
    cleaned = value.strip().rstrip("%").strip()
    try:
        return float(cleaned)
    except ValueError:
        return None


def _normalize(values: list[float]) -> list[float]:
    """Min-max normalise a list to [0, 1]. Returns 0.5 for all if no range."""
    lo, hi = min(values), max(values)
    if hi == lo:
        return [0.5] * len(values)
    return [(v - lo) / (hi - lo) for v in values]


def _stage1_scores(rows: list[dict[str, str]]) -> list[float]:
    """
    Stage-1 Reciprocal Rank Fusion (RRF) scorer.

    Instead of a fixed weighted sum (which always surfaces the same high-frequency
    questions), RRF ranks each signal independently then combines the *rank positions*:

        RRF(d) = 1/(k + rank_by_freq)
               + 1/(k + rank_by_diff)
               + 1/(k + rank_by_inv_acc)   ← low acceptance = high rank

    k=60 is the standard smoothing constant from the original RRF paper.
    A question must rank well across *all three* signals to win — no single
    signal (e.g. frequency) can carry the whole score.
    """
    k = 60

    raw_freq = [_parse_float(_col(r, "Frequency", "Freq")) or 0.0 for r in rows]
    raw_acc  = [_parse_float(_col(r, "Acceptance Rate", "Acceptance", "acceptance_rate")) or 50.0 for r in rows]
    raw_diff = [
        _DIFFICULTY_WEIGHT.get(_col(r, "Difficulty", "Level").lower(), 0.6)
        for r in rows
    ]

    def _rank_order(values: list[float], ascending: bool = False) -> list[int]:
        """Return 1-based rank positions. ascending=True → lowest value = rank 1."""
        indexed = sorted(enumerate(values), key=lambda x: x[1], reverse=not ascending)
        ranks = [0] * len(values)
        for pos, (idx, _) in enumerate(indexed, start=1):
            ranks[idx] = pos
        return ranks

    rank_freq = _rank_order(raw_freq, ascending=False)   # high freq → rank 1
    rank_diff = _rank_order(raw_diff, ascending=False)   # hard → rank 1
    rank_acc  = _rank_order(raw_acc,  ascending=True)    # low acceptance → rank 1

    return [
        1.0 / (k + rf) + 1.0 / (k + rd) + 1.0 / (k + ra)
        for rf, rd, ra in zip(rank_freq, rank_diff, rank_acc)
    ]


def _cosine(a: list[float], b: list[float]) -> float:
    dot  = sum(x * y for x, y in zip(a, b))
    na   = math.sqrt(sum(x * x for x in a))
    nb   = math.sqrt(sum(x * x for x in b))
    return dot / (na * nb) if na and nb else 0.0


async def _embed(texts: list[str]) -> list[list[float]] | None:
    """
    Call Azure OpenAI Embeddings.  Returns None if not configured.
    Set AZURE_OPENAI_EMBEDDING_DEPLOYMENT in .env to enable.
    """
    deployment = os.getenv("AZURE_OPENAI_EMBEDDING_DEPLOYMENT")
    endpoint   = os.getenv("AZURE_OPENAI_ENDPOINT")
    api_key    = os.getenv("AZURE_OPENAI_API_KEY")
    api_ver    = os.getenv("AZURE_OPENAI_API_VERSION", "2024-12-01-preview")

    if not all([deployment, endpoint, api_key]):
        return None

    url = (
        f"{endpoint.rstrip('/')}/openai/deployments/{deployment}"
        f"/embeddings?api-version={api_ver}"
    )
    payload = {"input": texts, "model": deployment}
    headers = {"api-key": api_key, "Content-Type": "application/json"}

    try:
        async with httpx.AsyncClient(timeout=30.0) as client:
            r = await client.post(url, json=payload, headers=headers)
            r.raise_for_status()
            data = r.json()["data"]
            # data is sorted by index
            return [item["embedding"] for item in sorted(data, key=lambda x: x["index"])]
    except Exception:
        return None


async def rerank(
    rows: list[dict[str, str]],
    query: str = "",
    top_n: int = 10,
    difficulty_filter: str = "",
) -> list[tuple[dict[str, str], float]]:
    """
    Rerank `rows` and return the top `top_n` as (row, score) tuples.

    • Stage 1 always runs — Reciprocal Rank Fusion across frequency, difficulty,
      and acceptance rate.  No single signal dominates.
    • Stage 2 (semantic) runs only when `query` is provided and Azure OpenAI
      embeddings are configured.  Weights: 50 % cosine + 50 % RRF.
    • difficulty_filter: restrict pool before ranking — 'easy', 'medium', 'hard',
      or '' for all difficulties.

    Args:
        rows:              Parsed CSV rows.
        query:             Optional natural-language query for semantic reranking.
        top_n:             Number of top results to return.
        difficulty_filter: 'easy' | 'medium' | 'hard' | '' (default = all).
    """
    if not rows:
        return []

    # ── Apply difficulty filter before ranking ────────────────────────────
    if difficulty_filter.strip():
        target = difficulty_filter.strip().lower()
        filtered = [
            r for r in rows
            if _col(r, "Difficulty", "Level").lower() == target
        ]
        # Fall back to full pool if filter returns nothing
        pool = filtered if filtered else rows
    else:
        pool = rows

    s1 = _stage1_scores(pool)

    if query.strip():
        titles    = [
            _col(r, "Title", "Problem", "Question") or next(iter(r.values()), "")
            for r in pool
        ]
        all_texts = [query] + titles
        embeddings = await _embed(all_texts)

        if embeddings is not None:
            q_emb     = embeddings[0]
            t_embs    = embeddings[1:]
            cosines   = [_cosine(q_emb, t) for t in t_embs]
            norm_cos  = _normalize(cosines)
            norm_s1   = _normalize(s1)
            final     = [0.5 * c + 0.5 * s for c, s in zip(norm_cos, norm_s1)]
        else:
            final = s1  # semantic unavailable, fall back to stage-1
    else:
        final = s1

    ranked = sorted(
        zip(pool, final),
        key=lambda x: x[1],
        reverse=True,
    )
    return ranked[:top_n]


def format_reranked_row(rank: int, row: dict[str, str], score: float) -> str:
    """Format a reranked question row, including its composite rerank score."""
    title      = _col(row, "Title", "Problem", "Question") or next(iter(row.values()), "Unknown")
    difficulty = _col(row, "Difficulty", "Level")
    frequency  = _col(row, "Frequency", "Freq")
    acceptance = _col(row, "Acceptance Rate", "Acceptance", "acceptance_rate")
    topics     = _col(row, "Topics", "Topic", "Tags", "Categories")
    link       = _col(row, "Link", "URL", "url", "Leetcode", "LeetCode Link")

    badge = f"  #{rank:2}  [{score:.3f}]  {title}"
    if difficulty:
        badge += f"  [{difficulty}]"
    if frequency:
        badge += f"  | Freq: {frequency}"
    if acceptance:
        badge += f"  | Acc: {acceptance}"

    extras = []
    if topics:
        extras.append(f"         📌 Topics: {topics}")
    if link and link.startswith("http"):
        extras.append(f"         🔗 {link}")

    return "\n".join([badge] + extras)


# ─── Public tool functions ───────────────────────────────────────────────────

async def tool_list_companies() -> str:
    """Return a sorted list of all company folders in the repo."""
    contents = await fetch_github_contents("")
    companies = sorted(
        item["name"] for item in contents if item.get("type") == "dir"
    )
    lines = [f"Available Companies ({len(companies)} total):\n"]
    lines += companies
    return "\n".join(lines)


async def tool_get_interview_questions(
    company: str,
    query: str = "",
    offset: int = 0,
    limit: int = 10,
    difficulty_filter: str = "",
    raw_table: bool = False,
) -> str:
    """
    Fetch all CSV question files for a company, rerank them, and return a paginated slice.
    Args:
        company:          Company name (case-insensitive).
        query:            Optional topic/focus to guide semantic reranking.
        offset:           Start index (0-based) for pagination.
        limit:            Number of questions to return (default 10).
        difficulty_filter: Restrict pool before ranking — 'easy', 'medium', 'hard', or '' for all.
        raw_table:        If True, return only a table of Difficulty, Title, Frequency, Acceptance Rate, Link, Topics.
    """
    resolved = company
    try:
        dir_items = await fetch_github_contents(company)
    except httpx.HTTPStatusError:
        all_items = await fetch_github_contents("")
        match = next(
            (
                item for item in all_items
                if item.get("type") == "dir"
                and item["name"].lower() == company.lower()
            ),
            None,
        )
        if not match:
            return (
                f'Company "{company}" not found in the repository.\n'
                "Use list_companies to see all available companies."
            )
        resolved = match["name"]
        dir_items = await fetch_github_contents(match["name"])

    csv_files = [
        f for f in dir_items
        if f.get("type") == "file"
        and f["name"].lower().endswith(".csv")
        and f.get("download_url")
    ]

    if not csv_files:
        return f'No question CSV files found for "{resolved}".'

    # ── Aggregate all rows across every CSV file ──────────────────────────
    all_rows: list[dict[str, str]] = []
    for f in csv_files:
        try:
            raw = await fetch_raw(f["download_url"])
            all_rows.extend(parse_csv(raw))
        except Exception:
            pass

    if not all_rows:
        return f'Could not load any questions for "{resolved}".'

    # ── Deduplicate by title (keep first occurrence) ──────────────────────
    seen: set[str] = set()
    unique_rows: list[dict[str, str]] = []
    for row in all_rows:
        title = _col(row, "Title", "Problem", "Question").strip().lower()
        if title and title not in seen:
            seen.add(title)
            unique_rows.append(row)

    # ── Rerank and paginate ──────────────────────────────────────────────
    ranked = await rerank(
        unique_rows,
        query=query,
        top_n=offset + limit,
        difficulty_filter=difficulty_filter,
    )
    page = ranked[offset:offset+limit]

    if raw_table:
        # Output as a markdown table with only the requested columns, no extra text
        header = "| # | Difficulty | Title | Frequency | Acceptance Rate | Link | Topics |\n"
        header += "|---|------------|-------|-----------|-----------------|------|--------|\n"
        lines = []
        for i, (row, _) in enumerate(page, start=offset+1):
            title = _col(row, "Title", "Problem", "Question") or next(iter(row.values()), "Unknown")
            difficulty = _col(row, "Difficulty", "Level")
            frequency = _col(row, "Frequency", "Freq")
            acceptance = _col(row, "Acceptance Rate", "Acceptance", "acceptance_rate")
            link = _col(row, "Link", "URL", "url", "Leetcode", "LeetCode Link")
            topics = _col(row, "Topics", "Topic", "Tags", "Categories")
            link_md = f"[LeetCode]({link})" if link and link.startswith("http") else ""
            lines.append(f"| {i} | {difficulty} | {title} | {frequency} | {acceptance} | {link_md} | {topics} |")
        return header + "\n".join(lines)

    # ── Format output (default: summary + pretty list) ───────────────────
    mode = "semantic + RRF" if query.strip() else "RRF"
    header_lines = [
        f"# Top {len(page)} Interview Questions — {resolved}",
        f"  Reranker : {mode}",
        f"  Pool     : {len(unique_rows)} unique questions (across {len(csv_files)} CSV files)",
    ]
    if difficulty_filter.strip():
        header_lines.append(f"  Filter   : difficulty = {difficulty_filter.strip().title()}")
    if query:
        header_lines.append(f"  Query    : \"{query}\"")
    header_lines.append("")

    rows_formatted = [
        format_reranked_row(i + offset + 1, row, score)
        for i, (row, score) in enumerate(page)
    ]

    return "\n".join(header_lines) + "\n".join(rows_formatted)
