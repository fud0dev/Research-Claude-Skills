#!/usr/bin/env python3
"""Discover Claude Skills on GitHub, curate with AI, and update data/skills.json."""

import json
import os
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

SEARCH_QUERIES = [
    "topic:claude-skills",
    "topic:claude-code-skills",
    "filename:SKILL.md claude",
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


def discover_repos() -> list[dict]:
    seen = {}
    for query in SEARCH_QUERIES:
        encoded = urllib.parse.quote(query)
        url = f"https://api.github.com/search/repositories?q={encoded}&sort=updated&per_page=20"
        data, _ = http_get_json(url, github_headers())
        if not data or "items" not in data:
            continue
        for item in data["items"]:
            seen[item["full_name"]] = item
    return list(seen.values())


def main() -> None:
    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    existing_data = json.loads(DATA_PATH.read_text(encoding="utf-8"))
    by_repo = {s["repo"]: s for s in existing_data.get("skills", [])}

    # 1. Refresh & prune existing entries
    pruned_count = 0
    for repo in list(by_repo.keys()):
        entry = by_repo[repo]
        info, status_code = http_get_json(
            f"https://api.github.com/repos/{repo}", github_headers()
        )

        # Repo deleted/renamed (404/410) -> increment failure counter
        if status_code in (404, 410):
            entry["failed_checks"] = entry.get("failed_checks", 0) + 1
            if entry["failed_checks"] >= MAX_FAILED_CHECKS:
                print(f"Pruning dead repo ({status_code}): {repo}")
                del by_repo[repo]
                pruned_count += 1
            continue

        if info:
            entry["stars"] = info.get("stargazers_count", entry.get("stars", 0))
            entry["last_updated"] = info.get("pushed_at", entry.get("last_updated", now_iso))
            entry["status"] = "archived" if info.get("archived") else "active"

            # Verify SKILL.md URL still exists
            skill_url = entry.get("skill_md_url")
            if skill_url:
                ok, md_code = url_is_reachable(skill_url)
                if ok:
                    entry["failed_checks"] = 0
                elif md_code in (404, 410):
                    entry["failed_checks"] = entry.get("failed_checks", 0) + 1
                    if entry["failed_checks"] >= MAX_FAILED_CHECKS:
                        print(f"Pruning skill with missing SKILL.md ({md_code}): {repo}")
                        del by_repo[repo]
                        pruned_count += 1

    # 2. Discover new candidates
    for item in discover_repos():
        full_name = item["full_name"]
        if full_name in by_repo:
            continue

        default_branch = item.get("default_branch", "main")
        raw_skill_url = f"https://raw.githubusercontent.com/{full_name}/{default_branch}/SKILL.md"
        skill_text = http_get_text(raw_skill_url)
        if not skill_text:
            raw_readme_url = f"https://raw.githubusercontent.com/{full_name}/{default_branch}/README.md"
            skill_text = http_get_text(raw_readme_url) or ""

        ai_meta = classify_with_ai(full_name, item.get("description") or "", skill_text)
        if ai_meta and not ai_meta.get("is_valid_skill", True):
            continue

        by_repo[full_name] = {
            "id": full_name.replace("/", "-").lower(),
            "name": (ai_meta or {}).get("name") or item["name"],
            "repo": full_name,
            "author": item["owner"]["login"],
            "url": item["html_url"],
            "skill_md_url": raw_skill_url,
            "summary": (ai_meta or {}).get("summary") or (item.get("description") or "Claude Skill repository."),
            "category": (ai_meta or {}).get("category") or "Other",
            "tags": (ai_meta or {}).get("tags") or item.get("topics", [])[:4],
            "requirements": (ai_meta or {}).get("requirements") or ["None"],
            "stars": item.get("stargazers_count", 0),
            "first_seen": now_iso,
            "last_updated": item.get("pushed_at", now_iso),
            "status": "archived" if item.get("archived") else "active",
            "failed_checks": 0,
            "preview_snippet": skill_text[:400] if skill_text else "",
        }

    skills_list = sorted(by_repo.values(), key=lambda x: x.get("stars", 0), reverse=True)
    output = {
        "metadata": {
            "last_updated": now_iso,
            "total_skills": len(skills_list),
            "last_pruned_count": pruned_count,
            "update_interval_days": 3,
        },
        "skills": skills_list,
    }
    DATA_PATH.write_text(json.dumps(output, indent=2) + "\n", encoding="utf-8")
    print(f"Updated {len(skills_list)} skills (pruned {pruned_count}) at {now_iso}")


if __name__ == "__main__":
    main()
