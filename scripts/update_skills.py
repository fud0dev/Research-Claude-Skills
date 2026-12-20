#!/usr/bin/env python3
"""Discover Claude Skills on GitHub, curate with AI, and update data/skills.json."""

import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

DATA_PATH = Path(__file__).resolve().parent.parent / "data" / "skills.json"
GITHUB_TOKEN = os.getenv("GITHUB_TOKEN", "")
AI_API_KEY = os.getenv("AI_API_KEY") or GITHUB_TOKEN
AI_BASE_URL = os.getenv("AI_BASE_URL", "https://api.groq.com/openai/v1").rstrip("/")
AI_MODEL = os.getenv("AI_MODEL", "llama-3.3-70b-versatile")
MAX_FAILED_CHECKS = 2
MAX_NEW_PER_RUN = 30

SEARCH_QUERIES = [
    "topic:claude-skills",
    "topic:claude-code-skills",
    "topic:claude-code",
    "topic:agent-skills",
    "topic:anthropic-skills",
    '"claude skill" in:name,description stars:>2',
    '"SKILL.md" claude in:readme stars:>2',
]

CATEGORIES = [
    "Research",
    "Coding & DevOps",
    "Security & OSINT",
    "Data & Documents",
    "Writing & Productivity",
    "Other",
]


def http_get_json(url: str, headers: dict | None = None) -> tuple[dict | None, int | None]:
    req = urllib.request.Request(url, headers=headers or {})
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            return json.loads(resp.read().decode("utf-8")), resp.status
    except urllib.error.HTTPError as err:
        print(f"HTTP {err.code} for {url}")
        return None, err.code
    except (urllib.error.URLError, json.JSONDecodeError) as err:
        print(f"GET failed for {url}: {err}")
        return None, None


def url_is_reachable(url: str) -> tuple[bool, int | None]:
    """Check if a raw SKILL.md URL still exists (HTTP 200)."""
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "research-claude-skills-bot"},
        method="HEAD",
    )
    try:
        with urllib.request.urlopen(req, timeout=12) as resp:
            return resp.status == 200, resp.status
    except urllib.error.HTTPError as err:
        return False, err.code
    except urllib.error.URLError:
        return False, None


def http_get_text(url: str) -> str | None:
    req = urllib.request.Request(url, headers={"User-Agent": "research-claude-skills-bot"})
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            return resp.read().decode("utf-8", errors="replace")
    except urllib.error.URLError:
        return None


def github_headers() -> dict:
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "research-claude-skills-bot",
    }
    if GITHUB_TOKEN:
        headers["Authorization"] = f"Bearer {GITHUB_TOKEN}"
    return headers


def extract_json(text: str) -> dict:
    cleaned = text.strip()
    if cleaned.startswith("```"):
        lines = cleaned.splitlines()
        cleaned = "\n".join(lines[1:-1] if lines[-1].strip() == "```" else lines[1:]).strip()
    return json.loads(cleaned)


def classify_with_ai(repo_name: str, description: str, skill_text: str) -> dict | None:
    """Use Llama 3 (via GitHub Models or OpenAI-compatible API) to validate and categorize a skill."""
    if not AI_API_KEY:
        return None

    prompt = (
        "You are curating a directory of Claude Skills.\n"
        f"Repository: {repo_name}\n"
        f"GitHub Description: {description}\n"
        f"SKILL.md / README excerpt:\n{skill_text[:2500]}\n\n"
        "Return ONLY valid JSON (no markdown, no explanation) with keys:\n"
        '- "is_valid_skill": boolean (false if empty, spam, or unrelated)\n'
        '- "name": short clean title (2-5 words)\n'
        '- "summary": concise 1-2 sentence English description\n'
        f'- "category": one of {CATEGORIES}\n'
        '- "tags": list of 2-5 lowercase tags\n'
        '- "requirements": subset of ["None", "CLI", "MCP", "Python", "Node", "API Key"]\n'
    )

    payload = json.dumps({
        "model": AI_MODEL,
        "messages": [{"role": "user", "content": prompt}],
        "temperature": 0.2,
    }).encode("utf-8")

    req = urllib.request.Request(
        f"{AI_BASE_URL}/chat/completions",
        data=payload,
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {AI_API_KEY}",
        },
        method="POST",
    )

    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            body = json.loads(resp.read().decode("utf-8"))
            content = body["choices"][0]["message"]["content"]
            return extract_json(content)
    except Exception as err:
        print(f"AI classification failed for {repo_name}: {err}")
        return None


def discover_candidates() -> list[dict]:
    """Discover skill candidates from GitHub repository search and SKILL.md code search."""
    candidates = {}

    # 1. Repository search across Claude/Agent skill topics & keywords
    for query in SEARCH_QUERIES:
        encoded = urllib.parse.quote(query)
        url = f"https://api.github.com/search/repositories?q={encoded}&sort=updated&per_page=30"
        data, _ = http_get_json(url, github_headers())
        if not data or "items" not in data:
            continue
        for item in data["items"]:
            full_name = item["full_name"]
            branch = item.get("default_branch", "main")
            skill_url = f"https://raw.githubusercontent.com/{full_name}/{branch}/SKILL.md"
            candidates[skill_url] = {
                "repo": full_name,
                "author": item["owner"]["login"],
                "html_url": item["html_url"],
                "skill_md_url": skill_url,
                "fallback_readme_url": f"https://raw.githubusercontent.com/{full_name}/{branch}/README.md",
                "default_name": item["name"],
                "description": item.get("description") or "",
                "topics": item.get("topics", []),
                "stars": item.get("stargazers_count", 0),
                "pushed_at": item.get("pushed_at"),
                "archived": bool(item.get("archived")),
            }

    # 2. Code search for SKILL.md files (captures monorepos & nested skills; requires GITHUB_TOKEN)
    if GITHUB_TOKEN:
        code_url = "https://api.github.com/search/code?q=filename:SKILL.md&per_page=50"
        code_data, _ = http_get_json(code_url, github_headers())
        if code_data and "items" in code_data:
            for item in code_data["items"]:
                repo_info = item.get("repository", {})
                full_name = repo_info.get("full_name")
                path = item.get("path", "SKILL.md")
                if not full_name:
                    continue
                branch = repo_info.get("default_branch", "main")
                skill_url = f"https://raw.githubusercontent.com/{full_name}/{branch}/{path}"
                folder_url = item.get("html_url", repo_info.get("html_url", ""))
                parent_dir = Path(path).parent.name
                default_name = parent_dir if parent_dir and parent_dir != "." else repo_info.get("name", full_name)
                candidates[skill_url] = {
                    "repo": full_name,
                    "author": repo_info.get("owner", {}).get("login", full_name.split("/")[0]),
                    "html_url": folder_url,
                    "skill_md_url": skill_url,
                    "fallback_readme_url": None,
                    "default_name": default_name,
                    "description": repo_info.get("description") or "",
                    "topics": [],
                    "stars": repo_info.get("stargazers_count", 0),
                    "pushed_at": None,
                    "archived": bool(repo_info.get("archived")),
                }

    return list(candidates.values())


def main() -> None:
    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    existing_data = json.loads(DATA_PATH.read_text(encoding="utf-8"))
    by_key = {(s.get("skill_md_url") or s["repo"]): s for s in existing_data.get("skills", [])}
    repo_cache: dict[str, tuple[dict | None, int | None]] = {}

    def get_repo_cached(repo_name: str) -> tuple[dict | None, int | None]:
        if repo_name not in repo_cache:
            repo_cache[repo_name] = http_get_json(
                f"https://api.github.com/repos/{repo_name}", github_headers()
            )
        return repo_cache[repo_name]

    # 1. Refresh & prune existing entries
    pruned_count = 0
    for key in list(by_key.keys()):
        entry = by_key[key]
        repo = entry["repo"]
        info, status_code = get_repo_cached(repo)

        if status_code in (404, 410):
            entry["failed_checks"] = entry.get("failed_checks", 0) + 1
            if entry["failed_checks"] >= MAX_FAILED_CHECKS:
                print(f"Pruning dead repo ({status_code}): {repo}")
                del by_key[key]
                pruned_count += 1
            continue

        if info:
            entry["stars"] = info.get("stargazers_count", entry.get("stars", 0))
            entry["last_updated"] = info.get("pushed_at", entry.get("last_updated", now_iso))
            entry["status"] = "archived" if info.get("archived") else "active"

            skill_url = entry.get("skill_md_url")
            if skill_url:
                ok, md_code = url_is_reachable(skill_url)
                if ok:
                    entry["failed_checks"] = 0
                elif md_code in (404, 410):
                    entry["failed_checks"] = entry.get("failed_checks", 0) + 1
                    if entry["failed_checks"] >= MAX_FAILED_CHECKS:
                        print(f"Pruning skill with missing SKILL.md ({md_code}): {skill_url}")
                        del by_key[key]
                        pruned_count += 1

    # 2. Discover new candidates (capped per run to respect Groq/GitHub rate limits)
    added_count = 0
    for cand in discover_candidates():
        if added_count >= MAX_NEW_PER_RUN:
            break

        skill_url = cand["skill_md_url"]
        if skill_url in by_key:
            continue

        skill_text = http_get_text(skill_url)
        if not skill_text and cand.get("fallback_readme_url"):
            skill_text = http_get_text(cand["fallback_readme_url"]) or ""
        if not skill_text:
            continue

        # Enrich stars/pushed_at if discovered via code search
        if not cand.get("pushed_at"):
            info, _ = get_repo_cached(cand["repo"])
            if info:
                cand["stars"] = info.get("stargazers_count", cand["stars"])
                cand["pushed_at"] = info.get("pushed_at")
                cand["archived"] = bool(info.get("archived"))

        ai_meta = classify_with_ai(cand["repo"], cand["description"], skill_text)
        time.sleep(1.5)  # Gentle pacing for Groq free tier
        if ai_meta and not ai_meta.get("is_valid_skill", True):
            continue

        slug = urllib.parse.urlparse(skill_url).path.strip("/").replace("/", "-").lower()
        by_key[skill_url] = {
            "id": slug[:80],
            "name": (ai_meta or {}).get("name") or cand["default_name"],
            "repo": cand["repo"],
            "author": cand["author"],
            "url": cand["html_url"],
            "skill_md_url": skill_url,
            "summary": (ai_meta or {}).get("summary") or (cand["description"] or "Claude Skill repository."),
            "category": (ai_meta or {}).get("category") or "Other",
            "tags": (ai_meta or {}).get("tags") or cand["topics"][:4],
            "requirements": (ai_meta or {}).get("requirements") or ["None"],
            "stars": cand["stars"],
            "first_seen": now_iso,
            "last_updated": cand["pushed_at"] or now_iso,
            "status": "archived" if cand["archived"] else "active",
            "failed_checks": 0,
            "preview_snippet": skill_text[:400],
        }
        added_count += 1

    skills_list = sorted(by_key.values(), key=lambda x: x.get("stars", 0), reverse=True)
    output = {
        "metadata": {
            "last_updated": now_iso,
            "total_skills": len(skills_list),
            "last_added_count": added_count,
            "last_pruned_count": pruned_count,
            "update_interval_days": 3,
        },
        "skills": skills_list,
    }
    DATA_PATH.write_text(json.dumps(output, indent=2) + "\n", encoding="utf-8")
    print(f"Updated {len(skills_list)} skills (+{added_count} added, -{pruned_count} pruned) at {now_iso}")


if __name__ == "__main__":
    main()
