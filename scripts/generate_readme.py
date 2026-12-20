#!/usr/bin/env python3
"""Regenerate README.md from data/skills.json."""

import json
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_PATH = ROOT / "data" / "skills.json"
README_PATH = ROOT / "README.md"


def main() -> None:
    data = json.loads(DATA_PATH.read_text(encoding="utf-8"))
    skills = [s for s in data.get("skills", []) if s.get("status") != "archived"]
    meta = data.get("metadata", {})

    grouped = defaultdict(list)
    for s in skills:
        grouped[s.get("category", "Other")].append(s)

    lines = [
        "# Research Claude Skills",
        "",
        "An AI-curated directory of Claude Skills on GitHub, automatically updated every **3 days**. Built by [fud0dev](https://github.com/fud0dev).",
        "",
        f"- **Total active skills:** {len(skills)}",
        f"- **Last synced:** `{meta.get('last_updated', '—')}`",
        "- **Web Directory:** Enable GitHub Pages on `main` (`/root`) to browse with search & filters.",
        "",
        "---",
        "",
    ]

    for category in sorted(grouped.keys()):
        lines.append(f"## {category}")
        lines.append("")
        for s in sorted(grouped[category], key=lambda x: x.get("stars", 0), reverse=True):
            reqs = ", ".join(s.get("requirements", [])) or "None"
            lines.append(
                f"- **[{s['name']}]({s['url']})** (`★ {s.get('stars', 0)}`, `{reqs}`) — {s['summary']}"
            )
        lines.append("")

    README_PATH.write_text("\n".join(lines), encoding="utf-8")
    print(f"Generated README.md with {len(skills)} active skills.")


if __name__ == "__main__":
    main()
