#!/usr/bin/env python3
"""Collect public GitHub profile data and render Signal Run SVG panels."""

from __future__ import annotations

import base64
import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "assets" / "profile"
USERNAME = os.environ.get("GITHUB_USERNAME", "dvsalmah")
TOKEN = os.environ.get("GITHUB_TOKEN", "")
API = "https://api.github.com"

# Signal Run Dark Palette (matches GitSkins Pro Signal Run)
BG_CARD = "#060a14"
BG_SUBCARD = "#0c1324"
BORDER = "#162038"
TEXT_PRIMARY = "#f8fafc"
TEXT_MUTED = "#7c8ba1"
TEXT_DIM = "#4b5a73"
CYAN = "#f472b6"  # Pink-purple accent matching dealovaa.space
GOLD = "#eab308"
TRACK = "#161f33"
HEATMAP_COLORS = ["#11192c", "#0e4429", "#006d32", "#26a641", "#39d353"]

LANG_META: dict[str, tuple[str, str]] = {
    "Jupyter Notebook": ("#da5b0b", "JN"),
    "HTML": ("#e34c26", "H5"),
    "JavaScript": ("#f1e05a", "JS"),
    "TypeScript": ("#3178c6", "TS"),
    "PHP": ("#4f5d95", "PHP"),
    "Python": ("#3572a5", "PY"),
    "CSS": ("#563d7c", "CSS"),
    "Kotlin": ("#a97bff", "KT"),
    "Java": ("#b07219", "JV"),
    "Shell": ("#89e051", "SH"),
    "C++": ("#f34b7d", "C+"),
    "C": ("#555555", "C"),
    "Go": ("#00add8", "GO"),
    "Rust": ("#dea584", "RS"),
    "Dart": ("#00b4ab", "DT"),
    "Vue": ("#41b883", "VU"),
    "Blade": ("#f7523f", "BL"),
}

FONT_SANS = "-apple-system, BlinkMacSystemFont, 'Segoe UI', Helvetica, Arial, sans-serif"
FONT_MONO = "ui-monospace, SFMono-Regular, 'SF Mono', Menlo, Consolas, monospace"


def esc(value: Any) -> str:
    text = str(value if value is not None else "")
    return (
        text.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
        .replace("'", "&apos;")
    )


def trunc(text: str, max_len: int) -> str:
    text = (text or "").strip()
    if len(text) <= max_len:
        return text
    return text[: max_len - 3].rstrip() + "..."


def lang_color(lang: str) -> str:
    return LANG_META.get(lang, ("#64748b", lang[:2].upper()))[0]


def lang_abbr(lang: str) -> str:
    return LANG_META.get(lang, ("#64748b", lang[:2].upper()))[1]


def api_get(path: str) -> Any:
    req = urllib.request.Request(
        f"{API}{path}",
        headers={
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "signal-run-profile-generator",
            **({"Authorization": f"Bearer {TOKEN}"} if TOKEN else {}),
        },
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.load(resp)


def fetch_avatar_data_uri(url: str) -> str:
    if not url:
        return ""
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "signal-run-profile-generator"})
        with urllib.request.urlopen(req, timeout=20) as resp:
            data = resp.read()
            ctype = resp.headers.get("Content-Type", "image/png").split(";")[0]
            b64 = base64.b64encode(data).decode("ascii")
            return f"data:{ctype};base64,{b64}"
    except Exception:
        return ""


def gql(query: str, variables: dict[str, Any]) -> dict[str, Any]:
    payload = json.dumps({"query": query, "variables": variables}).encode()
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=payload,
        headers={
            "Accept": "application/vnd.github+json",
            "Content-Type": "application/json",
            "User-Agent": "signal-run-profile-generator",
            **({"Authorization": f"Bearer {TOKEN}"} if TOKEN else {}),
        },
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        result = json.load(resp)
    if result.get("errors"):
        raise RuntimeError(f"GraphQL errors: {result['errors']}")
    return result["data"]


def fetch_contributions_graphql(login: str) -> tuple[list[list[dict[str, Any]]], int]:
    today = date.today()
    start = today - timedelta(days=364)
    query = """
    query($login: String!, $from: DateTime!, $to: DateTime!) {
      user(login: $login) {
        contributionsCollection(from: $from, to: $to) {
          contributionCalendar {
            totalContributions
            weeks {
              contributionDays {
                date
                contributionCount
              }
            }
          }
        }
      }
    }
    """
    data = gql(
        query,
        {
            "login": login,
            "from": f"{start.isoformat()}T00:00:00Z",
            "to": f"{today.isoformat()}T23:59:59Z",
        },
    )
    cal = data["user"]["contributionsCollection"]["contributionCalendar"]
    weeks = [w["contributionDays"] for w in cal["weeks"]]
    return weeks, int(cal["totalContributions"])


def fetch_contributions_html_fallback(login: str) -> tuple[list[list[dict[str, Any]]], int]:
    """Fallback when GITHUB_TOKEN is not set locally: parse public contribution calendar."""
    url = f"https://github.com/users/{urllib.parse.quote(login)}/contributions"
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=20) as resp:
        html = resp.read().decode("utf-8", errors="replace")

    days: dict[str, int] = {}
    for m in re.finditer(r'data-date="(\d{4}-\d{2}-\d{2})"[^>]*data-level="(\d+)"', html):
        d_str, lvl = m.group(1), int(m.group(2))
        days[d_str] = lvl * 3 if lvl > 0 else 0

    total = sum(days.values())
    m_total = re.search(r"([\d,]+)\s+contributions?\s+in\s+the\s+last\s+year", html)
    if m_total:
        total = int(m_total.group(1).replace(",", ""))

    sorted_dates = sorted(days.keys())
    weeks: list[list[dict[str, Any]]] = []
    cur_week: list[dict[str, Any]] = []
    for d_str in sorted_dates:
        cur_week.append({"date": d_str, "contributionCount": days[d_str]})
        if len(cur_week) == 7:
            weeks.append(cur_week)
            cur_week = []
    if cur_week:
        weeks.append(cur_week)
    return weeks, total


def compute_streaks(weeks: list[list[dict[str, Any]]]) -> tuple[int, int]:
    flat = [d for w in weeks for d in w]
    best = 0
    cur = 0
    for d in flat:
        if d["contributionCount"] > 0:
            cur += 1
            best = max(best, cur)
        else:
            cur = 0

    # Current streak from the end (allow today to be 0 if yesterday > 0)
    current_run = 0
    idx = len(flat) - 1
    if idx >= 0 and flat[idx]["contributionCount"] == 0:
        idx -= 1
    while idx >= 0 and flat[idx]["contributionCount"] > 0:
        current_run += 1
        idx -= 1
    return current_run, best


def heat_level(count: int, max_count: int) -> int:
    if count <= 0:
        return 0
    if max_count <= 1:
        return 4
    ratio = count / max_count
    if ratio <= 0.25:
        return 1
    if ratio <= 0.5:
        return 2
    if ratio <= 0.75:
        return 3
    return 4


def collect_data() -> dict[str, Any]:
    user = api_get(f"/users/{urllib.parse.quote(USERNAME)}")
    repos: list[dict[str, Any]] = []
    page = 1
    while True:
        batch = api_get(
            f"/users/{urllib.parse.quote(USERNAME)}/repos?per_page=100&page={page}&type=owner&sort=updated"
        )
        repos.extend(batch)
        if len(batch) < 100:
            break
        page += 1

    owned_repos = [r for r in repos if not r.get("fork") and not r.get("archived")]
    total_stars = sum(int(r.get("stargazers_count", 0)) for r in owned_repos)

    lang_bytes: Counter[str] = Counter()
    for repo in owned_repos:
        if repo.get("language") is None:
            continue
        try:
            langs = api_get(f"/repos/{repo['full_name']}/languages")
            for k, v in langs.items():
                if k == "Jupyter Notebook":
                    continue
                lang_bytes[k] += v
        except Exception:
            pass

    if TOKEN:
        weeks, total_contributions = fetch_contributions_graphql(USERNAME)
    else:
        weeks, total_contributions = fetch_contributions_html_fallback(USERNAME)

    current_run, best_run = compute_streaks(weeks)

    # Top 6 missions sorted by stars desc, then pushed_at desc
    missions = sorted(
        owned_repos,
        key=lambda r: (int(r.get("stargazers_count", 0)), r.get("pushed_at", "")),
        reverse=True,
    )[:6]

    latest_repo = owned_repos[0]["name"] if owned_repos else USERNAME
    avatar_uri = fetch_avatar_data_uri(user.get("avatar_url", ""))

    return {
        "user": user,
        "avatar_uri": avatar_uri,
        "repo_count": len(owned_repos),
        "total_stars": total_stars,
        "followers": int(user.get("followers", 0)),
        "lang_bytes": lang_bytes,
        "weeks": weeks,
        "total_contributions": total_contributions,
        "current_run": current_run,
        "best_run": best_run,
        "missions": missions,
        "latest_repo": latest_repo,
        "year": date.today().year,
    }


def render_lang_badge(x: float, y: float, lang: str, size: int = 16) -> str:
    color = lang_color(lang)
    abbr = esc(lang_abbr(lang))
    fs = 7.5 if len(abbr) <= 2 else 6.0
    return (
        f'<rect x="{x}" y="{y}" width="{size}" height="{size}" rx="3.5" fill="{color}"/>'
        f'<text x="{x + size / 2}" y="{y + size / 2 + 2.5}" text-anchor="middle" '
        f'font-family="{FONT_MONO}" font-size="{fs}" font-weight="700" fill="#0b1120">{abbr}</text>'
    )


def render_signal_run_hero(data: dict[str, Any]) -> str:
    w, h = 840, 340
    weeks = data["weeks"][-42:]  # last 42 weeks for wide arcade grid
    max_c = max((d["contributionCount"] for wk in weeks for d in wk), default=1)

    grid_x, grid_y = 28, 56
    cell, gap = 14, 4.5
    num_cols = max(1, len(weeks))
    grid_cells = []
    for col_i, wk in enumerate(weeks):
        t_eat = col_i / max(1, num_cols - 1)
        t_after = min(0.999, t_eat + 0.018)
        for row_i, day in enumerate(wk[:7]):
            lvl = heat_level(day["contributionCount"], max_c)
            cx = grid_x + col_i * (cell + gap)
            cy = grid_y + row_i * (cell + gap)
            c_orig = HEATMAP_COLORS[lvl]
            c_empty = HEATMAP_COLORS[0]
            if lvl > 0 and 0.02 < t_eat < 0.98:
                anim = (
                    f'<animate attributeName="fill" '
                    f'values="{c_orig};{c_orig};{c_empty};{c_empty}" '
                    f'keyTimes="0;{t_eat:.3f};{t_after:.3f};1" '
                    f'dur="12s" repeatCount="indefinite"/>'
                )
                grid_cells.append(
                    f'<rect x="{cx:.1f}" y="{cy:.1f}" width="{cell}" height="{cell}" rx="3" fill="{c_orig}">{anim}</rect>'
                )
            else:
                grid_cells.append(
                    f'<rect x="{cx:.1f}" y="{cy:.1f}" width="{cell}" height="{cell}" rx="3" fill="{c_orig}"/>'
                )

    grid_w = len(weeks) * (cell + gap)
    ship_y = grid_y + 3 * (cell + gap) + cell / 2

    avatar_uri = data["avatar_uri"]
    avatar_el = (
        f'<image href="{avatar_uri}" x="-10" y="-10" width="20" height="20" clip-path="url(#ship-avatar-clip)"/>'
        if avatar_uri
        else '<circle cx="0" cy="0" r="10" fill="#22d3ee"/>'
    )

    # 4 Stat Cards
    stats = [
        ("LEVEL", str(data["year"])),
        ("REPOSITORIES", str(data["repo_count"])),
        ("BEST STREAK", f'{data["best_run"]} DAYS'),
        ("LANGUAGES", str(len(data["lang_bytes"]))),
    ]
    stat_cards = []
    card_w, card_gap = 186, 13
    for i, (label, val) in enumerate(stats):
        sx = 28 + i * (card_w + card_gap)
        sy = 210
        stat_cards.append(
            f'<rect x="{sx}" y="{sy}" width="{card_w}" height="68" rx="10" fill="{BG_SUBCARD}" stroke="{BORDER}" stroke-width="1"/>'
            f'<text x="{sx + 16}" y="{sy + 24}" font-family="{FONT_MONO}" font-size="10.5" letter-spacing="1.2" fill="{TEXT_MUTED}">{label}</text>'
            f'<text x="{sx + 16}" y="{sy + 52}" font-family="{FONT_SANS}" font-size="22" font-weight="700" fill="{TEXT_PRIMARY}">{esc(val)}</text>'
        )


    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" role="img" aria-label="Signal Run">
  <defs>
    <clipPath id="ship-avatar-clip">
      <circle cx="0" cy="0" r="10"/>
    </clipPath>
    <filter id="glow" x="-30%" y="-30%" width="160%" height="160%">
      <feGaussianBlur stdDeviation="3" result="blur"/>
      <feMerge><feMergeNode in="blur"/><feMergeNode in="SourceGraphic"/></feMerge>
    </filter>
  </defs>
  <rect width="{w}" height="{h}" rx="14" fill="{BG_CARD}" stroke="{BORDER}" stroke-width="1.2"/>
  <text x="28" y="34" font-family="{FONT_MONO}" font-size="12" font-weight="600" letter-spacing="1.6" fill="{CYAN}">SIGNAL RUN · @{esc(USERNAME.upper())}</text>
  <text x="{w - 28}" y="34" text-anchor="end" font-family="{FONT_MONO}" font-size="12" font-weight="700" letter-spacing="1.2" fill="{GOLD}">HI-SCORE {data['total_contributions']}</text>

  {''.join(grid_cells)}

  <!-- Animated Spaceship -->
  <g transform="translate({grid_x}, {ship_y:.1f})">
    <animateTransform attributeName="transform" type="translate"
      from="{grid_x} {ship_y:.1f}" to="{grid_x + grid_w - 24:.1f} {ship_y:.1f}"
      dur="12s" repeatCount="indefinite"/>
    <line x1="-42" y1="-4" x2="-20" y2="-4" stroke="{CYAN}" stroke-width="2.2" stroke-linecap="round" opacity="0.85"/>
    <line x1="-34" y1="4" x2="-18" y2="4" stroke="#818cf8" stroke-width="2.2" stroke-linecap="round" opacity="0.85"/>
    <polygon points="-16,-14 20,0 -16,14 -9,0" fill="#131636" stroke="{CYAN}" stroke-width="2" filter="url(#glow)"/>
    <circle cx="0" cy="0" r="10.8" fill="none" stroke="{CYAN}" stroke-width="1.2" opacity="0.9"/>
    {avatar_el}
  </g>

  {''.join(stat_cards)}

  <text x="28" y="314" font-family="{FONT_MONO}" font-size="10.5" fill="{TEXT_DIM}">the ship flies my real contribution grid and eats every busy day</text>
  <text x="{w - 28}" y="314" text-anchor="end" font-family="{FONT_MONO}" font-size="10.5" font-weight="600" fill="{TEXT_MUTED}">github.com/{esc(USERNAME)}</text>
</svg>"""


def render_pilot(data: dict[str, Any]) -> str:
    w, h = 840, 224
    user = data["user"]
    name = user.get("name") or USERNAME
    bio = f"Code enthusiast. Turning caffeine into commits."
    stats = f"{data['followers']} followers · {data['repo_count']} repositories · ★ {data['total_stars']} stars"

    socials = [
        ("Website", "https://dealovaa.space"),
        ("LinkedIn", "https://www.linkedin.com/in/dealova-ns"),
        ("Instagram", "https://www.instagram.com/dnabs_"),
        ("Email", "mailto:dealovasalmah12@gmail.com"),
    ]
    social_pills = []
    sx = 32
    sy = 172
    for label, url in socials:
        pw = len(label) * 7.5 + 26
        social_pills.append(
            f'<a href="{esc(url)}" target="_blank">'
            f'<rect x="{sx:.1f}" y="{sy}" width="{pw:.1f}" height="26" rx="13" fill="{BG_SUBCARD}" stroke="{BORDER}" stroke-width="1.2"/>'
            f'<text x="{sx + pw / 2:.1f}" y="{sy + 17}" text-anchor="middle" font-family="{FONT_MONO}" font-size="11" font-weight="600" fill="{CYAN}">{esc(label)}</text>'
            f'</a>'
        )
        sx += pw + 10

    avatar_uri = data["avatar_uri"]
    avatar_el = (
        f'<image href="{avatar_uri}" x="668" y="48" width="124" height="124" clip-path="url(#pilot-clip)"/>'
        if avatar_uri
        else '<circle cx="730" cy="110" r="62" fill="#1e293b"/>'
    )

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" role="img" aria-label="Pilot">
  <defs>
    <clipPath id="pilot-clip"><circle cx="730" cy="110" r="62"/></clipPath>
  </defs>
  <rect width="{w}" height="{h}" rx="14" fill="{BG_CARD}" stroke="{BORDER}" stroke-width="1.2"/>
  <text x="32" y="40" font-family="{FONT_MONO}" font-size="11.5" font-weight="600" letter-spacing="1.6" fill="{CYAN}">PILOT</text>
  <text x="32" y="82" font-family="{FONT_SANS}" font-size="34" font-weight="800" fill="{TEXT_PRIMARY}">{esc(name)}</text>
  <text x="32" y="112" font-family="{FONT_SANS}" font-size="14.5" fill="{TEXT_MUTED}">{esc(trunc(bio, 80))}</text>
  <text x="32" y="148" font-family="{FONT_MONO}" font-size="12.5" fill="{TEXT_MUTED}">{esc(stats)}</text>
  {''.join(social_pills)}

  <circle cx="730" cy="110" r="65" fill="none" stroke="{CYAN}" stroke-width="2.5" stroke-opacity="0.85"/>
  {avatar_el}
</svg>"""

def render_power_ups(data: dict[str, Any]) -> str:
    top5 = data["lang_bytes"].most_common(5)
    total_bytes = sum(data["lang_bytes"].values()) or 1
    row_h = 38
    w = 840
    h = 74 + len(top5) * row_h + 16

    bar_x = 220
    bar_w = 530

    rows = []
    for idx, (lang, size) in enumerate(top5):
        ry = 68 + idx * row_h
        pct = max(1, round((size / total_bytes) * 100))
        fill_w = max(10, (pct / 100) * bar_w)
        color = lang_color(lang)
        rows.append(
            render_lang_badge(32, ry + 4, lang, 18)
            + f'<text x="60" y="{ry + 18}" font-family="{FONT_SANS}" font-size="14" font-weight="700" fill="{TEXT_PRIMARY}">{esc(trunc(lang, 18))}</text>'
            + f'<rect x="{bar_x}" y="{ry + 6}" width="{bar_w}" height="12" rx="6" fill="{TRACK}"/>'
            + f'<rect x="{bar_x}" y="{ry + 6}" width="{fill_w:.1f}" height="12" rx="6" fill="{color}"/>'
            + f'<text x="{w - 32}" y="{ry + 17}" text-anchor="end" font-family="{FONT_MONO}" font-size="12.5" fill="{TEXT_MUTED}">{pct}%</text>'
        )

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" role="img" aria-label="Power-Ups">
  <rect width="{w}" height="{h}" rx="14" fill="{BG_CARD}" stroke="{BORDER}" stroke-width="1.2"/>
  <text x="32" y="40" font-family="{FONT_MONO}" font-size="11.5" font-weight="600" letter-spacing="1.6" fill="{CYAN}">POWER-UPS</text>
  {''.join(rows)}
</svg>"""

def render_loadout() -> str:
    w = 840
    groups = [
        (
            "CORE",
            [
                ("Java", "#b07219"),
                ("Python", "#3572a5"),
                ("JavaScript", "#f1e05a"),
                ("TypeScript", "#3178c6"),
            ],
        ),
        (
            "FRONTEND",
            [
                ("React", "#61dafb"),
                ("Next.js", "#e2e8f0"),
                ("Tailwind CSS", "#38bdf8"),
                ("shadcn/ui", "#cbd5e1"),
                ("Framer", "#0055ff"),
            ],
        ),
        (
            "BACKEND & INFRA",
            [
                ("Laravel", "#ff2d20"),
                ("Node.js", "#5fa04e"),
                ("MySQL", "#4479a1"),
                ("Supabase", "#3ecf8e"),
                ("Git", "#f05032"),
                ("VS Code", "#007acc"),
                ("Linux", "#fcc624"),
                ("Fedora", "#51a2da"),
                ("Docker", "#2496ed"),
            ],
        ),
    ]

    rows_svg = []
    y = 66
    for label, items in groups:
        rows_svg.append(
            f'<text x="32" y="{y + 18}" font-family="{FONT_MONO}" font-size="10" letter-spacing="1.2" fill="{TEXT_DIM}">{esc(label)}</text>'
        )
        px = 164.0
        for name, color in items:
            pw = max(62.0, len(name) * 7.2 + 24.0)
            if px + pw > w - 28:
                y += 34
                px = 164.0
            rows_svg.append(
                f'<rect x="{px:.1f}" y="{y}" width="{pw:.1f}" height="26" rx="13" fill="{BG_SUBCARD}" stroke="{color}" stroke-width="1" stroke-opacity="0.65"/>'
                f'<circle cx="{px + 12:.1f}" cy="{y + 13}" r="3.5" fill="{color}"/>'
                f'<text x="{px + 22:.1f}" y="{y + 17}" font-family="{FONT_SANS}" font-size="11.5" font-weight="600" fill="{TEXT_PRIMARY}">{esc(name)}</text>'
            )
            px += pw + 8
        y += 38

    h = y + 18
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" role="img" aria-label="Loadout Tech Stack">
  <rect width="{w}" height="{h}" rx="14" fill="{BG_CARD}" stroke="{BORDER}" stroke-width="1.2"/>
  <text x="32" y="40" font-family="{FONT_MONO}" font-size="11.5" font-weight="600" letter-spacing="1.6" fill="{CYAN}">LOADOUT · TECH STACK</text>
  {''.join(rows_svg)}
</svg>"""


def update_readme(data: dict[str, Any]) -> None:
    readme_content = f"""<p align="center">
  <img alt="Signal Run - @{USERNAME}" src="assets/profile/signal-run.svg" width="100%">
</p>

<p align="center">
  <img alt="Pilot - {USERNAME}" src="assets/profile/pilot.svg" width="100%">
</p>

<p align="center">
  <img alt="Loadout - Tech Stack" src="assets/profile/loadout.svg" width="100%">
</p>

<p align="center">
  <img alt="Power-Ups - Languages" src="assets/profile/power-ups.svg" width="100%">
</p>

"""
    (ROOT / "README.md").write_text(readme_content, encoding="utf-8")


def main() -> None:
    OUTPUT.mkdir(parents=True, exist_ok=True)
    data = collect_data()

    panels = {
        "signal-run.svg": render_signal_run_hero(data),
        "pilot.svg": render_pilot(data),
        "loadout.svg": render_loadout(),
        "power-ups.svg": render_power_ups(data),
    }

    for filename, svg in panels.items():
        (OUTPUT / filename).write_text(svg, encoding="utf-8")
        print(f"Generated {OUTPUT / filename}")

    update_readme(data)
    print("Updated README.md")


if __name__ == "__main__":
    main()
