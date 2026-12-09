#!/usr/bin/env python3
"""Build FILE from content.md.

Usage:
    python3 build.py --out FILE     build once then sanity-check the result
    python3 build.py --watch        build, check, serve on :4347, open a browser, then rebuild and re-check on every change
"""

from __future__ import annotations

import functools
import html
import http.server
import json
import re
import subprocess
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
CONTENT = ROOT / "content.md"
# One page, every language: English renders as is, the others ride along in <template>s
# that the page swaps in before first paint, so URLs and #anchors are the same in all of them.
LANGS = {"en": CONTENT, "fr": ROOT / "content.fr.md"}
ASSETS = ROOT / "assets"
REPLAY = ASSETS / "replay.json"
DEFAULT_OUT = ROOT / "index.html"
PORT = 4347
TAILWIND = "tailwindcss@3.4.19"
TAILWIND_SLOT = "/* tailwind */"
URL = f"http://localhost:{PORT}"

_COLOR = sys.stderr.isatty()


def bold(text: str) -> str:
    """Bold red when a human is watching, plain text in pipes and CI logs."""
    return f"\033[1;31m{text}\033[0m" if _COLOR else text
SOURCES = [*LANGS.values(), ASSETS / "theme.css", ASSETS / "app.js", ASSETS / "tailwind.config.js",
           ASSETS / "icons.json", REPLAY, Path(__file__)]


# ─────────────────────────────  parsing  ─────────────────────────────

class Block:
    """A section or an item: named fields, list fields, prose, and maybe code."""

    def __init__(self, name: str = ""):
        self.name = name
        self.fields: dict[str, object] = {}
        self.lines: list[str] = []
        self.items: list[Block] = []
        self.code = ""
        self.lang = ""

    def get(self, key: str, default: str = "") -> str:
        value = self.fields.get(key, default)
        return value if isinstance(value, str) else default

    def list(self, key: str) -> list[str]:
        value = self.fields.get(key, [])
        return value if isinstance(value, list) else []

    def flag(self, key: str) -> bool:
        return self.get(key).strip().lower() in ("true", "yes", "1")

    def paragraphs(self) -> list[str]:
        out, buf = [], []
        for line in self.lines:
            if line.strip():
                buf.append(line.strip())
            elif buf:
                out.append(" ".join(buf))
                buf = []
        if buf:
            out.append(" ".join(buf))
        return out


FIELD_RE = re.compile(r"^([a-z_]+):[ \t]*(.*)$")
BULLET_RE = re.compile(r"^\s*-\s+(.*)$")


def parse(text: str) -> dict[str, Block]:
    sections: dict[str, Block] = {}
    section = item = None
    target = None          # block currently receiving lines
    list_key = None        # list field currently being filled
    in_code = False

    for raw in text.splitlines():
        line = raw.rstrip()

        if in_code:
            if line.startswith("```"):
                in_code = False
            elif target is not None:
                target.code += line + "\n"
            continue

        if line.startswith("```"):
            if target is not None:
                in_code = True
                target.lang = line[3:].strip() or "text"
            continue

        if line.startswith("## "):
            section = Block(line[3:].strip())
            sections[section.name] = section
            target, item, list_key = section, None, None
            continue

        if line.startswith("### ") and section is not None:
            item = Block(line[4:].strip())
            section.items.append(item)
            target, list_key = item, None
            continue

        if target is None:
            continue  # preamble before the first section

        bullet = BULLET_RE.match(line)
        if bullet and list_key:
            target.fields[list_key].append(bullet.group(1).strip())  # type: ignore[union-attr]
            continue

        field = FIELD_RE.match(line)
        if field:
            key, value = field.group(1), field.group(2).strip()
            if value:
                target.fields[key], list_key = value, None
            else:
                target.fields[key] = []
                list_key = key
            continue

        list_key = None
        target.lines.append(line)

    return sections


def split_pipe(value: str, count: int = 2) -> list[str]:
    parts = [p.strip() for p in value.split("|")]
    parts += [""] * (count - len(parts))
    return parts[:count] if count else parts


# ─────────────────────────────  inline markdown  ─────────────────────────────

def esc(text: str) -> str:
    """Escape text nodes without turning quotes and apostrophes into entities."""
    return html.escape(text, quote=False)


LINK_CLS = "text-moss-400 underline decoration-moss-400/30 underline-offset-4 hover:decoration-moss-400"


def inline(text: str, brace: str = "em") -> str:
    """Render the inline subset: code, bold, emphasis, links, {highlight}."""
    out = html.escape(text, quote=False)
    out = re.sub(r"`([^`]+)`", r'<code class="code">\1</code>', out)
    out = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", out)
    out = re.sub(r"(?<!\*)\*([^*]+)\*(?!\*)", r"<em>\1</em>", out)
    out = re.sub(r"\[([^\]]+)\]\(([^)]+)\)", rf'<a href="\2" class="{LINK_CLS}">\1</a>', out)
    if brace == "grad":
        out = re.sub(r"\{([^}]+)\}", r'<span class="hl">\1</span>', out)
    elif brace == "em":
        out = re.sub(r"\{([^}]+)\}", r'<span class="val">\1</span>', out)
    else:
        out = out.replace("{", "").replace("}", "")
    return out


def prose(block: Block, cls: str, limit: int | None = None) -> str:
    paras = block.paragraphs()
    if limit:
        paras = paras[:limit]
    return "\n".join(f'<p class="{cls}">{inline(p)}</p>' for p in paras)


# ─────────────────────────────  code highlighting  ─────────────────────────────

CMD_WORDS = {"cargo", "docker", "export", "alias", "which", "nix", "podman", "make"}


def highlight(code: str, lang: str) -> str:
    out = []
    for line in code.rstrip("\n").split("\n"):
        esc = html.escape(line, quote=False)
        stripped = esc.lstrip()

        if stripped.startswith("#") and lang != "yaml":
            out.append(f'<span class="c-dim">{esc}</span>')
            continue
        if lang == "yaml" and stripped.startswith("#"):
            out.append(f'<span class="c-dim">{esc}</span>')
            continue

        esc = re.sub(r'("[^"]*")', r'<span class="c-str">\1</span>', esc)
        esc = re.sub(r"('[^']*')", r'<span class="c-str">\1</span>', esc)
        esc = re.sub(r"\b([A-Z][A-Z0-9_]{2,})(?==)", r'<span class="c-var">\1</span>', esc)

        if lang in ("sh", "bash", "shell"):
            first = stripped.split(" ")[0] if stripped else ""
            if first in CMD_WORDS:
                esc = esc.replace(first, f'<span class="c-cmd">{first}</span>', 1)
        elif lang == "yaml":
            esc = re.sub(r"^(\s*-?\s*)([a-zA-Z_][\w.-]*)(:)", r'\1<span class="c-var">\2</span>\3', esc)
        elif lang == "toml":
            esc = re.sub(r"^(\s*)(\[[^\]]+\])", r'\1<span class="c-cmd">\2</span>', esc)
            esc = re.sub(r"^(\s*)([a-z][\w.-]*)(\s*=)", r'\1<span class="c-var">\2</span>\3', esc)

        out.append(esc)
    return "\n".join(out)


# ─────────────────────────────  small helpers  ─────────────────────────────

ICONS: dict[str, str] = json.loads((ASSETS / "icons.json").read_text(encoding="utf-8"))


def icon(name: str, cls: str) -> str:
    """Inline a Lucide glyph. Vendored in assets/icons.json so the page loads no CDN script."""
    if name not in ICONS:
        raise KeyError(f"unknown icon {name!r} — add it to {ASSETS.name}/icons.json")
    return (f'<svg data-lucide="{name}" class="{cls}" xmlns="http://www.w3.org/2000/svg" '
            'viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" '
            f'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">{ICONS[name]}</svg>')


def feature(text: str, text_cls: str = "") -> str:
    """One check-marked list item, used by the answer panel and the pricing tiers."""
    body = f'<span class="{text_cls}">{text}</span>' if text_cls else f"<span>{text}</span>"
    return (f'<li class="flex gap-3">{icon("check", "mt-0.5 h-[18px] w-[18px] shrink-0 text-moss-400")}'
            f"{body}</li>")


def button(spec: str, style: str) -> str:
    label, href = split_pipe(spec)
    styles = {
        "solid": ("inline-flex items-center justify-center gap-2 rounded-xl bg-moss-500 px-5 py-3 "
                  "text-[14.5px] font-semibold text-ink-950 shadow-[0_10px_40px_-12px_rgba(16,185,129,.7)] "
                  "transition hover:bg-moss-400"),
        "ghost": ("inline-flex items-center justify-center gap-2 rounded-xl border border-white/[0.12] "
                  "bg-white/[.03] px-5 py-3 text-[14.5px] font-semibold text-white backdrop-blur "
                  "transition hover:border-moss-400/40 hover:bg-white/[.06]"),
    }
    arrow = icon("arrow-right", "h-4 w-4" + ("" if style == "solid" else " text-moss-400"))
    return f'<a href="{href}" class="{styles[style]}">{esc(label)} {arrow}</a>'


def anchor(target: str, inner: str) -> str:
    """Make a heading link to its own section without changing how it looks."""
    return f'<a href="#{target}" class="heading-link">{inner}</a>'


def section_head(block: Block, target: str, extra_link: bool = True) -> str:
    link = block.get("link")
    head = (f'<h2 class="font-display text-4xl font-semibold leading-[1.1] tracking-[-0.025em] '
            f'text-white sm:text-[2.75rem]">{anchor(target, inline(block.get("heading"), "grad"))}</h2>\n')
    head += prose(block, "mt-5 text-[16.5px] leading-relaxed text-slate-400")

    if link and extra_link:
        label, href = split_pipe(link)
        return (f'<div class="reveal flex flex-col gap-6 sm:flex-row sm:items-end sm:justify-between">'
                f'<div class="max-w-2xl">{head}</div>'
                f'<a href="{href}" class="inline-flex shrink-0 items-center gap-2 text-[14px] font-medium '
                f'text-moss-400 transition hover:text-moss-300">{esc(label)} '
                f'{icon("external-link", "h-4 w-4")}</a></div>')
    return f'<div class="reveal max-w-2xl">{head}</div>'


# ─────────────────────────────  "cargo green"  ─────────────────────────────

GREEN_TOKENS = re.compile(r"(<!--.*?-->|<[^>]*>)", re.S)
GREEN_TAG = re.compile(r"<(/?)([a-zA-Z][\w-]*)([^>]*)>", re.S)
GREEN_WORDS = re.compile(r"(?<![\w-])cargo(\s+)green(?![\w-])")
GREEN_ALREADY = re.compile(r"""class=["'][^"']*\b(?:cg|hl|text-moss-\d+)\b""")
RAW_TAGS = {"script", "style", "title", "textarea"}
VOID_TAGS = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}


def green_words(page: str) -> str:
    """Colour the word green of every "cargo green" in a page's text, code blocks included:
    `<span class="cg">green</span>`. Never in attributes, <script>, <style>, <title> nor <textarea>
    (none can hold markup), nor where green is already coloured. Not "cargo-green" either.
    Highlighted code splits "cargo green" across tags; the words are found across them."""
    parts = GREEN_TOKENS.split(page)            # text at even indices, tags and comments at odd ones
    stack: list[tuple[str, bool]] = []          # open elements: (tag, colours its text green)
    raw = None
    stream, owner = [], []                      # the text, and which part each character comes from
    colored = {}
    for i, part in enumerate(parts):
        if i % 2:
            stream.append("\0")                 # matches may cross inline tags, never a raw element
            owner.append(-1)
            m = GREEN_TAG.match(part)
            if not m:
                continue
            closing, tag, rest = m.group(1), m.group(2).lower(), m.group(3)
            if raw:
                raw = None if closing and tag == raw else raw
            elif closing:
                while stack:
                    if stack.pop()[0] == tag:
                        break
            elif tag in RAW_TAGS:
                raw = tag
            elif tag not in VOID_TAGS and not rest.rstrip().endswith("/"):
                stack.append((tag, bool(GREEN_ALREADY.search(rest))))
        elif not raw:
            colored[i] = any(green for _, green in stack)
            stream.append(part)
            owner.extend([i] * len(part))
    text = "".join(s if s != "\0" else "" for s in stream)
    # owner has one entry per character of the text, a -1 per tag: drop those to line them up.
    owner = [o for o in owner if o != -1]
    starts: dict[int, int] = {}
    for i, o in enumerate(owner):
        starts.setdefault(o, i)
    wraps: dict[int, list[int]] = {}            # part -> offsets of "green" in it
    for m in GREEN_WORDS.finditer(text):
        at = m.end() - len("green")
        part = owner[at]
        if owner[m.end() - 1] != part or colored.get(part):
            continue                            # green split across tags, or already coloured
        wraps.setdefault(part, []).append(at - starts[part])
    for part, offsets in wraps.items():
        chunk = parts[part]
        for off in reversed(offsets):
            chunk = chunk[:off] + '<span class="cg">green</span>' + chunk[off + 5:]
        parts[part] = chunk
    return "".join(parts)


# ─────────────────────────────  sections  ─────────────────────────────

def lang_select(ui: Block, lang: str) -> str:
    options = "".join(f'<option value="{code}"{" selected" if code == lang else ""}>{code.upper()}</option>'
                      for code in LANGS)
    return (f'<select id="lang-select" class="lang-select h-8 cursor-pointer rounded-lg border border-white/10 '
            f'bg-transparent px-1.5 font-mono text-[12px] font-medium text-slate-300 transition '
            f'hover:border-white/20 hover:text-white" aria-label="{html.escape(ui.get("language"), quote=True)}" '
            f'title="{html.escape(ui.get("language"), quote=True)}">{options}</select>')


@functools.cache
def search_worker() -> str:
    """Material's search worker, as ./docs.py publishes it (its name carries a hash), or ""."""
    found = sorted(p.relative_to(ROOT).as_posix() for p in (ASSETS / "javascripts" / "workers").glob("search.*.min.js"))
    if len(found) > 1:
        raise SystemExit(f"several search workers: {', '.join(found)}")
    if not found:
        print(bold("warning: no search worker in assets/javascripts/workers/: run `make docs` for the search button"),
              file=sys.stderr)
    return found[0] if found else ""


def render_search(ui: Block) -> str:
    """The docs' search, from the landing page: a lens that opens a field. app.js runs the docs'
    own search worker over their index (search/search_index.json, which indexes this page too)."""
    worker = search_worker()
    if not worker:
        return ""
    attr = lambda key: html.escape(ui.get(key), quote=True)
    return f"""<div id="search" class="search" data-worker="{worker}" data-index="search/search_index.json" data-none="{attr('search_none')}" data-one="{attr('search_one')}" data-many="{attr('search_many')}">
          <button type="button" id="search-open" class="flex h-8 w-8 items-center justify-center rounded-lg border border-white/10 text-slate-300 transition hover:border-white/20 hover:text-white" aria-label="{attr('search')}" title="{attr('search')}" aria-expanded="false" aria-controls="search-box">
            {icon('search', 'h-4 w-4')}
          </button>
          <div id="search-box" class="search-box" role="search" hidden>
            <label class="search-field">
              {icon('search', 'search-lens')}
              <input id="search-input" type="search" placeholder="{attr('search')}" aria-label="{attr('search')}" autocomplete="off" autocapitalize="off" spellcheck="false" enterkeyhint="search" aria-controls="search-results">
            </label>
            <div class="search-output">
              <div id="search-meta" class="search-meta" aria-live="polite">{esc(ui.get('search_hint'))}</div>
              <ol id="search-results" class="search-results"></ol>
            </div>
          </div>
        </div>"""


def render_nav(nav: Block, meta: Block, ui: Block, lang: str) -> str:
    links = "".join(
        f'<a href="{href}" class="text-[13.5px] font-medium text-slate-400 transition hover:text-white">'
        f"{esc(label)}</a>"
        for label, href in (split_pipe(l) for l in nav.list("links"))
    )
    label, href = split_pipe(nav.get("cta"))
    return f"""<header id="nav" class="fixed top-0 inset-x-0 z-40 transition-colors duration-300">
  <div class="mx-auto max-w-screen px-6">
    <nav class="flex h-16 items-center justify-between">
      <a href="#" class="flex items-center gap-2.5 group">
        <svg width="26" height="26" viewBox="0 0 32 32" fill="none" aria-hidden="true" class="transition-transform duration-300 group-hover:rotate-[8deg]">
          <path d="M16 3.2 27.4 9.6v12.8L16 28.8 4.6 22.4V9.6L16 3.2Z" stroke="#34D399" stroke-width="1.6" stroke-linejoin="round"/>
          <path d="M4.6 9.6 16 16m0 0 11.4-6.4M16 16v12.8" stroke="#34D399" stroke-width="1.6" stroke-opacity=".45" stroke-linejoin="round"/>
          <circle cx="16" cy="16" r="2.6" fill="#34D399"/>
        </svg>
        <span class="whitespace-nowrap font-display text-[15px] font-semibold tracking-tight text-white">cargo<span class="text-moss-400"> green</span></span>
      </a>
      <div class="hidden items-center gap-4 lg:flex xl:gap-8">{links}</div>
      <div class="flex items-center gap-2">
        <button type="button" id="theme-toggle" class="theme-toggle flex h-8 w-8 items-center justify-center rounded-lg border border-white/10 text-slate-300 transition hover:border-white/20 hover:text-white" aria-label="{html.escape(ui.get('theme_label'), quote=True)}" title="{html.escape(ui.get('theme_title'), quote=True)}">
          {icon('sun', 'i-sun h-4 w-4')}{icon('moon', 'i-moon h-4 w-4')}
        </button>
        {render_search(ui)}
        {lang_select(ui, lang)}
        <a href="{meta.get('repo')}" class="hidden items-center gap-2 rounded-lg border border-white/10 px-3 py-1.5 text-[13px] font-medium text-slate-300 transition hover:border-white/20 hover:text-white sm:flex">
          {icon('github', 'h-4 w-4')} GitHub
        </a>
        <a href="{href}" class="hidden whitespace-nowrap rounded-lg bg-white px-3.5 py-1.5 text-[13px] font-semibold text-ink-950 transition hover:bg-moss-400 sm:block">{esc(label)}</a>
      </div>
    </nav>
  </div>
</header>"""


def duration(seconds: float) -> str:
    """3m 1s / 4.8s — how cargo itself prints a build time."""
    if seconds < 60:
        return f"{seconds:.1f}s".replace(".0s", "s")
    return f"{int(seconds) // 60}m {int(seconds) % 60}s"


def render_hero(hero: Block, ui: Block, replay: dict) -> str:
    badge_label, badge_href = split_pipe(hero.get("badge"))
    # Everything measurable comes off the recording, so the copy cannot drift from it.
    caption = (f"{hero.get('caption')}, "
               f"{ui.get('baseline')} {duration(replay['baseline_wall'])}")
    stats = "".join(
        f'<div><dt class="eyebrow text-slate-600">{esc(s.name)}</dt>'
        f'<dd class="mt-1.5 font-display text-xl font-semibold text-white">{esc(s.get("value"))}</dd></div>'
        for s in hero.items
    )
    return f"""<section class="relative pt-36 pb-20 sm:pt-44 sm:pb-28">
  <div class="mx-auto max-w-screen px-6">
    <div class="grid items-center gap-14 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.05fr)]">
      <div class="reveal">
        <a href="{badge_href}" class="inline-flex items-center gap-2 rounded-full border border-moss-400/25 bg-moss-500/10 px-3 py-1 text-[12px] font-medium text-moss-400 transition hover:border-moss-400/50">
          <span class="relative flex h-1.5 w-1.5">
            <span class="absolute inline-flex h-full w-full animate-ping rounded-full bg-moss-400 opacity-70"></span>
            <span class="relative inline-flex h-1.5 w-1.5 rounded-full bg-moss-400"></span>
          </span>
          {esc(badge_label)} {icon('arrow-right', 'h-3.5 w-3.5')}
        </a>
        <h1 class="mt-6 font-display text-[2.6rem] font-semibold leading-[1.05] tracking-[-0.03em] text-white sm:text-6xl">{inline(hero.get('headline'), 'grad')}</h1>
        {prose(hero, 'mt-7 max-w-xl text-[17px] leading-relaxed text-slate-400')}
        <div class="mt-9 flex flex-col gap-3 sm:flex-row sm:items-center">
          {button(hero.get('cta_primary'), 'solid')}
          {button(hero.get('cta_secondary'), 'ghost')}
        </div>
        <dl class="mt-12 grid max-w-lg grid-cols-2 gap-x-6 gap-y-7 border-t border-white/[0.08] pt-7 sm:grid-cols-3 sm:gap-6">{stats}</dl>
      </div>

      <div class="reveal">
        <div class="glass edge-lit rounded-2xl p-1.5">
          <div class="theme-dark rounded-[13px] bg-[#070A0E]/90">
            <div class="flex items-center justify-between border-b border-white/[0.08] px-4 py-2.5">
              <div class="flex items-center gap-2">
                <span class="h-2.5 w-2.5 rounded-full bg-white/12"></span>
                <span class="h-2.5 w-2.5 rounded-full bg-white/12"></span>
                <span class="h-2.5 w-2.5 rounded-full bg-white/12"></span>
                <span class="ml-3 font-mono text-[11px] text-slate-500">{esc(hero.get('repo_label'))}</span>
              </div>
              <span class="flex items-center gap-1.5 font-mono text-[11px] text-moss-400">
                {icon('database-zap', 'h-3.5 w-3.5')} {esc(replay['tool'])}
              </span>
            </div>
            <div id="term" class="h-[356px] overflow-hidden px-4 py-4 font-mono text-[12.5px] leading-[1.75] sm:text-[13px]"></div>
            <div class="grid grid-cols-3 divide-x divide-white/[0.08] border-t border-white/[0.08]">
              <div class="flex flex-col justify-between px-3 py-3 sm:px-4">
                <div class="eyebrow text-slate-600">{esc(ui.get('restored'))}</div>
                <div class="mt-1 font-mono text-[13px] font-medium text-white sm:text-[15px]"><span id="stat-hits">0</span> / {replay['crates']}</div>
              </div>
              <div class="flex flex-col justify-between px-3 py-3 sm:px-4">
                <div class="eyebrow text-slate-600">{esc(ui.get('hit_rate'))}</div>
                <div class="mt-1 font-mono text-[13px] font-medium text-moss-400 sm:text-[15px]"><span id="stat-rate">0.0</span>%</div>
              </div>
              <div class="flex flex-col justify-between px-3 py-3 sm:px-4">
                <div class="eyebrow text-slate-600">{esc(ui.get('wall_clock'))}</div>
                <div class="mt-1 font-mono text-[13px] font-medium text-white sm:text-[15px]"><span id="stat-time">0.0</span>s</div>
              </div>
            </div>
          </div>
        </div>
        <p class="mt-3 text-center font-mono text-[11px] text-slate-600">{esc(caption)}</p>
      </div>
    </div>
  </div>
</section>"""


def render_registries(block: Block) -> str:
    sep = '<span class="hidden h-3 w-px bg-white/10 sm:block"></span>'
    items = sep.join(f"<span>{esc(i)}</span>" for i in block.list("items"))
    return f"""<section class="border-y border-white/[0.08] bg-white/[.015] py-7">
  <div class="mx-auto max-w-screen px-6">
    <div class="flex flex-col items-center gap-5 sm:flex-row sm:justify-between">
      <p class="eyebrow shrink-0 text-slate-600">{esc(block.get('label'))}</p>
      <div class="flex flex-wrap items-center justify-center gap-x-8 gap-y-3 font-mono text-[13px] text-slate-500">{items}</div>
    </div>
  </div>
</section>"""


def render_problem(problem: Block, answer: Block, ci: Block) -> str:
    cards = "".join(f"""<article class="reveal glass glass-hover rounded-2xl p-7">
        <div class="flex h-10 w-10 items-center justify-center rounded-xl border border-white/10 bg-white/[.04]">{icon(c.get('icon'), 'h-5 w-5 text-slate-300')}</div>
        <h3 class="mt-5 font-display text-lg font-semibold text-white">{esc(c.name)}</h3>
        {prose(c, 'mt-2.5 text-[14.5px] leading-relaxed text-slate-400')}
      </article>""" for c in problem.items)

    points = "".join(feature(inline(p)) for p in answer.list("points"))
    ci_cards = "".join(f"""<div>
            {icon(c.get('icon'), 'h-5 w-5 text-moss-400')}
            <h4 class="mt-3.5 font-display text-[15.5px] font-semibold text-white">{esc(c.name)}</h4>
            {prose(c, 'mt-2 text-[13.5px] leading-relaxed text-slate-400')}
          </div>""" for c in ci.items)

    return f"""<section id="problem" class="scroll-mt-8 pt-16 pb-24 sm:pt-20 sm:pb-32">
  <div class="mx-auto max-w-screen px-6">
    <div class="reveal max-w-3xl">
      <h2 class="font-display text-4xl font-semibold leading-[1.1] tracking-[-0.025em] text-white sm:text-5xl">{anchor('problem', inline(problem.get('heading')))}</h2>
      {prose(problem, 'mt-6 text-[17px] leading-relaxed text-slate-400')}
    </div>

    <div class="mt-14 grid gap-5 md:grid-cols-3">{cards}</div>

    <div id="fix" class="reveal glass edge-lit mt-8 scroll-mt-24 overflow-hidden rounded-2xl">
      <div class="grid gap-10 p-8 sm:p-10 lg:grid-cols-[1.15fr_1fr] lg:items-center">
        <div>
          <h3 class="font-display text-2xl font-semibold tracking-[-0.02em] text-white sm:text-[1.75rem]">{anchor('fix', inline(answer.get('heading')))}</h3>
          {prose(answer, 'mt-4 text-[15.5px] leading-relaxed text-slate-400')}
          <p class="mt-5 font-display text-lg font-medium text-white">{esc(answer.get('kicker'))}</p>
        </div>
        <ul class="space-y-3.5 text-[14.5px] text-slate-300">{points}</ul>
      </div>
    </div>

    <div id="ci" class="reveal glass mt-5 scroll-mt-24 overflow-hidden rounded-2xl">
      <div class="grid gap-10 p-8 sm:p-10 lg:grid-cols-[1fr_1.25fr]">
        <div>
          <h3 class="font-display text-2xl font-semibold tracking-[-0.02em] text-white sm:text-[1.75rem]">{anchor('ci', inline(ci.get('heading')))}</h3>
          {prose(ci, 'mt-4 text-[15.5px] leading-relaxed text-slate-400')}
        </div>
        <div class="grid gap-5 sm:grid-cols-3">{ci_cards}</div>
      </div>
    </div>
  </div>
</section>"""


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def render_install(install: Block, commands: Block, ui: Block) -> str:
    default = install.get("default_tab", install.items[0].name if install.items else "")
    tabs, panels, anchors = [], [], []
    for tab in install.items:
        anchor = "use-" + slug(tab.name)
        tid, pid = "tab-" + anchor, "panel-" + anchor
        active = tab.name == default
        # The anchor sits at the section top so #use-* lands on the title, like other sections.
        anchors.append(f'<span id="{anchor}" class="absolute top-0 scroll-mt-8" aria-hidden="true"></span>')
        tabs.append(f'<button class="tab rounded-lg px-3.5 py-2 font-mono text-[12.5px] '
                    f'text-slate-400 transition{" active" if active else ""}" id="{tid}" data-anchor="{anchor}" data-panel="{pid}" '
                    f'role="tab" aria-controls="{pid}" aria-selected="{"true" if active else "false"}" '
                    f'tabindex="{"0" if active else "-1"}">{esc(tab.name)}</button>')
        panels.append(f'<pre id="{pid}" class="panel{"" if active else " hidden"} overflow-x-auto px-6 pb-6 pt-12 sm:pt-6 '
                      f'font-mono text-[13px] leading-[1.85] text-slate-300" role="tabpanel" '
                      f'aria-labelledby="{tid}"><code>{highlight(tab.code, tab.lang)}</code></pre>')

    rows = []
    for i, cmd in enumerate(commands.items):
        border = "" if i == len(commands.items) - 1 else " border-b border-white/[0.08] pb-3.5"
        rows.append(f"""<div class="flex flex-col gap-1{border}">
            <dt class="font-mono text-[12.5px] text-moss-400"><span class="text-slate-600">$ </span>{esc(cmd.name)}</dt>
            <dd class="text-[13.5px] text-slate-400">{esc(cmd.get('desc'))}</dd>
          </div>""")

    return f"""<section id="use" class="relative scroll-mt-8 pt-16 pb-24 sm:pt-20 sm:pb-32">
  {''.join(anchors)}
  <div class="mx-auto max-w-screen px-6">
    {section_head(install, "use")}
    <div class="mt-12 grid gap-5 lg:grid-cols-[1.05fr_1fr]">
      <div class="reveal glass rounded-2xl p-1.5">
        <div class="theme-dark h-full rounded-[13px] bg-[#070A0E]/90">
          <div class="flex flex-wrap gap-1 border-b border-white/[0.08] p-2" role="tablist" aria-label="{html.escape(ui.get('tabs_label'), quote=True)}">{''.join(tabs)}</div>
          <div class="relative">
            <button data-copied="{html.escape(ui.get('copied'), quote=True)}" class="copy absolute right-3 top-3 z-10 inline-flex items-center gap-1.5 rounded-lg border border-white/10 bg-white/[.04] px-2.5 py-1.5 font-mono text-[11px] text-slate-400 backdrop-blur transition hover:border-white/25 hover:text-white">
              {icon('copy', 'h-3.5 w-3.5')}<span>{esc(ui.get('copy'))}</span>
            </button>
            {''.join(panels)}
          </div>
        </div>
      </div>
      <div class="reveal glass rounded-2xl p-8">
        <h3 class="font-display text-lg font-semibold text-white">{esc(commands.get('heading'))}</h3>
        {prose(commands, 'mt-2 text-[14.5px] leading-relaxed text-slate-400')}
        <dl class="mt-7 space-y-3.5">{''.join(rows)}</dl>
      </div>
    </div>
  </div>
</section>"""


def render_how(how: Block, hits: Block, engines: Block) -> str:
    steps = "".join(f"""<li class="reveal glass glass-hover rounded-2xl p-7">
        <div class="flex items-center justify-between">
          <span class="font-mono text-[12px] text-moss-400">{i + 1:02d}</span>
          {icon(s.get('icon'), 'h-5 w-5 text-slate-500')}
        </div>
        <h3 class="mt-5 font-display text-lg font-semibold text-white">{inline(s.name)}</h3>
        {prose(s, 'mt-2.5 text-[14.5px] leading-relaxed text-slate-400')}
      </li>""" for i, s in enumerate(how.items))

    bullets = "".join(f'<li class="flex gap-3 text-[14px] text-slate-400">'
                      f'{icon("dot", "h-[18px] w-[18px] shrink-0 text-moss-400")}<span>{inline(p)}</span></li>'
                      for p in hits.list("points"))

    engine_cards = "".join(f"""<div class="rounded-xl border border-white/[0.08] bg-white/[.02] p-5">
            <div class="flex items-center gap-2.5">
              {icon(e.get('icon'), 'h-[18px] w-[18px] text-moss-400')}
              <h4 class="font-display text-[15px] font-semibold text-white">{esc(e.name)}</h4>
            </div>
            {prose(e, 'mt-2.5 text-[13.5px] leading-relaxed text-slate-400')}
            <p class="mt-3 font-mono text-[11.5px] text-slate-500">{esc(e.get('config'))}</p>
          </div>""" for e in engines.items)

    return f"""<section id="how" class="border-y border-white/[0.08] bg-white/[.012] scroll-mt-8 pt-16 pb-24 sm:pt-20 sm:pb-32">
  <div class="mx-auto max-w-screen px-6">
    {section_head(how, "how")}
    <ol class="mt-14 grid gap-5 md:grid-cols-2 xl:grid-cols-4">{steps}</ol>
    <div class="mt-8 grid gap-5 lg:grid-cols-[1fr_1fr]">
      <div class="reveal glass rounded-2xl p-8">
        <div class="flex items-center gap-3">{icon(hits.get('icon'), 'h-5 w-5 text-moss-400')}
          <h3 class="font-display text-lg font-semibold text-white">{esc(hits.get('heading'))}</h3>
        </div>
        {prose(hits, 'mt-3 text-[14.5px] leading-relaxed text-slate-400')}
        <ul class="mt-6 space-y-3">{bullets}</ul>
        <p class="mt-6 text-[13.5px] leading-relaxed text-slate-500">{inline(hits.get('footnote'))}</p>
      </div>
      <div class="reveal glass rounded-2xl p-8">
        <div class="flex items-center gap-3">{icon(engines.get('icon'), 'h-5 w-5 text-moss-400')}
          <h3 class="font-display text-lg font-semibold text-white">{esc(engines.get('heading'))}</h3>
        </div>
        {prose(engines, 'mt-3 text-[14.5px] leading-relaxed text-slate-400')}
        <div class="mt-6 grid gap-4 sm:grid-cols-2">{engine_cards}</div>
        <p class="mt-6 text-[13.5px] leading-relaxed text-slate-500">{inline(engines.get('footnote'))}</p>
      </div>
    </div>
  </div>
</section>"""


def render_security(security: Block, offline: Block) -> str:
    """The sandbox: what each build step can't do, what it doesn't cover, then building offline."""
    cards = "".join(f"""<div class="reveal glass glass-hover rounded-2xl p-7">
        <div class="flex h-10 w-10 items-center justify-center rounded-xl border border-moss-400/20 bg-moss-500/10">{icon(c.get('icon'), 'h-5 w-5 text-moss-400')}</div>
        <h3 class="mt-5 font-display text-lg font-semibold text-white">{esc(c.name)}</h3>
        {prose(c, 'mt-2.5 text-[14.5px] leading-relaxed text-slate-400')}
      </div>""" for c in security.items)

    limits = "".join(f'<li class="flex gap-3 text-[14px] text-slate-400">'
                     f'{icon("dot", "h-[18px] w-[18px] shrink-0 text-slate-500")}<span>{inline(p)}</span></li>'
                     for p in security.list("limits"))

    steps = "".join(f'<li class="flex gap-3 text-[14px] text-slate-400">'
                    f'{icon("check", "mt-0.5 h-[18px] w-[18px] shrink-0 text-moss-400")}<span>{inline(p)}</span></li>'
                    for p in offline.list("points"))

    return f"""<section id="security" class="relative scroll-mt-8 pt-16 pb-24 sm:pt-20 sm:pb-32">
  <span id="offline" class="absolute top-0 scroll-mt-8" aria-hidden="true"></span>
  <div class="mx-auto max-w-screen px-6">
    {section_head(security, "security")}
    <div class="mt-12 grid gap-5 md:grid-cols-2 xl:grid-cols-4">{cards}</div>
    <div class="mt-8 grid gap-5 lg:grid-cols-[1fr_1fr]">
      <div class="reveal glass rounded-2xl p-8">
        <div class="flex items-center gap-3">{icon('triangle-alert', 'h-5 w-5 text-slate-400')}
          <h3 class="font-display text-lg font-semibold text-white">{esc(security.get('limits_heading'))}</h3>
        </div>
        <p class="mt-3 text-[14.5px] leading-relaxed text-slate-400">{inline(security.get('limits_intro'))}</p>
        <ul class="mt-6 space-y-3">{limits}</ul>
      </div>
      <div class="reveal glass rounded-2xl p-8">
        <div class="flex items-center gap-3">{icon(offline.get('icon'), 'h-5 w-5 text-moss-400')}
          <h3 class="font-display text-lg font-semibold text-white">{anchor('offline', esc(offline.get('heading')))}</h3>
        </div>
        {prose(offline, 'mt-3 text-[14.5px] leading-relaxed text-slate-400')}
        <div class="theme-dark mt-6 rounded-xl border border-white/[0.08] bg-[#070A0E]/90">
          <pre class="overflow-x-auto px-4 py-4 font-mono text-[12px] leading-[1.85] text-slate-300 sm:text-[12.5px]"><code>{highlight(offline.code, offline.lang)}</code></pre>
        </div>
        <ul class="mt-6 space-y-3">{steps}</ul>
      </div>
    </div>
  </div>
</section>"""


def render_config(config: Block) -> str:
    cards = []
    for c in config.items:
        chips = "".join(f'<span class="rounded-md border border-white/[0.08] bg-white/[.03] px-2 py-1">{esc(chip)}</span>'
                        for chip in c.list("chips"))
        cards.append(f"""<a href="{c.get('href')}" class="reveal glass glass-hover group block rounded-2xl p-7">
        <div class="flex items-start justify-between">
          <div class="flex h-10 w-10 items-center justify-center rounded-xl border border-moss-400/20 bg-moss-500/10">{icon(c.get('icon'), 'h-5 w-5 text-moss-400')}</div>
          {icon('arrow-up-right', 'h-4 w-4 text-slate-600 transition group-hover:text-moss-400')}
        </div>
        <h3 class="mt-5 font-display text-lg font-semibold text-white">{esc(c.name)}</h3>
        {prose(c, 'mt-2 text-[14px] leading-relaxed text-slate-400')}
        <div class="mt-5 flex flex-wrap gap-1.5 font-mono text-[11.5px] text-slate-500">{chips}</div>
      </a>""")

    cards.append(f"""<a href="{config.get('reference_href')}" class="reveal glass glass-hover group flex flex-col justify-between rounded-2xl border-dashed p-7">
        <div>
          <div class="flex items-start justify-between">
            <div class="flex h-10 w-10 items-center justify-center rounded-xl border border-white/10 bg-white/[.04]">{icon('book-open', 'h-5 w-5 text-slate-300')}</div>
            {icon('arrow-up-right', 'h-4 w-4 text-slate-600 transition group-hover:text-moss-400')}
          </div>
          <h3 class="mt-5 font-display text-lg font-semibold text-white">{esc(config.get('reference_title'))}</h3>
          <p class="mt-2 text-[14px] leading-relaxed text-slate-400">{inline(config.get('reference_body'))}</p>
        </div>
        <span class="mt-6 inline-flex items-center gap-2 text-[13.5px] font-medium text-moss-400">{esc(config.get('reference_cta'))} {icon('arrow-right', 'h-4 w-4')}</span>
      </a>""")

    return f"""<section id="config" class="scroll-mt-8 pt-16 pb-24 sm:pt-20 sm:pb-32">
  <div class="mx-auto max-w-screen px-6">
    {section_head(config, "config")}
    <div class="mt-12 grid gap-5 md:grid-cols-2 xl:grid-cols-3">{''.join(cards)}</div>
  </div>
</section>"""


def render_enterprise(block: Block) -> str:
    cards = "".join(f"""<div class="reveal glass rounded-2xl p-6">
          {icon(c.get('icon'), 'h-5 w-5 text-moss-400')}
          <h3 class="mt-4 font-display text-[15.5px] font-semibold text-white">{esc(c.name)}</h3>
          {prose(c, 'mt-2 text-[13.5px] leading-relaxed text-slate-400')}
        </div>""" for c in block.items)

    return f"""<section id="enterprise" class="border-y border-white/[0.08] bg-white/[.012] scroll-mt-8 pt-16 pb-24 sm:pt-20 sm:pb-32">
  <div class="mx-auto max-w-screen px-6">
    <div class="grid gap-14 lg:grid-cols-[0.9fr_1.1fr] lg:items-start">
      <div class="reveal">
        <h2 class="font-display text-4xl font-semibold leading-[1.1] tracking-[-0.025em] text-white sm:text-[2.75rem]">{anchor('enterprise', inline(block.get('heading')))}</h2>
        {prose(block, 'mt-5 text-[16.5px] leading-relaxed text-slate-400')}
        <div class="mt-8">{button(block.get('cta'), 'ghost')}</div>
      </div>
      <div class="grid gap-5 sm:grid-cols-2">{cards}</div>
    </div>
  </div>
</section>"""


def render_pricing(pricing: Block, table: Block, ui: Block) -> str:
    tiers = []
    for t in pricing.items:
        featured = t.flag("featured")
        monthly, annual = t.get("price"), t.get("price_annual") or t.get("price")
        amount = (f'<span data-price-monthly="{html.escape(monthly, quote=True)}" data-price-annual="{html.escape(annual, quote=True)}">'
                  f"{esc(monthly)}</span>")
        period = f'<span class="text-[13.5px] text-slate-500">{esc(t.get("period"))}</span>' if t.get("period") else ""
        note = f'<span class="annual-note hidden">{esc(ui.get("billed_yearly"))}</span>' if annual != monthly else ""
        sub = (f'<p class="mt-1.5 text-[12.5px] text-slate-500">{esc(t.get("sub"))}'
               f'{note}</p>') if t.get("sub") else ""
        badge = (f'<div class="absolute -top-3 left-7 rounded-full border border-moss-400/30 bg-ink-950 px-3 py-1 '
                 f'font-mono text-[11px] uppercase tracking-[.14em] text-moss-400">{esc(t.get("badge"))}</div>') if t.get("badge") else ""
        label, href = split_pipe(t.get("cta"))
        cta_cls = ("mt-5 inline-flex items-center justify-center gap-2 rounded-xl bg-moss-500 px-5 py-3 text-[14px] "
                   "font-semibold text-ink-950 shadow-[0_10px_40px_-14px_rgba(16,185,129,.8)] transition hover:bg-moss-400"
                   if featured else
                   "mt-5 inline-flex items-center justify-center gap-2 rounded-xl border border-white/[0.12] bg-white/[.04] "
                   "px-5 py-3 text-[14px] font-semibold text-white transition hover:border-moss-400/40 hover:bg-white/[.08]")
        arrow = icon("arrow-right", "h-4 w-4" + ("" if featured else " text-moss-400"))
        feats = "".join(feature(inline(f)) for f in t.list("features"))
        card_cls = ("reveal glass edge-lit relative flex flex-col rounded-2xl p-7 shadow-[0_0_80px_-30px_rgba(16,185,129,.45)]"
                    if featured else "reveal glass flex flex-col rounded-2xl p-7")

        tiers.append(f"""<div class="{card_cls}">
        {badge}
        <h3 class="font-display text-xl font-semibold text-white">{esc(t.name)}</h3>
        <p class="mt-2 text-[13.5px] text-slate-400">{esc(t.get('blurb'))}</p>
        <div class="mt-6 flex items-baseline gap-2">
          <span class="font-display text-4xl font-semibold tracking-tight text-white">{amount}</span>
          {period}
        </div>
        {sub}
        <a href="{href}" class="{cta_cls}">{esc(label)} {arrow}</a>
        <div class="mt-7 rule-glow"></div>
        <ul class="mt-7 space-y-3 text-[13.5px] {'text-slate-300' if featured else 'text-slate-400'}">{feats}</ul>
      </div>""")

    cols = table.list("columns")
    head = "".join(f'<th scope="col" class="px-6 py-4 font-display text-[15px] font-semibold '
                   f'{"text-moss-400" if i == 1 else "text-white"}">{esc(c)}</th>'
                   for i, c in enumerate(cols))
    body = []
    for row in table.list("rows"):
        cells = [c.strip() for c in row.split("|")]
        tds = []
        for cell in cells[1:]:
            if cell == "yes":
                tds.append(f'<td class="px-6 py-3.5">{icon("check", "h-4 w-4 text-moss-400")}</td>')
            elif cell == "no":
                tds.append('<td class="px-6 py-3.5 text-slate-600">&mdash;</td>')
            else:
                tds.append(f'<td class="px-6 py-3.5">{inline(cell)}</td>')
        body.append(f'<tr><th scope="row" class="px-6 py-3.5 font-normal text-slate-300">'
                    f"{inline(cells[0])}</th>{''.join(tds)}</tr>")

    return f"""<section id="pricing" class="scroll-mt-8 pt-16 pb-24 sm:pt-20 sm:pb-32">
  <div class="mx-auto max-w-screen px-6">
    <div class="reveal mx-auto max-w-2xl text-center">
      <h2 class="font-display text-4xl font-semibold leading-[1.1] tracking-[-0.025em] text-white sm:text-[2.75rem]">{anchor('pricing', inline(pricing.get('heading')))}</h2>
      {prose(pricing, 'mt-5 text-[16.5px] leading-relaxed text-slate-400')}
      <p class="mt-4 text-[14px] text-slate-500">{inline(pricing.get('note'))}</p>
    </div>

    <div class="reveal mt-9 flex items-center justify-center gap-3">
      <span id="lbl-monthly" class="text-[13.5px] font-medium text-white">{esc(ui.get('monthly'))}</span>
      <button id="billing-toggle" role="switch" aria-checked="false" aria-label="{html.escape(ui.get('annual_label'), quote=True)}" class="switch relative h-6 w-11 rounded-full border border-white/[0.12] bg-white/[.06] transition-colors">
        <span class="knob absolute left-0.5 top-0.5 h-[18px] w-[18px] rounded-full bg-slate-300 transition-transform duration-200"></span>
      </button>
      <span id="lbl-annual" class="dim text-[13.5px] font-medium">{esc(ui.get('annual'))}</span>
      <span class="rounded-full border border-moss-400/25 bg-moss-500/10 px-2.5 py-0.5 font-mono text-[11px] text-moss-400">{esc(pricing.get('discount'))}</span>
    </div>

    <div class="mt-12 grid gap-5 md:grid-cols-2 xl:grid-cols-{len(pricing.items)}">{''.join(tiers)}</div>

    <div class="reveal glass mt-8 overflow-hidden rounded-2xl">
      <div class="overflow-x-auto">
        <table class="w-full min-w-[820px] text-left text-[14px]">
          <thead><tr class="border-b border-white/[0.08] text-slate-500">
            <th scope="col" class="px-6 py-4 font-medium">{esc(table.get('heading'))}</th>{head}
          </tr></thead>
          <tbody class="divide-y divide-white/[0.06] text-slate-400">{''.join(body)}</tbody>
        </table>
      </div>
    </div>

    <p class="reveal mt-6 text-center text-[13.5px] text-slate-500">{inline(pricing.get('footnote'))}</p>
  </div>
</section>"""


def render_faq(block: Block) -> str:
    items = "".join(f"""<details class="reveal glass rounded-xl px-6 py-5">
        <summary class="flex items-center justify-between gap-4">
          <span class="font-display text-[16px] font-medium text-white">{inline(q.name)}</span>
          {icon('chevron-down', 'chev h-[18px] w-[18px] shrink-0 text-slate-500')}
        </summary>
        {prose(q, 'mt-4 text-[14.5px] leading-relaxed text-slate-400')}
      </details>""" for q in block.items)

    return f"""<section id="faq" class="border-t border-white/[0.08] scroll-mt-8 pt-16 pb-24 sm:pt-20 sm:pb-32">
  <div class="mx-auto max-w-3xl px-6">
    <div class="reveal text-center">
      <h2 class="font-display text-4xl font-semibold tracking-[-0.025em] text-white">{anchor('faq', esc(block.get('heading')))}</h2>
    </div>
    <div class="mt-12 space-y-3">{items}</div>
  </div>
</section>"""


def render_cta(block: Block, ui: Block) -> str:
    cmd = block.get("command")
    return f"""<section class="pb-24 sm:pb-32">
  <div class="mx-auto max-w-screen px-6">
    <div class="reveal glass edge-lit relative overflow-hidden rounded-3xl px-6 py-16 text-center sm:px-16">
      <div class="pointer-events-none absolute inset-x-0 -top-40 h-80" style="background: radial-gradient(420px 200px at 50% 100%, rgba(16,185,129,.22), transparent 70%);"></div>
      <h2 class="relative font-display text-4xl font-semibold leading-[1.1] tracking-[-0.025em] text-white sm:text-5xl">{inline(block.get('heading'))}</h2>
      <div class="relative mx-auto mt-5 max-w-xl">{prose(block, 'text-[16.5px] leading-relaxed text-slate-400')}</div>
      <div class="relative mt-9 flex flex-col items-center justify-center gap-3 sm:flex-row">
        <div class="theme-dark group flex max-w-full items-center gap-2.5 rounded-xl border border-white/10 bg-[#070A0E]/80 px-4 py-3 font-mono text-[13px] sm:gap-3 sm:px-5 sm:text-[14px]">
          <span class="shrink-0 text-slate-600">$</span>
          <span class="text-slate-200">{esc(cmd)}</span>
          <button class="copy-inline ml-1 shrink-0 text-slate-500 transition hover:text-moss-400" data-copy="{html.escape(cmd, quote=True)}" data-copied="{html.escape(ui.get('copied'), quote=True)}" aria-label="{html.escape(ui.get('copy_command'), quote=True)}">{icon('copy', 'h-4 w-4')}</button>
        </div>
        {button(block.get('button'), 'solid')}
      </div>
    </div>
  </div>
</section>"""


def render_footer(footer: Block, meta: Block) -> str:
    cols = "".join(f"""<div>
        <p class="eyebrow text-slate-600">{esc(col.name)}</p>
        <ul class="mt-4 space-y-2.5 text-[13.5px]">{''.join(
            f'<li><a href="{href}" class="text-slate-400 transition hover:text-white">{esc(label)}</a></li>'
            for label, href in (split_pipe(l) for l in col.list('links')))}</ul>
      </div>""" for col in footer.items)

    legal = "".join(f'<a href="{href}" class="transition hover:text-slate-400">{esc(label)}</a>'
                    for label, href in (split_pipe(l) for l in footer.list("legal")))

    return f"""<footer class="border-t border-white/[0.08] py-14">
  <div class="mx-auto max-w-screen px-6">
    <div class="grid gap-10 md:grid-cols-[1.4fr_1fr_1fr_1fr]">
      <div>
        <div class="flex items-center gap-2.5">
          <svg width="22" height="22" viewBox="0 0 32 32" fill="none" aria-hidden="true">
            <path d="M16 3.2 27.4 9.6v12.8L16 28.8 4.6 22.4V9.6L16 3.2Z" stroke="#34D399" stroke-width="1.6" stroke-linejoin="round"/>
            <circle cx="16" cy="16" r="2.6" fill="#34D399"/>
          </svg>
          <span class="font-display text-[14.5px] font-semibold text-white">cargo<span class="text-moss-400"> green</span></span>
        </div>
        <p class="mt-4 max-w-xs text-[13.5px] leading-relaxed text-slate-500">{inline(footer.get('tagline'))}</p>
      </div>
      {cols}
    </div>
    <div class="mt-12 flex flex-col gap-4 border-t border-white/[0.08] pt-7 sm:flex-row sm:items-center sm:justify-between">
      <p class="font-mono text-[12px] text-slate-600">{esc(meta.get('copyright'))}</p>
      <div class="flex flex-wrap items-center gap-x-6 gap-y-2 font-mono text-[12px] text-slate-600">
        {legal}
        <span class="flex items-center gap-1.5"><span class="h-1.5 w-1.5 rounded-full bg-moss-400"></span>{esc(footer.get('status'))}</span>
      </div>
    </div>
    <p class="mt-6 max-w-3xl text-[12px] leading-relaxed text-slate-600">{inline(footer.get('disclaimer'))}</p>
  </div>
</footer>"""


# ─────────────────────────────  assembly  ─────────────────────────────

def content(lang: str) -> dict[str, Block]:
    source = LANGS[lang]
    sections = parse(source.read_text(encoding="utf-8"))

    required = ["meta", "nav", "hero", "registries", "problem", "answer", "ci",
                "install", "commands", "how", "hits", "engines", "security", "offline",
                "config", "enterprise",
                "pricing", "table", "faq", "cta", "footer", "ui"]
    missing = [name for name in required if name not in sections]
    if missing:
        raise SystemExit(f"{source.name} is missing section(s): {', '.join('## ' + m for m in missing)}")
    return sections


def render_body(lang: str, S: dict[str, Block], replay: dict) -> str:
    """Everything a language changes, wrapped in #page so the whole thing swaps in one go."""
    meta, ui = S["meta"], S["ui"]
    return "\n\n".join([
        '<div id="page">',
        f'<a href="#main" class="sr-only focus:not-sr-only focus:absolute focus:top-4 focus:left-4 focus:z-50 focus:rounded-lg focus:bg-moss-500 focus:px-4 focus:py-2 focus:text-sm focus:font-semibold focus:text-ink-950">{esc(ui.get("skip"))}</a>',
        render_nav(S["nav"], meta, ui, lang),
        '<main id="main">',
        render_hero(S["hero"], ui, replay),
        render_registries(S["registries"]),
        render_problem(S["problem"], S["answer"], S["ci"]),
        render_install(S["install"], S["commands"], ui),
        render_how(S["how"], S["hits"], S["engines"]),
        render_security(S["security"], S["offline"]),
        render_config(S["config"]),
        render_enterprise(S["enterprise"]),
        render_pricing(S["pricing"], S["table"], ui),
        render_faq(S["faq"]),
        render_cta(S["cta"], ui),
        "</main>",
        render_footer(S["footer"], meta),
        "</div>",
    ])


def build(out_path: Path) -> Path:
    langs = {lang: content(lang) for lang in LANGS}
    meta = langs["en"]["meta"]

    replay = json.loads(REPLAY.read_text(encoding="utf-8"))
    # The command is line zero of the replay; the recording only holds the output.
    lines = [[0.0, "cmd", "$ " + replay["command"]]] + replay["lines"]

    # `</` would close the inline <script> early if a log line ever contained it.
    lines_js = json.dumps(lines, separators=(",", ":")).replace("</", "<\\/")

    config_js = f"""window.CG = {{
    lines: {lines_js},
    crates: {replay['crates']},
    wall: {replay['wall']}
  }};"""

    # Template contents are inert: their ids, links and images don't exist until swapped in.
    templates = "\n".join(
        f'<template id="lang-{lang}" data-title="{html.escape(S["meta"].get("title"), quote=True)}" '
        f'data-description="{html.escape(S["meta"].get("description"), quote=True)}">\n'
        f"{render_body(lang, S, replay)}\n</template>"
        for lang, S in langs.items() if lang != "en")

    doc = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>{esc(meta.get('title'))}</title>
<meta name="description" content="{html.escape(meta.get('description'), quote=True)}" />
<meta name="theme-color" content="#05070A" media="(prefers-color-scheme: dark)" />
<meta name="theme-color" content="#F6F8F7" media="(prefers-color-scheme: light)" />
<script>
  /* Before first paint: stored choice, else the OS preference. Same for the language,
     whose page body is swapped in at the end of <body>; #page stays hidden until then. */
  (function () {{
    var t, l, langs = {json.dumps(list(LANGS))};
    try {{ t = localStorage.getItem('theme'); l = localStorage.getItem('lang'); }} catch (e) {{}}
    if (t !== 'light' && t !== 'dark') t = matchMedia('(prefers-color-scheme: light)').matches ? 'light' : 'dark';
    document.documentElement.dataset.theme = t;
    if (langs.indexOf(l) < 0) {{
      var wanted = navigator.languages || [navigator.language || ''];
      l = 'en';
      for (var i = 0; i < wanted.length; i++) {{
        var code = String(wanted[i]).slice(0, 2).toLowerCase();
        if (langs.indexOf(code) >= 0) {{ l = code; break; }}
      }}
    }}
    document.documentElement.lang = l;
    if (l !== 'en') document.documentElement.dataset.swapping = '';
  }})();
</script>
<style>[data-swapping] #page {{ visibility: hidden; }}</style>

<meta property="og:title" content="{html.escape(meta.get('og_title'), quote=True)}" />
<meta property="og:description" content="{html.escape(meta.get('og_description'), quote=True)}" />
<meta property="og:type" content="website" />
<meta property="og:url" content="{meta.get('url')}" />

<link rel="preload" href="assets/fonts/inter-latin.woff2" as="font" type="font/woff2" crossorigin>
<link rel="preload" href="assets/fonts/instrument-sans-latin.woff2" as="font" type="font/woff2" crossorigin>
<link href="assets/fonts.css" rel="stylesheet">

<style>
{TAILWIND_SLOT}
</style>
<style>
{(ASSETS / 'theme.css').read_text(encoding='utf-8').rstrip()}
</style>
</head>

<body class="font-sans text-slate-400 antialiased">
<div class="bg-stage"></div>
<div class="bg-grid"></div>
<div class="bg-grain"></div>

{render_body("en", langs["en"], replay)}

{templates}

<script>
  /* Swap in the language picked in <head>, before app.js wires anything up. */
  (function () {{
    var root = document.documentElement, t = document.getElementById('lang-' + root.lang);
    if (t) {{
      document.getElementById('page').replaceWith(t.content.cloneNode(true));
      document.title = t.dataset.title;
      document.querySelector('meta[name="description"]').content = t.dataset.description;
    }}
    delete root.dataset.swapping;
  }})();
</script>
<script>
  {config_js}
</script>
<script>
{(ASSETS / 'app.js').read_text(encoding='utf-8').rstrip()}
</script>
</body>
</html>
"""

    doc = green_words(doc)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    # Tailwind scans the page it styles, so write it once, compile, then fill the slot.
    out_path.write_text(doc, encoding="utf-8")
    doc = doc.replace(TAILWIND_SLOT, tailwind(out_path), 1)
    out_path.write_text(doc, encoding="utf-8")
    return out_path


def tailwind(page: Path) -> str:
    """Compile only the utilities the page (and app.js) use, via the Tailwind v3 CLI."""
    cmd = ["npx", "--yes", TAILWIND, "--config", str(ASSETS / "tailwind.config.js"),
           "--content", f"{page},{ASSETS / 'app.js'}", "--minify"]
    try:
        run = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, check=False)
    except OSError as err:
        raise SystemExit(f"cannot run npx (Node.js is needed to compile Tailwind): {err}")
    if run.returncode != 0 or not run.stdout.strip():
        raise SystemExit(f"tailwind failed:\n{run.stderr.strip()}")
    return run.stdout.strip()


class DevServer(http.server.ThreadingHTTPServer):
    """Serves without shouting when a browser hangs up mid-response."""

    def handle_error(self, request, client_address) -> None:
        kind = sys.exc_info()[0]
        if kind is not None and issubclass(kind, (BrokenPipeError, ConnectionResetError)):
            return  # the browser navigated away or cancelled; not our problem
        super().handle_error(request, client_address)


class DevHandler(http.server.SimpleHTTPRequestHandler):
    """Quiet, no-cache handler so a reload always shows the latest build."""

    def end_headers(self) -> None:
        self.send_header("Cache-Control", "no-store, must-revalidate")
        super().end_headers()

    def log_message(self, format, *args) -> None:
        code = str(args[1]) if len(args) > 1 else ""
        if code.startswith(("4", "5")):
            sys.stderr.write(f"  {args[0]} -> {code}\n")


def open_browser(url: str) -> str:
    """xdg-open on Linux, open on macOS. Returns whichever one worked."""
    for command in ("xdg-open", "open"):
        try:
            subprocess.Popen([command, url],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return command
        except OSError:
            continue
    return ""


def watchable() -> dict:
    return {p: p.stat().st_mtime for p in SOURCES if p.exists()}


# ─────────────────────────────  checking  ─────────────────────────────

TAGS = ("section", "div", "details", "table", "ul", "ol", "li", "pre", "script",
        "style", "header", "footer", "main", "nav", "dl", "tr", "a", "h1", "h2",
        "h3", "h4", "p", "span", "article", "button")

PATTERNS = ((r'href=""', "empty href"),
            (r"\{\{", "unreplaced placeholder"),
            (r">None<", "None leaked into output"),
            (r"\{[a-z_]+\}", "unrendered {field}"))


def check(path: Path) -> tuple[list[str], str]:
    """Sanity-check a generated page. Returns (problems, one-line summary)."""
    if not path.exists():
        return ([f"{path} does not exist"], "")

    page = path.read_text(encoding="utf-8")
    problems = []

    for tag in TAGS:
        opened = len(re.findall(r"<%s[\s>]" % tag, page))
        closed = len(re.findall(r"</%s>" % tag, page))
        if opened != closed:
            problems.append(f"unbalanced <{tag}>: {opened} open, {closed} close")

    body = re.sub(r"<(script|style)[^>]*>.*?</\1>", "", page, flags=re.S)
    for pattern, label in PATTERNS:
        if re.search(pattern, body):
            problems.append(label)

    if "<title>" not in page:
        problems.append("missing <title>")
    if 'name="description"' not in page:
        problems.append("missing meta description")

    ids = re.findall(r'id="([^"]+)"', page)
    for anchor in sorted(set(re.findall(r'href="#([^"]+)"', page))):
        if anchor and anchor not in ids:
            problems.append(f"link to #{anchor} but no element has that id")

    summary = (f"{len(page) // 1024} KB, {page.count('<section')} sections, {len(ids)} ids, "
               f"{page.count('<details')} faq entries")
    return (problems, summary)


def report(path: Path) -> bool:
    """Check and print the result. True when the page is clean."""
    problems, summary = check(path)
    name = path.relative_to(ROOT) if path.is_relative_to(ROOT) else path
    if problems:
        print(bold(f"check failed — {len(problems)} problem(s) in {name}"), file=sys.stderr)
        for problem in problems:
            print(bold(f"  ! {problem}"), file=sys.stderr)
        return False
    print(f"check passed — {name}: {summary}")
    return True


def watch(out_path: Path) -> None:
    """Build, serve dist/ on PORT, open a browser, and rebuild on every change."""
    rebuild(out_path)
    stamps = watchable()

    root = out_path.parent
    root.mkdir(parents=True, exist_ok=True)
    handler = functools.partial(DevHandler, directory=str(root))
    try:
        # Binding here means the port is already listening when the browser opens.
        httpd = DevServer(("127.0.0.1", PORT), handler)
    except OSError as err:
        raise SystemExit(f"cannot serve on port {PORT}: {err}")

    opener = open_browser(URL)
    server_thread = threading.Thread(target=httpd.serve_forever, name="http", daemon=True)
    server_thread.start()

    print(f"serving {root.name}/ at {URL}")
    print(f"watching {CONTENT.name} and {ASSETS.name}/ — ctrl-c to stop")
    if not opener:
        print(f"could not open a browser — visit {URL}")

    try:
        while True:
            current = watchable()
            if current != stamps:
                stamps = current
                rebuild(out_path, stamped=True)
            time.sleep(0.5)
    except KeyboardInterrupt:
        print("\nstopping")
    finally:
        httpd.shutdown()
        httpd.server_close()
        server_thread.join(timeout=2)


def rebuild(out_path: Path, stamped: bool = False) -> bool:
    """Build then check, reporting failures without ever raising. Used by watch mode."""
    stamp = f"[{time.strftime('%H:%M:%S')}] " if stamped else ""
    try:
        build(out_path)
    except SystemExit as err:
        print(bold(f"{stamp}{err}"), file=sys.stderr)
        return False
    except Exception as err:  # keep the watcher alive through typos
        print(bold(f"{stamp}build failed: {err}"), file=sys.stderr)
        return False

    print(f"{stamp}built {out_path.relative_to(ROOT)}")
    return report(out_path)


def main() -> None:
    args = sys.argv[1:]
    out = DEFAULT_OUT
    if "--out" in args:
        try:
            out = Path(args[args.index("--out") + 1]).resolve()
        except IndexError:
            raise SystemExit("--out needs a file path")

    if "--watch" in args:
        watch(out)
        return

    path = build(out)
    print(f"built {path} ({path.stat().st_size // 1024} KB)")
    if not report(path):
        sys.exit(1)


if __name__ == "__main__":
    main()
