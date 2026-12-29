#!/usr/bin/env python3
"""Generate adaptive light/dark GitHub profile SVGs (header, stats, languages).

Uses only the Python standard library.
- When GITHUB_TOKEN is set (e.g. in GitHub Actions), queries GitHub GraphQL API
  for full contribution calendar, streaks, active days, and language stats.
- When GITHUB_TOKEN is absent (e.g. local run), falls back to GitHub REST API
  for public repo metrics and language stats.
"""

from __future__ import annotations

import datetime as dt
import json
import os
import pathlib
import ssl
import urllib.error
import urllib.request
from xml.sax.saxutils import escape

ROOT = pathlib.Path(__file__).resolve().parents[2]
ASSETS_DIR = ROOT / "assets"

THEMES: dict[str, dict[str, str]] = {
    "light": {
        "bg": "#ffffff",
        "surface": "#f6f8fa",
        "border": "#d0d7de",
        "text": "#1f2328",
        "muted": "#656d76",
        "accent": "#0969da",
        "green": "#1a7f37",
        "bar_bg": "#eaeef2",
        "dot": "#d8dee4",
    },
    "dark": {
        "bg": "#0d1117",
        "surface": "#161b22",
        "border": "#30363d",
        "text": "#e6edf3",
        "muted": "#8b949e",
        "accent": "#58a6ff",
        "green": "#3fb950",
        "bar_bg": "#21262d",
        "dot": "#21262d",
    },
}

FALLBACK_LANG_COLORS: dict[str, str] = {
    "Python": "#3572A5",
    "Kotlin": "#A97BFF",
    "MATLAB": "#e16737",
    "TeX": "#3D6117",
    "C#": "#178600",
    "C++": "#f34b7d",
    "C": "#555555",
    "HTML": "#e34c26",
    "CSS": "#563d7c",
    "Shell": "#89e051",
    "Lua": "#000080",
    "Scheme": "#1e4aec",
    "TypeScript": "#3178c6",
    "JavaScript": "#f1e05a",
    "Less": "#1d365d",
    "PowerShell": "#012456",
    "ShaderLab": "#222c37",
    "Java": "#b07219",
    "Dockerfile": "#384d54",
    "Objective-C": "#438eff",
    "Go": "#00ADD8",
    "Rust": "#dea584",
    "Dart": "#00B4AB",
    "Vue": "#41b883",
    "PHP": "#4F5D95",
}

EXCLUDED_LANGUAGES = {"Jupyter Notebook"}
FONT_SANS = "-apple-system, BlinkMacSystemFont, 'Segoe UI', 'Noto Sans', Helvetica, Arial, sans-serif"
FONT_MONO = "ui-monospace, SFMono-Regular, 'SF Mono', Menlo, Consolas, monospace"

GRAPHQL_QUERY = """
query($login: String!) {
  user(login: $login) {
    createdAt
    followers {
      totalCount
    }
    repositories(
      first: 100
      ownerAffiliations: OWNER
      isFork: false
      privacy: PUBLIC
      orderBy: { field: UPDATED_AT, direction: DESC }
    ) {
      totalCount
      nodes {
        stargazerCount
        forkCount
        languages(first: 10, orderBy: { field: SIZE, direction: DESC }) {
          edges {
            size
            node {
              name
              color
            }
          }
        }
      }
    }
    contributionsCollection {
      totalCommitContributions
      totalPullRequestContributions
      totalIssueContributions
      restrictedContributionsCount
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


def ssl_context() -> ssl.SSLContext:
    for cafile in (
        "/etc/ssl/certs/ca-certificates.crt",
        "/etc/pki/tls/certs/ca-bundle.crt",
    ):
        if os.path.exists(cafile):
            return ssl.create_default_context(cafile=cafile)
    return ssl.create_default_context()


def http_json(
    url: str,
    *,
    method: str = "GET",
    headers: dict[str, str] | None = None,
    payload: dict | None = None,
) -> dict | list:
    req_headers = {
        "User-Agent": "firmanserdana-profile-stats/1.0",
        "Accept": "application/json",
    }
    if headers:
        req_headers.update(headers)
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(url, data=data, headers=req_headers, method=method)
    with urllib.request.urlopen(req, context=ssl_context(), timeout=20) as resp:
        return json.loads(resp.read().decode("utf-8"))


def compute_streaks(days: list[dict]) -> tuple[int, int, int]:
    ordered = sorted(days, key=lambda d: d["date"])
    longest = 0
    run = 0
    active = 0
    for day in ordered:
        count = int(day.get("contributionCount", 0))
        if count > 0:
            active += 1
            run += 1
            if run > longest:
                longest = run
        else:
            run = 0

    current = 0
    idx = len(ordered) - 1
    if idx >= 0 and int(ordered[idx].get("contributionCount", 0)) == 0:
        idx -= 1
    while idx >= 0 and int(ordered[idx].get("contributionCount", 0)) > 0:
        current += 1
        idx -= 1

    return current, longest, active


def fetch_graphql_data(username: str, token: str) -> dict:
    resp = http_json(
        "https://api.github.com/graphql",
        method="POST",
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
        },
        payload={"query": GRAPHQL_QUERY, "variables": {"login": username}},
    )
    if not isinstance(resp, dict) or resp.get("errors"):
        raise RuntimeError(f"GraphQL API error: {resp}")

    user = resp["data"]["user"]
    repos = user["repositories"]
    nodes = repos.get("nodes") or []

    stars = sum(int(n.get("stargazerCount", 0)) for n in nodes)
    forks = sum(int(n.get("forkCount", 0)) for n in nodes)

    lang_bytes: dict[str, int] = {}
    lang_colors: dict[str, str] = {}
    for node in nodes:
        for edge in (node.get("languages") or {}).get("edges") or []:
            name = edge["node"]["name"]
            if name in EXCLUDED_LANGUAGES:
                continue
            size = int(edge.get("size", 0))
            if size <= 0:
                continue
            lang_bytes[name] = lang_bytes.get(name, 0) + size
            if edge["node"].get("color"):
                lang_colors[name] = edge["node"]["color"]

    cal = user["contributionsCollection"]["contributionCalendar"]
    weeks = cal.get("weeks") or []
    all_days = [day for week in weeks for day in (week.get("contributionDays") or [])]
    current_streak, longest_streak, active_days = compute_streaks(all_days)
    weekly_totals = [
        sum(int(d.get("contributionCount", 0)) for d in (w.get("contributionDays") or []))
        for w in weeks[-26:]
    ]

    return {
        "mode": "graphql",
        "username": username,
        "public_repos": int(repos["totalCount"]),
        "stars": stars,
        "forks": forks,
        "followers": int(user["followers"]["totalCount"]),
        "member_since": str(user["createdAt"])[:4],
        "contributions": int(cal["totalContributions"]),
        "current_streak": current_streak,
        "longest_streak": longest_streak,
        "active_days": active_days,
        "weekly_totals": weekly_totals,
        "languages": lang_bytes,
        "lang_colors": lang_colors,
    }


def fetch_rest_data(username: str) -> dict:
    user = http_json(f"https://api.github.com/users/{username}")
    repos = http_json(f"https://api.github.com/users/{username}/repos?per_page=100")
    if not isinstance(user, dict) or not isinstance(repos, list):
        raise RuntimeError("Unexpected REST API response format")

    non_forks = [r for r in repos if not r.get("fork")]
    stars = sum(int(r.get("stargazers_count", 0)) for r in non_forks)
    forks = sum(int(r.get("forks_count", 0)) for r in non_forks)

    lang_bytes: dict[str, int] = {}
    for repo in non_forks:
        langs = http_json(repo["languages_url"])
        if not isinstance(langs, dict):
            continue
        for name, size in langs.items():
            if name in EXCLUDED_LANGUAGES or not isinstance(size, int) or size <= 0:
                continue
            lang_bytes[name] = lang_bytes.get(name, 0) + size

    return {
        "mode": "rest",
        "username": username,
        "public_repos": len(non_forks),
        "stars": stars,
        "forks": forks,
        "followers": int(user.get("followers", 0)),
        "member_since": str(user.get("created_at", ""))[:4] or "—",
        "languages": lang_bytes,
        "lang_colors": {},
    }


def render_header_svg(theme_name: str, username: str) -> str:
    t = THEMES[theme_name]
    dots: list[str] = []
    for row in range(6):
        for col in range(12):
            cx = 626 + col * 19
            cy = 18 + row * 19
            opacity = 0.25 + ((col + row) % 3) * 0.22
            dots.append(
                f'<circle cx="{cx}" cy="{cy}" r="1.6" fill="{t["dot"]}" opacity="{opacity:.2f}"/>'
            )

    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="860" height="132" viewBox="0 0 860 132" role="img" aria-label="Firman Isma Serdana">
  <rect x="0.75" y="0.75" width="858.5" height="130.5" rx="12" fill="{t["bg"]}" stroke="{t["border"]}" stroke-width="1.5"/>
  <rect x="0.75" y="20" width="4" height="92" rx="2" fill="{t["accent"]}"/>
  <g>{"".join(dots)}</g>
  <text x="36" y="42" font-family="{FONT_MONO}" font-size="12.5" font-weight="500" fill="{t["accent"]}">@{escape(username)} · fire.ai.id · ID → EU</text>
  <text x="36" y="80" font-family="{FONT_SANS}" font-size="31" font-weight="700" fill="{t["text"]}" letter-spacing="-0.4">Firman Isma Serdana</text>
  <text x="36" y="106" font-family="{FONT_SANS}" font-size="14" font-weight="400" fill="{t["muted"]}">Neurotechnology Research (PhD, SSSA) · Software &amp; QA Engineering · Occasional Lecturing</text>
</svg>
'''


def _tile(t: dict[str, str], x: int, label: str, value: str, sub: str) -> str:
    return (
        f'<g>'
        f'<rect x="{x}" y="48" width="104" height="68" rx="8" fill="{t["surface"]}" stroke="{t["border"]}" stroke-width="1"/>'
        f'<text x="{x + 12}" y="68" font-family="{FONT_SANS}" font-size="10.5" font-weight="500" fill="{t["muted"]}">{escape(label)}</text>'
        f'<text x="{x + 12}" y="94" font-family="{FONT_SANS}" font-size="20" font-weight="700" fill="{t["text"]}">{escape(value)}</text>'
        f'<text x="{x + 12}" y="109" font-family="{FONT_MONO}" font-size="9.5" fill="{t["muted"]}">{escape(sub)}</text>'
        f'</g>'
    )


def render_stats_svg(theme_name: str, data: dict, updated_date: str) -> str:
    t = THEMES[theme_name]
    if data["mode"] == "graphql":
        tiles = [
            _tile(t, 24, "Contributions", f"{data['contributions']:,}", "past 12 mo"),
            _tile(t, 138, "Streak", f"{data['current_streak']}d", f"Best {data['longest_streak']}d"),
            _tile(t, 252, "Public Repos", str(data["public_repos"]), "non-fork"),
            _tile(t, 366, "Stars · Follow", f"{data['stars']} · {data['followers']}", f"{data['forks']} forks"),
        ]

        weekly = data.get("weekly_totals") or []
        max_w = max(weekly) if weekly else 0
        bars: list[str] = []
        if weekly:
            count = len(weekly)
            total_w = 446.0
            gap = 4.0
            bar_w = (total_w - gap * (count - 1)) / count
            base_y = 176.0
            max_h = 26.0
            for i, val in enumerate(weekly):
                x = 24.0 + i * (bar_w + gap)
                if max_w > 0 and val > 0:
                    h = max(3.5, (val / max_w) * max_h)
                    fill = t["green"]
                    op = 0.45 + 0.55 * (val / max_w)
                else:
                    h = 2.5
                    fill = t["bar_bg"]
                    op = 1.0
                y = base_y - h
                bars.append(
                    f'<rect x="{x:.2f}" y="{y:.2f}" width="{bar_w:.2f}" height="{h:.2f}" rx="2" fill="{fill}" opacity="{op:.2f}"/>'
                )
        footer = (
            f'<text x="24" y="140" font-family="{FONT_SANS}" font-size="11" font-weight="500" fill="{t["muted"]}">26-week activity</text>'
            f'<text x="470" y="140" text-anchor="end" font-family="{FONT_MONO}" font-size="10.5" fill="{t["muted"]}">{data["active_days"]} active days</text>'
            f'<g>{"".join(bars)}</g>'
        )
    else:
        tiles = [
            _tile(t, 24, "Public Repos", str(data["public_repos"]), "non-fork"),
            _tile(t, 138, "Stars Earned", str(data["stars"]), "public repos"),
            _tile(t, 252, "Followers", str(data["followers"]), "GitHub"),
            _tile(t, 366, "Member Since", str(data["member_since"]), f"{data['forks']} forks"),
        ]
        footer = (
            f'<rect x="24" y="132" width="446" height="40" rx="8" fill="{t["surface"]}" stroke="{t["border"]}" stroke-width="1"/>'
            f'<text x="247" y="156" text-anchor="middle" font-family="{FONT_SANS}" font-size="11" fill="{t["muted"]}">Live activity refreshes daily via GitHub Actions</text>'
        )

    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="495" height="195" viewBox="0 0 495 195" role="img" aria-label="GitHub Overview">
  <rect x="0.75" y="0.75" width="493.5" height="193.5" rx="12" fill="{t["bg"]}" stroke="{t["border"]}" stroke-width="1.5"/>
  <text x="24" y="31" font-family="{FONT_SANS}" font-size="15" font-weight="600" fill="{t["text"]}">GitHub Overview</text>
  <text x="470" y="31" text-anchor="end" font-family="{FONT_MONO}" font-size="10.5" fill="{t["muted"]}">Updated {escape(updated_date)}</text>
  {"".join(tiles)}
  {footer}
</svg>
'''


def render_langs_svg(theme_name: str, data: dict) -> str:
    t = THEMES[theme_name]
    lang_bytes: dict[str, int] = data["languages"]
    lang_colors: dict[str, str] = data["lang_colors"]

    total = sum(lang_bytes.values())
    sorted_langs = sorted(lang_bytes.items(), key=lambda kv: -kv[1])
    top_langs = sorted_langs[:8]
    other_bytes = sum(v for _, v in sorted_langs[8:])

    bar_x = 24.0
    bar_y = 48.0
    bar_w = 446.0
    bar_h = 10.0

    segments: list[str] = []
    if total > 0:
        cursor = bar_x
        items_for_bar = list(top_langs)
        if other_bytes > 0:
            items_for_bar.append(("Other", other_bytes))
        for i, (name, size) in enumerate(items_for_bar):
            seg_w = (size / total) * bar_w
            if i == len(items_for_bar) - 1:
                seg_w = max(0.0, (bar_x + bar_w) - cursor)
            if name == "Other":
                color = t["muted"]
            else:
                color = lang_colors.get(name) or FALLBACK_LANG_COLORS.get(name) or t["accent"]
            segments.append(
                f'<rect x="{cursor:.2f}" y="{bar_y:.1f}" width="{seg_w:.2f}" height="{bar_h:.1f}" fill="{color}"/>'
            )
            cursor += seg_w

    legend_items: list[str] = []
    for idx, (name, size) in enumerate(top_langs):
        col = idx % 2
        row = idx // 2
        dot_cx = 30 if col == 0 else 264
        name_x = 42 if col == 0 else 276
        pct_x = 232 if col == 0 else 470
        y = 88 + row * 26
        pct = (size / total * 100.0) if total > 0 else 0.0
        color = lang_colors.get(name) or FALLBACK_LANG_COLORS.get(name) or t["accent"]
        legend_items.append(
            f'<g>'
            f'<circle cx="{dot_cx}" cy="{y - 4}" r="4.5" fill="{color}"/>'
            f'<text x="{name_x}" y="{y}" font-family="{FONT_SANS}" font-size="12" font-weight="500" fill="{t["text"]}">{escape(name)}</text>'
            f'<text x="{pct_x}" y="{y}" text-anchor="end" font-family="{FONT_MONO}" font-size="11.5" fill="{t["muted"]}">{pct:.1f}%</text>'
            f'</g>'
        )

    clip_id = f"lang-bar-clip-{theme_name}"
    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="495" height="195" viewBox="0 0 495 195" role="img" aria-label="Top Languages">
  <defs>
    <clipPath id="{clip_id}">
      <rect x="{bar_x:.1f}" y="{bar_y:.1f}" width="{bar_w:.1f}" height="{bar_h:.1f}" rx="5"/>
    </clipPath>
  </defs>
  <rect x="0.75" y="0.75" width="493.5" height="193.5" rx="12" fill="{t["bg"]}" stroke="{t["border"]}" stroke-width="1.5"/>
  <text x="24" y="31" font-family="{FONT_SANS}" font-size="15" font-weight="600" fill="{t["text"]}">Top Languages</text>
  <text x="470" y="31" text-anchor="end" font-family="{FONT_MONO}" font-size="10.5" fill="{t["muted"]}">excl. notebooks</text>
  <rect x="{bar_x:.1f}" y="{bar_y:.1f}" width="{bar_w:.1f}" height="{bar_h:.1f}" rx="5" fill="{t["bar_bg"]}"/>
  <g clip-path="url(#{clip_id})">{"".join(segments)}</g>
  {"".join(legend_items)}
</svg>
'''


def main() -> None:
    username = os.environ.get("GITHUB_USER", "firmanserdana").strip() or "firmanserdana"
    token = os.environ.get("GITHUB_TOKEN", "").strip()
    updated_date = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d")

    if token:
        data = fetch_graphql_data(username, token)
    else:
        data = fetch_rest_data(username)

    ASSETS_DIR.mkdir(parents=True, exist_ok=True)
    for theme in ("light", "dark"):
        (ASSETS_DIR / f"header-{theme}.svg").write_text(
            render_header_svg(theme, username), encoding="utf-8"
        )
        (ASSETS_DIR / f"stats-{theme}.svg").write_text(
            render_stats_svg(theme, data, updated_date), encoding="utf-8"
        )
        (ASSETS_DIR / f"langs-{theme}.svg").write_text(
            render_langs_svg(theme, data), encoding="utf-8"
        )

    print(
        f"Generated 6 SVGs in {ASSETS_DIR} "
        f"(mode={data['mode']}, repos={data['public_repos']}, "
        f"langs={len(data['languages'])})"
    )


if __name__ == "__main__":
    main()
