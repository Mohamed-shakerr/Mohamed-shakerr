#!/usr/bin/env python3
"""Regenerate the profile artwork in assets/ from live GitHub data.

Standard library only, so the scheduled workflow needs no dependencies.
Writes assets/terminal.svg and assets/terminal-compact.svg, and only when the
rendered result actually differs from what is on disk.
"""
from __future__ import annotations

import argparse
import json
import re
import os
import sys
import tempfile
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path
from xml.sax.saxutils import escape

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "assets"
TOOLS = ROOT / "tools"
API = "https://api.github.com"

CSS = '''
:root{--paper:#000;--pane:#0a0403;--edge:#2c1613;--ink:#ff7060;--soft:#c39690;--dim:#9a6f6a;--faint:#1b0b09;--mid:#6b2720;--one:#ff4a38;--two:#ff7563;--three:#ffa89b;}
@keyframes appear{from{opacity:0}to{opacity:1}}@keyframes up{from{opacity:0;transform:translateY(6px)}to{opacity:1;transform:translateY(0)}}
.a{animation:appear .20s linear both}.r{animation:up .29s ease-out both}
@media(prefers-reduced-motion:reduce){.a,.r{animation:none!important}}
'''

F = {'M': '10001/11011/10101/10101/10001/10001/10001',
     'O': '01110/10001/10001/10001/10001/10001/01110',
     'H': '10001/10001/10001/11111/10001/10001/10001',
     'A': '01110/10001/10001/11111/10001/10001/10001',
     'E': '11111/10000/10000/11110/10000/10000/11111',
     'D': '11110/10001/10001/10001/10001/10001/11110',
     'S': '01110/10001/10000/01110/00001/10001/01110',
     'K': '10001/10010/10100/11000/10100/10010/10001',
     'R': '11110/10001/10001/11110/10100/10010/10001'}

LINK_CSS = """:root{--ink:#ff7060;--one:#ff4a38;--rule:#2c1613;}
@keyframes arrive{from{opacity:0} 45%{opacity:1} to{opacity:1}}
@keyframes rise{from{opacity:0;transform:translateY(5px)} to{opacity:1;transform:translateY(0)}}
.a{animation:arrive .24s linear both}
.r{animation:rise .42s cubic-bezier(.15,.7,.25,1) both}
@media(prefers-reduced-motion:reduce){.a,.r{animation:none!important}}
"""

TAGLINE = "Full Stack Developer / modern, responsive web apps"
LANG_ORDER = ["HTML", "CSS", "JavaScript", "C#", "TypeScript", "Python", "Not listed"]
BUCKET_COLORS = ['var(--three)', 'var(--two)', 'var(--one)', 'var(--mid)']


# ---------- GitHub data ----------

def api(path, token=None):
    req = urllib.request.Request(API + path, headers={
        "Accept": "application/vnd.github+json",
        "User-Agent": "profile-artwork",
        "X-GitHub-Api-Version": "2022-11-28",
    })
    if token:
        req.add_header("Authorization", "Bearer " + token)
    with urllib.request.urlopen(req, timeout=25) as resp:
        return json.load(resp)


def head_commit(full_name, token=None):
    try:
        data = api("/repos/%s/commits?per_page=1" % full_name, token)
    except Exception as exc:  # rate limit, network, empty repo
        print("warn: no commits for %s (%s)" % (full_name, exc), file=sys.stderr)
        return None
    if isinstance(data, list) and data:
        commit = data[0].get("commit", {})
        date = (commit.get("author") or {}).get("date") or (commit.get("committer") or {}).get("date")
        sha = (data[0].get("sha") or "")[:7]
        if date:
            return {"sha": sha, "date": date}
    return None


def parse_date(value):
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


def month_label(value):
    dt = parse_date(value)
    return dt.strftime("%b %Y") if dt else None


def build_data(login, projects, repos, token=None, fixture=False):
    public = [r for r in repos if not r.get("private") and not r.get("fork")]
    by_name = {(r.get("name") or "").lower(): r for r in public}
    heads = {}

    def head_for(repo):
        key = repo["full_name"]
        if key not in heads:
            if fixture:
                raw = repo.get("_head") or {}
                heads[key] = {"sha": (raw.get("sha") or "")[:7], "date": raw.get("date")} if raw.get("sha") else None
            else:
                heads[key] = head_commit(key, token)
        return heads[key]

    rows, referenced = [], set()
    for item in projects:
        name = item.get("name") or ""
        note = item.get("note") or ""
        repo_name = (item.get("repo") or "").lower()
        repo = by_name.get(repo_name) if repo_name else None
        if repo:
            referenced.add(repo_name)
            head = head_for(repo)
            rows.append({"ref": head["sha"] if head else "\u2014",
                         "name": name or repo["name"],
                         "note": note,
                         "date": item.get("year") or (month_label(head["date"]) if head else None) or "\u2014"})
        else:
            rows.append({"ref": "\u2014", "name": name, "note": note,
                         "date": item.get("year") or "\u2014"})

    counts = {}
    for repo in public:
        label = repo.get("language") or "Not listed"
        counts[label] = counts.get(label, 0) + 1
    ordered = sorted(counts.items(), key=lambda kv: (-kv[1],
                     LANG_ORDER.index(kv[0]) if kv[0] in LANG_ORDER else len(LANG_ORDER), kv[0]))
    if len(ordered) > 4:
        tail = sum(c for _, c in ordered[3:])
        ordered = ordered[:3] + [("Other", tail)]
    total = len(public)
    langs = []
    running = 0
    for i, (label, count) in enumerate(ordered):
        pct = 100 - running if i == len(ordered) - 1 else round(count * 100 / total) if total else 0
        running += pct
        langs.append({"label": label, "count": count, "pct": pct,
                      "color": BUCKET_COLORS[min(i, len(BUCKET_COLORS) - 1)]})

    stamps = [parse_date(h["date"]) for h in heads.values() if h and h.get("date")]
    snapshot = max(stamps).strftime("%d %b %Y") if stamps else datetime.now(timezone.utc).strftime("%d %b %Y")
    return {"rows": rows, "langs": langs, "total": total, "snapshot": snapshot}


# ---------- drawing ----------

def rect(x, y, w, h, fill='var(--edge)', r=0):
    return f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{r}" fill="{fill}"/>'


def l(text, x, y, size, fill='var(--ink)', weight=550, anchor='start'):
    return (f'<text x="{x}" y="{y}" font-family="ui-monospace, SFMono-Regular, Consolas, monospace" '
            f'font-size="{size}" font-weight="{weight}" fill="{fill}" text-anchor="{anchor}">{escape(str(text))}</text>')


def a(s, n='a', d=0):
    return f'<g class="{n}" style="animation-delay:{d:.3f}s">{s}</g>'


def rule(x, y, x2):
    return rect(x, y, x2 - x, 1)


def box(y, w, h):
    return rect(8, y, w - 16, h, 'var(--edge)', 10) + rect(9, y + 1, w - 18, h - 2, 'var(--pane)', 9)


def header(y, title, cmd, w, when=.32):
    mark = rect(25, y + 19, 10, 10, 'var(--two)', 1.5)
    start = 46 + len(title) * 11 + 13
    return a(mark + l(title, 46, y + 29, 17, 'var(--soft)', 750) + l(cmd, start, y + 29, 13, 'var(--dim)'), 'r', when) + rule(25, y + 40, w - 25)


def dots(text, x, y, step, delay, usebase=True, fill=.81, rows=None):
    out = []
    bits = set()
    for k, ch in enumerate(text):
        bits.update((k * 6 + xx, yy) for yy, row in enumerate(F[ch].split('/')) for xx, t in enumerate(row) if t == '1')
    for xx in range(len(text) * 6 - 1):
        for yy in range(7):
            xp, yp = x + xx * step, y + yy * step
            if usebase:
                out.append(rect(xp, yp, step * fill, step * fill, 'var(--faint)', step * .16))
            if (xx, yy) in bits:
                cc = rows[min(2, yy // 3)] if rows else ['var(--one)', 'var(--two)', 'var(--three)'][(xx * 5 + yy * 7) % 3]
                out.append(a(rect(xp, yp, step * fill, step * fill, cc, step * .13), 'a', delay + xx * .025 + (yy % 3) * .024))
    return ''.join(out)


def draw_icon(rows, cx, cy, size, delay):
    pts = [(r, c) for r, row in enumerate(rows) for c, v in enumerate(row) if v != '.']
    if not pts:
        return ''
    r0 = min(p[0] for p in pts); r1 = max(p[0] for p in pts)
    c0 = min(p[1] for p in pts); c1 = max(p[1] for p in pts)
    hh = r1 - r0 + 1; ww = c1 - c0 + 1
    pitch = size / max(hh, ww)
    x = cx - ww * pitch / 2; y = cy - hh * pitch / 2
    out = []
    for r in range(r0, r1 + 1):
        for c in range(c0, c1 + 1):
            v = rows[r][c]
            if v != '.':
                out.append(a(rect(x + (c - c0) * pitch, y + (r - r0) * pitch, pitch * .92, pitch * .92, v, pitch * .18),
                             'a', delay + (r + c) * .012))
    return ''.join(out)


def make(w, mobile, data, icons):
    rows = data['rows']; langs = data['langs']; total = data['total']; snapshot = data['snapshot']
    b = []
    cfg = (dict(mono=107, mono_x=25, mono_y=63, name_x=149, step=5.85, name_y=66, hero_h=226, tag=14)
           if mobile else
           dict(mono=236, mono_x=26, mono_y=66, name_x=292, step=14.12, name_y=70, hero_h=344, tag=17))
    m = cfg
    hero_h = m['hero_h']
    assert m['name_x'] + 41 * m['step'] <= w - 25, (w, 'name overflow')
    b.append(box(8, w, hero_h))
    b.append(a(l('~/github/mohamed-shakerr', 25, 36, 12, 'var(--soft)'), 'r', .10))
    b.append(rule(25, 47, w - 25))
    px, py, sz = m['mono_x'], m['mono_y'], m['mono']
    b.append(rect(px, py, sz, sz, 'var(--edge)', 7))
    b.append(rect(px + 1, py + 1, sz - 2, sz - 2, 'var(--paper)', 6))
    step = sz / 13.2
    x = px + (sz - 11 * step) / 2
    yy = py + (sz - 7 * step) / 2
    b.append(dots('MS', x, yy, step, .28, False, .94))
    nx, ns, ny = m['name_x'], m['step'], m['name_y']
    b.append(dots('MOHAMED', nx, ny, ns, .08, False, .93, ['var(--three)', 'var(--two)', 'var(--one)']))
    b.append(dots('SHAKER', nx, ny + 8 * ns, .98 * ns, .44, False, .93, ['var(--three)', 'var(--two)', 'var(--one)']))
    name_bottom = ny + 15 * ns
    b.append(a(l(TAGLINE if not mobile else 'Full Stack Developer', nx, name_bottom + 26, m['tag'], weight=700), 'r', .86))
    b.append(a(rect(nx, name_bottom + 40, 7, 7, 'var(--two)', 1.5) + l('Egypt', nx + 14, name_bottom + 47, 13, 'var(--soft)'), 'r', 1.01))

    n = len(rows)
    y = hero_h + 20
    sh = (69 + n * 59 + 32) if mobile else (69 + n * 36 + 39)
    b.append(box(y, w, sh))
    b.append(header(y, 'about', 'git log --graph', w, .43))
    rail_x = 28 if mobile else 32
    y0 = y + 69
    s = 59 if mobile else 36
    for yy in range(y0 - 4, y0 + (n - 1) * s, 7):
        b.append(rect(rail_x + 3, yy, 2, 3, 'var(--mid)', .7))
    for i, row in enumerate(rows):
        yy = y0 + i * s
        delay = .62 + i * .14
        node = rect(rail_x, yy - 5, 8, 8, 'var(--two)' if i != 0 else 'var(--three)', 1.2)
        if mobile:
            line = (node + l(row['name'], 44, yy + 1, 14, weight=700) + l(row['date'], 393, yy + 1, 10, 'var(--soft)', anchor='end')
                    + l(row['note'], 44, yy + 18, 10.5) + l(row['ref'], 44, yy + 33, 9, 'var(--soft)'))
        else:
            line = (node + l(row['ref'], 50, yy + 2, 13, 'var(--ink)' if row['ref'] != '\u2014' else 'var(--soft)', 690)
                    + l(row['name'], 138, yy + 2, 16, weight=700) + l(row['note'], 346, yy + 2, 14)
                    + l(row['date'], w - 29, yy + 2, 13, 'var(--soft)', anchor='end'))
        b.append(a(line, 'r', delay))
    b.append(a(l('Milestones from real work. Refs where public.' if mobile else 'Milestones from real work. Short refs where the repo is public.',
                 25, y + sh - 17, 10 if mobile else 11, 'var(--soft)'), 'r', 1.38))

    y += sh + 12
    cols = 4 if mobile else 11
    tw = 88 if mobile else 74
    th = 94 if mobile else 80
    ts = 96 if mobile else 77
    xx = 26 if mobile else 25
    rs = 104 if mobile else 92
    grid_rows = (len(icons) + cols - 1) // cols
    sh = 52 + grid_rows * rs + (32 if mobile else 14)
    b.append(box(y, w, sh))
    b.append(header(y, 'stack', '%d tools' % len(icons), w, .72))
    for i, icon in enumerate(icons):
        name = icon['label']
        tx, ty = xx + (i % cols) * ts, y + 52 + (i // cols) * rs
        t = rect(tx, ty, tw, th, 'var(--edge)', 6) + rect(tx + 1, ty + 1, tw - 2, th - 2, 'var(--paper)', 5)
        f = 10.0 if len(name) > 11 else 11
        t += l(name, tx + tw / 2, ty + th - 9, f, 'var(--ink)', 700, 'middle')
        b.append(a(t, 'r', .90 + i * .062))
        b.append(draw_icon(icon['rows'], tx + tw / 2, ty + (th - 18) / 2, 62 if mobile else 52, .97 + i * .062))

    y += sh + 12
    sh = 534 if mobile else 318
    b.append(box(y, w, sh))
    b.append(header(y, 'stats', 'public repositories', w, .93))

    maxcount = max([g['count'] for g in langs] + [1])
    pitch = min(50, 100 / maxcount)

    def chart(x, yy, wc):
        b.append(a(l('%d PUBLIC REPO%s' % (total, '' if total == 1 else 'S'), x, yy + 13, 15, weight=710), 'r', 1.10))
        b.append(a(l('Primary languages  /  repo counts', x, yy + 32, 11, 'var(--dim)'), 'r', 1.16))
        base = yy + 154
        b.append(rule(x, base, x + wc))
        cw = wc / max(1, len(langs))
        for i, g in enumerate(langs):
            center = x + (i + .5) * cw
            start = center - 21
            bh = min(40, pitch * .8)
            for j in range(g['count']):
                for sy in range(5):
                    for sx in range(4):
                        cx = start + sx * 11
                        cy = base - 7 - j * pitch - sy * (bh / 5)
                        b.append(rect(cx, cy, 9, max(4, bh / 5 - 2), 'var(--faint)', .85))
                        b.append(a(rect(cx, cy, 9, max(4, bh / 5 - 2), g['color'], .85), 'a',
                                   1.35 + j * .18 + i * .065 + sy * .033))
            top = base - (g['count'] - 1) * pitch - bh - 6
            b.append(a(l(str(g['count']), center, top, 15, weight=750, anchor='middle'), 'r', 1.54 + i * .10))
            b.append(a(l(g['label'], center, base + 20, 11, 'var(--soft)', 650, 'middle'), 'r', 1.59 + i * .08))

    def mix(x, yy):
        b.append(a(l('REPO LANGUAGE MIX', x, yy + 13, 15, weight=710), 'r', 1.26))
        b.append(a(l('Each square = 1% of public repos', x, yy + 32, 11, 'var(--dim)'), 'r', 1.31))
        pool = [g['color'] for g in langs for _ in range(g['pct'])]
        px = 12
        for i, clr in enumerate(pool):
            xx, cy = x + (i % 10) * px, yy + 48 + (i // 10) * px
            b.append(rect(xx, cy, 9, 9, 'var(--faint)', 1.1))
            b.append(a(rect(xx, cy, 9, 9, clr, 1.1), 'a', 1.45 + (i % 10) * .038 + (i // 10) * .052))
        for i, g in enumerate(langs):
            cy = yy + 72 + i * 26
            lx = x + 139
            b.append(a(rect(lx, cy - 9, 8, 8, g['color'], 1) + l(g['label'], lx + 16, cy, 12)
                       + l('%d%%' % g['pct'], x + 272, cy, 12, 'var(--soft)', anchor='end'), 'r', 1.73 + i * .09))

    chart(25, y + 60, 368 if mobile else 387)
    mix(25 if mobile else 490, y + (273 if mobile else 60))
    b.append(a(l('GitHub snapshot  /  %s' % snapshot, 25, y + sh - 18, 11, 'var(--soft)'), 'r', 1.95))
    y += sh + 13
    b.append(a(l('source', 25, y + 17, 14, 'var(--soft)', 720), 'r', 1.65))
    b.append(rule(25, y + 26, w - 25))
    return y + 32, ''.join(b)


def svg(w, h, title, art):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}" role="img" '
            f'aria-labelledby="title"><title id="title">{escape(title)}</title><style>{CSS}</style>'
            f'<rect width="{w}" height="{h}" fill="#000"/>{art}</svg>')


def link_svg(label, heading):
    arrow = ''.join(rect(178 + (k % 3) * 5, 14 + (k // 3) * 5, 3, 3, 'var(--one)', .65) for k in (0, 1, 2, 5, 8, 4))
    return ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 210 45" width="210" height="45" role="img" aria-labelledby="heading">'
            f'<title id="heading">{escape(heading)}</title><style>{LINK_CSS}</style><rect width="210" height="45" fill="#000"/>'
            f'<text x="16" y="26" fill="var(--ink)" font-family="ui-monospace, SFMono-Regular, Consolas, monospace" font-size="12.5" '
            f'font-weight="700" letter-spacing=".25">{escape(label)}</text>'
            f'<path d="M16 33L184 33" stroke="var(--rule)"/>{arrow}</svg>')


def render(data, icons):
    files = {}
    for w, compact in ((896, False), (420, True)):
        h, art = make(w, compact, data, icons)
        files['terminal-compact.svg' if compact else 'terminal.svg'] = svg(w, h, 'Mohamed Shaker | Full Stack Developer', art)
    files['link-noir.svg'] = link_svg('NOIR STUDIO', 'NOIR STUDIO')
    files['link-parking.svg'] = link_svg('SMART PARKING SYSTEM', 'SMART PARKING SYSTEM')
    return files


def validate(name, text):
    ET.fromstring(text)
    if not text.startswith('<svg') or not text.rstrip().endswith('</svg>'):
        raise ValueError('%s is not a complete svg' % name)
    floor = 20000 if name.startswith('terminal') else 800
    if re.search(r'(?<![a-z])nan(?![a-z])', text, re.I) or len(text) < floor:
        raise ValueError('%s failed sanity checks' % name)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--login', default=os.environ.get('GH_LOGIN', 'Mohamed-shakerr'))
    ap.add_argument('--data', help='JSON file with a repository list, for offline runs')
    ap.add_argument('--out', default=str(ASSETS))
    ap.add_argument('--check', action='store_true', help='render and compare, write nothing')
    args = ap.parse_args(argv)

    icons = json.loads((TOOLS / 'icons.json').read_text())
    projects = json.loads((TOOLS / 'projects.json').read_text())
    token = os.environ.get('GITHUB_TOKEN')

    fixture = bool(args.data)
    if fixture:
        repos = json.loads(Path(args.data).read_text())
    else:
        repos = api('/users/%s/repos?per_page=100&sort=pushed' % args.login, token)
        if not isinstance(repos, list):
            raise SystemExit('unexpected repository payload')

    data = build_data(args.login, projects, repos, token, fixture)
    files = render(data, icons)
    for name, text in files.items():
        validate(name, text)

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    changed = [n for n, t in files.items() if not (out / n).exists() or (out / n).read_text() != t]
    print('%d public repos, %s' % (data['total'], ', '.join('%s %d' % (g['label'], g['count']) for g in data['langs'])))
    print('%d rows, snapshot %s' % (len(data['rows']), data['snapshot']))
    print('changed: %s' % (', '.join(changed) if changed else 'nothing'))

    if args.check:
        return 1 if changed else 0
    if not changed:
        return 0

    tmp = []
    try:
        for name, text in files.items():
            fd, path = tempfile.mkstemp(dir=str(out), prefix=name + '.', suffix='.tmp')
            with os.fdopen(fd, 'w', encoding='utf-8') as fh:
                fh.write(text)
                fh.flush()
                os.fsync(fh.fileno())
            tmp.append((path, out / name))
        for path, target in tmp:
            os.replace(path, target)
    finally:
        for path, _ in tmp:
            if os.path.exists(path):
                os.unlink(path)
    return 0


if __name__ == '__main__':
    sys.exit(main())
