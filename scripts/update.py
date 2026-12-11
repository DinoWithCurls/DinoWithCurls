"""Refresh the generated parts of the profile README.

Runs daily in .github/workflows/update.yml, and by hand with:
    GITHUB_TOKEN=$(gh auth token) python3 scripts/update.py

1. Pull requests opened in other people's repositories: merged and open ones get a row
   (assets/pr-<repo>-<number>.svg) and a link between the oss markers in README.md.
2. Contribution activity for each account in ACCOUNTS: a weekly bar chart for the past
   year, with the weeks of the current streak in full colour (assets/activity-<login>.svg).

Standard library only, so the workflow needs no install step.
"""

import datetime as dt
import html
import json
import os
import re
import urllib.parse
import urllib.request
from pathlib import Path

USER = "DinoWithCurls"
# Only public projects other people use count as open source; this leaves out team and test repos.
MIN_STARS = 100
# My own one-line summary of a PR, shown in place of its title. A new PR shows its title until
# a line is added here.
NOTES = {
    "carbon-design-system/carbon#24375": "Nested cds-layer components now get the right level, including ones added later.",
    "puckeditor/puck#1956": "Saved pages now pick up default props added to a component later.",
}
ACCOUNTS = [("DinoWithCurls", "personal")]
ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "assets"
TOKEN = os.environ.get("GITHUB_TOKEN", "")

SANS = "-apple-system,BlinkMacSystemFont,'Segoe UI','Noto Sans',Helvetica,Arial,sans-serif"
MONO = "ui-monospace,SFMono-Regular,'SF Mono',Menlo,Consolas,monospace"
# GitHub's own light and dark colours, picked by the viewer's theme.
CSS = f"""text{{dominant-baseline:central}} .m{{font-family:{MONO}}} .s{{font-family:{SANS}}}
.ink{{fill:#1f2328}} .mute{{fill:#59636e}} .faint{{fill:#818b98}}
.bar{{fill:#2da44e}} .bar-dim{{fill:#aceebb}} .stub{{fill:#eff2f5}}
.merged{{fill:#8250df}} .open{{fill:#1a7f37}}
@media (prefers-color-scheme:dark){{.ink{{fill:#e6edf3}} .mute{{fill:#9198a1}} .faint{{fill:#656d76}}
.bar{{fill:#39d353}} .bar-dim{{fill:#0e4429}} .stub{{fill:#151b23}} .merged{{fill:#ab7df8}} .open{{fill:#3fb950}}}}"""
W = 880
e = html.escape

# Octicons git-merge and git-pull-request (16px).
MERGE = "M5.45 5.154A4.25 4.25 0 0 0 9.25 7.5h1.378a2.251 2.251 0 1 1 0 1.5H9.25A5.734 5.734 0 0 1 5 7.123v3.505a2.25 2.25 0 1 1-1.5 0V5.372a2.25 2.25 0 1 1 1.95-.218ZM4.25 13.5a.75.75 0 1 0 0-1.5.75.75 0 0 0 0 1.5Zm8.5-4.5a.75.75 0 1 0 0-1.5.75.75 0 0 0 0 1.5ZM5 3.25a.75.75 0 1 0 0 .005V3.25Z"
OPEN = "M1.5 3.25a2.25 2.25 0 1 1 3 2.122v5.256a2.251 2.251 0 1 1-1.5 0V5.372A2.25 2.25 0 0 1 1.5 3.25Zm5.677-.177L9.573.677A.25.25 0 0 1 10 .854V2.5h1A2.5 2.5 0 0 1 13.5 5v5.628a2.251 2.251 0 1 1-1.5 0V5a1 1 0 0 0-1-1h-1v1.646a.25.25 0 0 1-.427.177L7.177 3.427a.25.25 0 0 1 0-.354ZM3.75 2.5a.75.75 0 1 0 0 1.5.75.75 0 0 0 0-1.5Zm0 9.5a.75.75 0 1 0 0 1.5.75.75 0 0 0 0-1.5Zm8.25.75a.75.75 0 1 0 1.5 0 .75.75 0 0 0-1.5 0Z"


def api(url, body=None):
    req = urllib.request.Request(url, data=json.dumps(body).encode() if body else None)
    req.add_header("Accept", "application/vnd.github+json")
    req.add_header("User-Agent", "profile-readme-update")
    if TOKEN:
        req.add_header("Authorization", f"Bearer {TOKEN}")
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


def svg(h, body):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{h}" viewBox="0 0 {W} {h}">'
            f"<style>{CSS}</style>{body}</svg>\n")


def fit(text, chars):
    return text if len(text) <= chars else text[: chars - 1].rstrip() + "…"


# ---------- pull requests in other people's repositories ----------

def pull_requests():
    q = f"is:pr author:{USER} -user:{USER}"
    items = api(f"https://api.github.com/search/issues?q={urllib.parse.quote(q)}&sort=created&order=desc&per_page=100")["items"]
    prs, stars = [], {}
    for it in items:
        repo = it["repository_url"].split("/repos/", 1)[1]
        if repo not in stars:
            stars[repo] = api(f"https://api.github.com/repos/{repo}")["stargazers_count"]
        if stars[repo] < MIN_STARS:
            continue
        merged = (it.get("pull_request") or {}).get("merged_at")
        if it["state"] == "closed" and not merged:
            continue  # closed without merging: not shown
        prs.append({"repo": repo, "number": it["number"], "title": it["title"], "url": it["html_url"],
                    "merged": merged[:10] if merged else None})
    # open first, then merged with the newest merge first
    open_ = [p for p in prs if not p["merged"]]
    done = sorted([p for p in prs if p["merged"]], key=lambda p: p["merged"], reverse=True)
    return open_ + done


def pr_row(p):
    ref = f'{p["repo"]}#{p["number"]}'
    if p["merged"]:
        d = dt.date.fromisoformat(p["merged"])
        icon, cls, state = MERGE, "merged", f"merged {d.day} {d:%b %Y}"
    else:
        icon, cls, state = OPEN, "open", "open"
    body = (f'<path class="{cls}" transform="translate(0 7) scale(1.25)" d="{icon}"/>'
            f'<text class="m ink" x="30" y="17" font-size="15" font-weight="700">{e(ref)}</text>'
            f'<text class="s {cls}" x="{30 + len(ref) * 9.1 + 12}" y="17" font-size="14" font-weight="600">{state}</text>'
            f'<text class="s mute" x="30" y="44" font-size="15">{e(fit(NOTES.get(ref, p["title"]), 96))}</text>')
    return svg(58, body)


def write_prs(prs):
    for old in ASSETS.glob("pr-*.svg"):
        old.unlink()
    lines = []
    for p in prs:
        name = f'pr-{p["repo"].split("/")[1]}-{p["number"]}.svg'
        (ASSETS / name).write_text(pr_row(p))
        alt = f'{p["repo"]}#{p["number"]}, {"merged" if p["merged"] else "open"}: {p["title"]}'
        lines.append(f'<a href="{p["url"]}"><img src="assets/{name}" alt="{e(alt)}" width="100%" /></a>')
    block = "\n".join(lines) if lines else "None yet."
    readme = ROOT / "README.md"
    text = readme.read_text()
    text = re.sub(r"<!-- oss:start -->.*?<!-- oss:end -->",
                  lambda m: f"<!-- oss:start -->\n{block}\n<!-- oss:end -->", text, flags=re.S)
    readme.write_text(text)


# ---------- contribution activity ----------

def calendar(login):
    q = """query($login:String!){user(login:$login){contributionsCollection{contributionCalendar{
      totalContributions weeks{contributionDays{date contributionCount}}}}}}"""
    data = api("https://api.github.com/graphql", {"query": q, "variables": {"login": login}})
    cal = data["data"]["user"]["contributionsCollection"]["contributionCalendar"]
    weeks = [[(d["date"], d["contributionCount"]) for d in w["contributionDays"]] for w in cal["weeks"]]
    return cal["totalContributions"], weeks


def streaks(days):
    """Current streak counts back from today, or from yesterday if today has nothing yet."""
    counts = [c for _, c in days]
    longest = run = 0
    for c in counts:
        run = run + 1 if c else 0
        longest = max(longest, run)
    end = len(counts) - 1
    if end >= 0 and counts[end] == 0:
        end -= 1
    start = end
    while start >= 0 and counts[start]:
        start -= 1
    current = end - start
    return current, longest, {d for d, _ in days[start + 1 : end + 1]}


def activity_svg(login, label, total, weeks):
    days = [d for w in weeks for d in w]
    current, longest, in_streak = streaks(days)
    n = len(weeks)
    gap = 3
    bw = (W - gap * (n - 1)) / n
    top, h = 44, 64
    peak = max((sum(c for _, c in w) for w in weeks), default=0) or 1
    b = [f'<text class="m ink" x="0" y="14" font-size="15" font-weight="700">@{e(login)}</text>'
         f'<text class="s mute" x="{len(login) * 9.1 + 20}" y="14" font-size="14">{e(label)}</text>']
    last_month = None
    for i, w in enumerate(weeks):
        x = i * (bw + gap)
        total_w = sum(c for _, c in w)
        if total_w:
            bh = max(4, h * total_w / peak)
            cls = "bar" if any(d in in_streak for d, _ in w) else "bar-dim"
            b.append(f'<rect class="{cls}" x="{x:.1f}" y="{top + h - bh:.1f}" width="{bw:.1f}" height="{bh:.1f}" rx="2"/>')
        else:
            b.append(f'<rect class="stub" x="{x:.1f}" y="{top + h - 4}" width="{bw:.1f}" height="4" rx="2"/>')
        month = w[0][0][:7]
        if month != last_month and dt.date.fromisoformat(w[0][0]).day <= 7 and x < W - 30:
            b.append(f'<text class="s faint" x="{x:.1f}" y="{top + h + 16}" font-size="11.5">'
                     f'{dt.date.fromisoformat(w[0][0]):%b}</text>')
            last_month = month
    def plural(k, word):
        return f"{k:,} {word}" + ("" if k == 1 else "s")
    y = top + h + 46
    if current:
        rest = (f'Current streak <tspan font-weight="600">{plural(current, "day")}</tspan>, '
                f'longest <tspan font-weight="600">{plural(longest, "day")}</tspan>.')
    else:  # an account not in use any more: say when it was last active instead of "0 days"
        last = max((d for d, c in days if c), default=None)
        when = f"{dt.date.fromisoformat(last).day} {dt.date.fromisoformat(last):%b %Y}" if last else "never"
        rest = (f'Last active {when}; longest streak <tspan font-weight="600">{plural(longest, "day")}</tspan>.')
    b.append(f'<text class="s ink" x="0" y="{y}" font-size="15">'
             f'<tspan font-weight="600">{plural(total, "contribution")}</tspan> in the past year. {rest}</text>')
    return svg(y + 14, "".join(b))


def main():
    ASSETS.mkdir(exist_ok=True)
    write_prs(pull_requests())
    for login, label in ACCOUNTS:
        total, weeks = calendar(login)
        (ASSETS / f"activity-{login}.svg").write_text(activity_svg(login, label, total, weeks))


if __name__ == "__main__":
    main()
