#!/usr/bin/env python3
"""Collect public GitHub profile data and render custom profile SVG panels."""

from __future__ import annotations

import json
import os
import re
import sys
import tempfile
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / ".github" / "profile-projects.json"
OUTPUT = ROOT / "assets" / "profile"
USERNAME = os.environ.get("GITHUB_USERNAME", "dvsalmah")
TOKEN = os.environ.get("GITHUB_TOKEN", "")
API = "https://api.github.com"

COLORS = {
    "cyan": "#22d3ee",
    "green": "#34d399",
    "muted": "#94a3b8",
    "text": "#e2e8f0",
    "panel": "#0b1120",
    "panel_light": "#f8fafc",
    "border": "#1e293b",
    "border_light": "#dbe3ee",
    "track": "#1e293b",
    "track_light": "#e2e8f0",
    "levels": ["#172033", "#0d4935", "#087f50", "#10b981", "#6ee7b7"],
}


def escape(value: Any) -> str:
    text = str(value if value is not None else "")
    return (text.replace("&", "&amp;").replace("<", "&lt;")
            .replace(">", "&gt;").replace('"', "&quot;").replace("'", "&apos;"))


def api(path: str) -> Any:
    request = urllib.request.Request(
        f"{API}{path}",
        headers={
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "profile-readme-generator",
            **({"Authorization": f"Bearer {TOKEN}"} if TOKEN else {}),
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            return json.load(response)
    except urllib.error.HTTPError as error:
        body = error.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"GitHub API {error.code} for {path}: {body[:500]}") from error


def gql(query: str, variables: dict[str, Any]) -> dict[str, Any]:
    payload = json.dumps({"query": query, "variables": variables}).encode()
    request = urllib.request.Request(
        "https://api.github.com/graphql", data=payload,
        headers={
            "Accept": "application/vnd.github+json",
            "Content-Type": "application/json",
            "User-Agent": "profile-readme-generator",
            **({"Authorization": f"Bearer {TOKEN}"} if TOKEN else {}),
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            result = json.load(response)
    except urllib.error.HTTPError as error:
        body = error.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"GitHub GraphQL API {error.code}: {body[:500]}") from error
    if result.get("errors"):
        raise RuntimeError(f"GitHub GraphQL errors: {result['errors']}")
    return result["data"]


def fetch_profile() -> dict[str, Any]:
    user = api(f"/users/{urllib.parse.quote(USERNAME)}")
    repos: list[dict[str, Any]] = []
    page = 1
    while True:
        batch = api(f"/users/{urllib.parse.quote(USERNAME)}/repos?per_page=100&page={page}&type=owner&sort=updated")
        repos.extend(batch)
        if len(batch) < 100:
            break
        page += 1
    repos = [repo for repo in repos if not repo.get("fork") and not repo.get("archived")]
    lang_bytes: Counter[str] = Counter()
    for repo in repos:
        if repo.get("language") is None:
            continue
        for language, size in api(f"/repos/{repo['full_name']}/languages").items():
            lang_bytes[language] += size

    today = date.today()
    start = today - timedelta(days=364)
    query = """
    query($login: String!, $from: DateTime!, $to: DateTime!) {
      user(login: $login) {
        contributionsCollection(from: $from, to: $to) {
          contributionCalendar {
            totalContributions
            weeks { contributionDays { date contributionCount } }
          }
        }
      }
    }
    """
    collected = gql(query, {
        "login": USERNAME,
        "from": datetime.combine(start, datetime.min.time(), timezone.utc).isoformat(),
        "to": datetime.combine(today, datetime.max.time(), timezone.utc).isoformat(),
    })
    user_node = collected.get("user")
    if not user_node:
        raise RuntimeError(f"Could not retrieve contribution collection for {USERNAME}")
    calendar = user_node["contributionsCollection"]["contributionCalendar"]
    days = [
        day for week in calendar["weeks"] for day in week["contributionDays"]
        if start.isoformat() <= day["date"] <= today.isoformat()
    ]
    if not days:
        raise RuntimeError("GitHub returned an empty contribution calendar")

    projects = json.loads(CONFIG.read_text())
    selected = []
    for item in projects["projects"]:
        repo = api(f"/repos/{item['repo']}")
        selected.append({**item, "name": repo["name"], "url": repo["html_url"],
                         "description": repo.get("description") or item["summary"],
                         "language": repo.get("language") or "—", "stars": repo.get("stargazers_count", 0),
                         "homepage": repo.get("homepage")})

    return {
        "profile": user,
        "repos": repos,
        "languages": lang_bytes,
        "contributions": calendar["totalContributions"],
        "days": days,
        "projects": selected,
        "period_start": start.isoformat(),
        "period_end": today.isoformat(),
    }


def palette(dark: bool) -> dict[str, str]:
    return {
        "bg": COLORS["panel"] if dark else COLORS["panel_light"],
        "border": COLORS["border"] if dark else COLORS["border_light"],
        "text": COLORS["text"] if dark else "#172033",
        "muted": COLORS["muted"] if dark else "#64748b",
        "track": COLORS["track"] if dark else COLORS["track_light"],
    }


def svg_doc(width: int, height: int, title: str, body: str, dark: bool) -> str:
    p = palette(dark)
    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}" role="img" aria-labelledby="title desc">
<title id="title">{escape(title)}</title><desc id="desc">Live GitHub profile data for {escape(USERNAME)}.</desc>
<style>text{{font-family:ui-monospace,SFMono-Regular,Consolas,monospace}} .label{{font-size:11px;letter-spacing:2px;fill:{COLORS['cyan']}}} .value{{fill:{p['text']}}} .muted{{fill:{p['muted']}}}</style>
<rect x=".5" y=".5" width="{width-1}" height="{height-1}" rx="18" fill="{p['bg']}" stroke="{p['border']}"/>
{body}</svg>'''


def panel_identity(data: dict[str, Any], dark: bool) -> str:
    profile = data["profile"]
    p = palette(dark)
    followers = profile.get("followers", 0)
    repos_owned = len(data["repos"])
    stars = sum(repo.get("stargazers_count", 0) for repo in data["repos"])
    title = escape(profile.get("name") or profile["login"])
    bio = escape(profile.get("bio") or "No public bio set")
    initials = escape("".join(part[0] for part in title.split()[:2]).upper() or "?")
    body = f'''<text x="28" y="34" class="label">PILOT / {escape(profile['login'].upper())}</text>
<text x="28" y="78" class="value" font-size="29" font-weight="700">{title}</text>
<text x="28" y="104" class="muted" font-size="14">{bio[:90]}</text>
<text x="28" y="146" class="muted" font-size="12">{followers} followers  ·  {repos_owned} public owned repos  ·  {stars} stars on owned repos</text>
<circle cx="480" cy="80" r="39" fill="{p['track']}" stroke="{COLORS['cyan']}" stroke-width="3"/>
<text x="480" y="89" text-anchor="middle" class="value" font-size="25" font-weight="700">{initials}</text>
<text x="28" y="184" class="label">PROFILE DATA VIA GITHUB API</text>'''
    # palette is referenced explicitly here to keep theme switches self-contained.
    del p
    return svg_doc(544, 210, f"Pilot profile: {title}", body, dark)


def panel_projects(data: dict[str, Any], dark: bool) -> str:
    p = palette(dark)
    projects = data["projects"]
    row_h = 69
    height = 86 + row_h * max(1, len(projects))
    body = f'<text x="24" y="34" class="label">PROJECT FLIGHT DECK · {len(projects)} CURATED</text>'
    for index, project in enumerate(projects):
        y = 69 + index * row_h
        name = escape(project["name"])
        category = escape(project["category"])
        description = escape(project["description"])
        language = escape(project["language"])
        stars = project["stars"]
        body += f'''<a href="{escape(project['url'])}" target="_blank"><text x="24" y="{y}" class="value" font-size="14" font-weight="700">{index+1:02d}  {name[:32]}</text></a>
<text x="24" y="{y+19}" class="label" font-size="9">{category}</text>
<text x="24" y="{y+39}" class="muted" font-size="11">{description[:72]}</text>
<text x="510" y="{y}" text-anchor="end" class="muted" font-size="11">★ {stars} · {language}</text>
<line x1="24" y1="{y+52}" x2="520" y2="{y+52}" stroke="{p['border']}"/>'''
    return svg_doc(544, height, "Curated GitHub projects", body, dark)


def panel_languages(data: dict[str, Any], dark: bool) -> str:
    p = palette(dark)
    languages: Counter[str] = Counter(data["languages"])
    total = sum(languages.values())
    if not total:
        raise RuntimeError("No language byte totals returned for eligible owned repositories")
    entries = languages.most_common(6)
    height = 86 + 42 * len(entries)
    body = '<text x="24" y="34" class="label">LANGUAGE SIGNAL · OWNED NON-FORK REPOSITORIES</text>'
    colors = ["#38bdf8", "#a78bfa", "#f97316", "#facc15", "#34d399", "#fb7185"]
    for index, (language, size) in enumerate(entries):
        y = 67 + index * 42
        pct = size * 100 / total
        bar_w = 325 * pct / 100
        body += f'''<text x="24" y="{y+4}" class="value" font-size="12">{escape(language)}</text>
<rect x="155" y="{y-8}" width="325" height="12" rx="6" fill="{p['track']}"/>
<rect x="155" y="{y-8}" width="{bar_w:.2f}" height="12" rx="6" fill="{colors[index % len(colors)]}"/>
<text x="510" y="{y+4}" text-anchor="end" class="muted" font-size="11">{pct:.1f}%</text>'''
    body += f'<text x="24" y="{height-16}" class="muted" font-size="10">Based on {len(data["repos"])} non-fork, non-archived owned repositories · GitHub language byte totals</text>'
    return svg_doc(544, height, "Programming language distribution", body, dark)


def panel_contributions(data: dict[str, Any], dark: bool) -> str:
    p = palette(dark)
    days = data["days"]
    max_count = max((day["contributionCount"] for day in days), default=0)
    thresholds = [0, 1, max(2, round(max_count * .25)), max(3, round(max_count * .5)), max(4, round(max_count * .75))]
    levels = COLORS["levels"] if dark else ["#e2e8f0", "#bbf7d0", "#4ade80", "#16a34a", "#166534"]
    cell, gap, left, top = 7.4, 2, 25, 82
    available = 494
    col_gap = gap
    cell_w = (available - 52 * col_gap) / 53
    body = f'''<text x="24" y="34" class="label">FLIGHT LOG · LAST 365 DAYS</text>
<text x="24" y="60" class="value" font-size="17" font-weight="700">{data['contributions']:,} contributions</text>
<text x="520" y="60" text-anchor="end" class="muted" font-size="10">{data['period_start']} — {data['period_end']}</text>'''
    for day in days:
        dt = date.fromisoformat(day["date"])
        # Calendar API is Sunday-first within each week; place weeks left-to-right.
        week_start = date.fromisoformat(data["period_start"])
        first_sunday = week_start - timedelta(days=(week_start.weekday() + 1) % 7)
        week = (dt - first_sunday).days // 7
        weekday = (dt.weekday() + 1) % 7
        count = day["contributionCount"]
        if count == 0:
            level = 0
        elif count < thresholds[2]:
            level = 1
        elif count < thresholds[3]:
            level = 2
        elif count < thresholds[4]:
            level = 3
        else:
            level = 4
        x = left + week * (cell_w + col_gap)
        y = top + weekday * (cell + 3)
        body += f'<rect x="{x:.2f}" y="{y}" width="{cell_w:.2f}" height="{cell}" rx="2" fill="{levels[level]}" aria-label="{dt.isoformat()}: {count} contributions"><title>{dt.isoformat()}: {count} contributions</title></rect>'
    peak = max(days, key=lambda day: day["contributionCount"])
    active = sum(day["contributionCount"] > 0 for day in days)
    ordered_days = sorted(days, key=lambda day: day["date"])
    best_streak = current_streak = running_streak = 0
    previous_date: date | None = None
    for day in ordered_days:
        contribution_date = date.fromisoformat(day["date"])
        if day["contributionCount"] > 0:
            running_streak = running_streak + 1 if previous_date == contribution_date - timedelta(days=1) else 1
            best_streak = max(best_streak, running_streak)
        else:
            running_streak = 0
        previous_date = contribution_date
    streak_days = {date.fromisoformat(day["date"]): day["contributionCount"] > 0 for day in days}
    cursor = date.fromisoformat(data["period_end"])
    if not streak_days.get(cursor, False):
        cursor -= timedelta(days=1)
    while streak_days.get(cursor, False):
        current_streak += 1
        cursor -= timedelta(days=1)
    body += f'''<text x="24" y="{top+7*13+23}" class="muted" font-size="10">{active} active days · current run {current_streak}d · best run {best_streak}d</text>
<text x="520" y="{top+7*13+23}" text-anchor="end" class="muted" font-size="10">Peak {peak['contributionCount']} · {peak['date']}</text>'''
    return svg_doc(544, 220, "GitHub contribution heatmap and flight log", body, dark)


def build_pair(name: str, render: Any, data: dict[str, Any]) -> dict[str, str]:
    return {
        f"{name}-{theme}.svg": render(data, dark)
        for theme, dark in (("dark", True), ("light", False))
    }


def main() -> None:
    data = fetch_profile()
    if not data["projects"]:
        raise RuntimeError("No curated projects could be retrieved; refusing to publish empty project panel")
    panels: dict[str, str] = {}
    panels.update(build_pair("pilot", panel_identity, data))
    panels.update(build_pair("projects", panel_projects, data))
    panels.update(build_pair("languages", panel_languages, data))
    panels.update(build_pair("flight-log", panel_contributions, data))
    OUTPUT.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=OUTPUT) as staging:
        staged = Path(staging)
        for filename, content in panels.items():
            (staged / filename).write_text(content, encoding="utf-8")
        for filename in panels:
            (staged / filename).replace(OUTPUT / filename)
    print(f"Generated 8 profile SVGs for {USERNAME}; {data['contributions']} contributions in the last year.")


if __name__ == "__main__":
    main()
