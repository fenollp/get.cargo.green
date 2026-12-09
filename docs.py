#!/usr/bin/env python3
"""Build the documentation pages that sit next to the landing page.

Usage:
    ./docs.py fetch    refresh docs/upstream/ from supergreen's main and from cargo's latest stable tag
    ./docs.py build    compose pages, render them with Material for MkDocs, publish them into the site

The trick: pages live at the site's root, so cargo.green/build documents `cargo green build`.
There is one page per subcommand cargo-green handles (read off its main.rs), one per section of
supergreen's README, and the hand-written getting started guides under docs/pages/.

`fetch` needs the network and writes docs/upstream/, which is committed: `build` needs neither the
network nor anything else than docker (it renders in a pinned squidfunk/mkdocs-material image), and
builds the same site from the same snapshot.

A command page is docs/pages/commands/<name>.md (what cargo green adds, with examples) followed by
that command's reference from the Cargo Book, as is, at the tag recorded in docs/upstream/.
"""

from __future__ import annotations

import html
import json
import os
import re
import shutil
import subprocess
import sys
import tomllib
import urllib.request
from datetime import date
from html.parser import HTMLParser

sys.dont_write_bytecode = True                 # no __pycache__/ in the site's root
from build import green_words                  # noqa: E402  "cargo green", in green, as on the landing page
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DOCS = ROOT / "docs"
PAGES = DOCS / "pages"                    # hand-written
COMMANDS = PAGES / "commands"             # what cargo green adds to each command
UPSTREAM = DOCS / "upstream"              # fetched, committed
LOCK = UPSTREAM / "upstream.json"
WORK = DOCS / ".build"                    # composed sources and rendered site; not committed
PUBLISHED = DOCS / "published.txt"        # what `build` wrote into ROOT, to clean it up next time

# Docs build in this image, pinned like everything cargo green builds.
MKDOCS_IMAGE = ("docker.io/squidfunk/mkdocs-material:9.8.2@sha256:"
                "fd13d78a4b1da637405c0336c9f0a4e0594b59271df106bd9cd64cae56cd1f38")

SUPERGREEN = "https://github.com/fenollp/supergreen"
CARGO = "https://github.com/rust-lang/cargo"
CLIPPY = "https://github.com/rust-lang/rust-clippy"
CARGO_BOOK = "https://doc.rust-lang.org/cargo"
RAW = "https://raw.githubusercontent.com"

# Where to edit what the pages show from upstream: the sources on their default branch (GitHub's
# editor ignores #anchors). Cargo's command pages are generated from its man pages.
EDIT_README = f"{SUPERGREEN}/edit/main/README.md"
EDIT_CARGO = f"{CARGO}/edit/master/doc/man/cargo-{{command}}.md"
EDIT_CLIPPY = f"{CLIPPY}/edit/master/book/src/usage.md"
# And our own pages, docs/pages/ of this site's repository: Material's edit button (overrides/partials/actions.html).
EDIT_OURS = "https://github.com/fenollp/get.cargo.green/edit/main/docs/pages/"

# Cargo's one-letter aliases, as handled in main.rs: each gets a redirect to its command's page.
ALIASES = {"b": "build", "c": "check", "d": "doc", "r": "run", "t": "test"}

# Never written by this script, whatever a docs page is called.
OURS = {"index.html", "CNAME", "README.md", "Makefile", "build.py", "record.py", "docs.py",
        "content.md", "content.fr.md"}

# Where each README section goes: (page, title in the nav). Usage is the supergreen command's.
# A section not listed here still gets a page of its own, named after it, and a warning.
SECTIONS = {
    "Installation": ("installation", "Installation"),
    "Usage": ("supergreen", None),
    "How it works": ("how-it-works", "How it works"),
    "Remote execution": ("remote-execution", "Remote execution"),
    "Caching": ("caching", "Caching"),
    "Working offline": ("working-offline", "Working offline"),
    "Security": ("security", "Security"),
    "Configuration": ("configuration", "Configuration"),
    "Crate version expressions": ("crate-version-expressions", "Crate version expressions"),
    "Alternatives": ("alternatives", "Alternatives"),
    "Origins": ("alternatives", None),   # appended to Alternatives
}
# Order of the Reference tab. Installation lives under Get started.
REFERENCE = ["how-it-works", "configuration", "caching", "remote-execution", "working-offline",
             "security", "crate-version-expressions", "alternatives"]

_COLOR = sys.stderr.isatty()


def bold(text: str) -> str:
    return f"\033[1;31m{text}\033[0m" if _COLOR else text


def warn(text: str) -> None:
    print(bold(f"warning: {text}"), file=sys.stderr)


# ─────────────────────────────  fetch  ─────────────────────────────

def get(url: str) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": "docs.py"})
    with urllib.request.urlopen(req, timeout=60) as resp:
        return resp.read().decode("utf-8")


def head_of(repo: str, ref: str = "refs/heads/main") -> str:
    out = subprocess.run(["git", "ls-remote", repo, ref], capture_output=True, text=True, check=True)
    if not out.stdout.strip():
        raise SystemExit(f"{repo} has no {ref}")
    return out.stdout.split()[0]


def handled(main_rs: str) -> list[str]:
    """The subcommands cargo-green wraps: the `handled` matches!() of its main.rs."""
    m = re.search(r"let handled = .*?matches!\(\s*arg,(.*?)\)", main_rs, re.S)
    if not m:
        raise SystemExit("main.rs: can't find `let handled = ... matches!(arg, ...)` anymore")
    names = re.findall(r'"([a-z-]+)"', re.sub(r"//[^\n]*", "", m.group(1)))
    unknown = [n for n in names if len(n) == 1 and n not in ALIASES]
    if unknown:
        raise SystemExit(f"main.rs handles aliases this script doesn't know: {unknown} (see ALIASES)")
    return names


def stable() -> tuple[str, str]:
    """(cargo version, rust version) of the current stable release, e.g. ("0.101.0", "1.100.1")."""
    manifest = tomllib.loads(get("https://static.rust-lang.org/dist/channel-rust-stable.toml"))
    cargo = manifest["pkg"]["cargo"]["version"].split()[0]
    rust = manifest["pkg"]["rust"]["version"].split()[0]
    return cargo, rust


def cargo_doc(tag: str, command: str) -> str:
    # The Cargo Book moved from src/doc/ to doc/; try where it is now first.
    for path in ("doc/book/src/commands", "src/doc/src/commands"):
        try:
            return get(f"{RAW}/rust-lang/cargo/{tag}/{path}/cargo-{command}.md")
        except urllib.error.HTTPError as err:
            if err.code != 404:
                raise
    raise SystemExit(f"cargo {tag} has no documentation for `cargo {command}`")


def fetch() -> None:
    sha = head_of(SUPERGREEN + ".git")
    readme = get(f"{RAW}/fenollp/supergreen/{sha}/README.md")
    main_rs = get(f"{RAW}/fenollp/supergreen/{sha}/cargo-green/src/main.rs")
    names = handled(main_rs)
    commands = [n for n in names if n not in ALIASES and n != "supergreen"]

    cargo, rust = stable()
    major_minor = ".".join(rust.split(".")[:2])
    clippy_tag = f"rust-{major_minor}.0"

    out = UPSTREAM / "cargo"
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    for command in commands:
        (out / f"cargo-{command}.md").write_text(cargo_doc(cargo, command), encoding="utf-8")
        print(f"  cargo {cargo}: cargo-{command}.md")
    (UPSTREAM / "clippy-usage.md").write_text(
        get(f"{RAW}/rust-lang/rust-clippy/{clippy_tag}/book/src/usage.md"), encoding="utf-8")
    (UPSTREAM / "README.md").write_text(readme, encoding="utf-8")

    lock = {
        "supergreen": {"repo": SUPERGREEN, "commit": sha},
        "handled": names,
        "cargo": {"repo": CARGO, "tag": cargo, "rust": rust},
        "clippy": {"repo": CLIPPY, "tag": clippy_tag},
        "fetched": date.today().isoformat(),
    }
    LOCK.write_text(json.dumps(lock, indent=2) + "\n", encoding="utf-8")
    print(f"fetched supergreen@{sha[:10]}, cargo {cargo} (Rust {rust}), clippy {clippy_tag}")

    missing = [c for c in commands + ["supergreen"] if not (COMMANDS / f"{c}.md").exists()]
    if missing:
        warn(f"no page in {COMMANDS.relative_to(ROOT)}/ for: {', '.join(missing)} — `build` will fail")


# ─────────────────────────────  compose  ─────────────────────────────

def front_matter(text: str) -> tuple[dict[str, str], str]:
    """`key: value` lines between --- fences, then the rest."""
    if not text.startswith("---\n"):
        return {}, text
    head, _, body = text[4:].partition("\n---\n")
    fields = {}
    for line in head.splitlines():
        key, _, value = line.partition(":")
        fields[key.strip()] = value.strip()
    return fields, body.lstrip("\n")


def yaml_str(text: str) -> str:
    return json.dumps(text, ensure_ascii=False)   # JSON strings are YAML strings


def github_slug(heading: str) -> str:
    """The anchor GitHub gives a README heading."""
    return re.sub(r"[^\w\- ]", "", heading.strip().lower()).replace(" ", "-")


def readme_sections(readme: str) -> list[tuple[str, str]]:
    """[(title, body)] of each `## ` section, code blocks being opaque."""
    sections, title, buf, fenced = [], None, [], False
    for line in readme.splitlines():
        if line.startswith("```"):
            fenced = not fenced
        if not fenced and line.startswith("## "):
            if title:
                sections.append((title, "\n".join(buf).strip() + "\n"))
            title, buf = line[3:].strip(), []
        elif title:
            buf.append(line)
    if title:
        sections.append((title, "\n".join(buf).strip() + "\n"))
    return sections


def readme_pages(readme: str) -> tuple[dict[str, list[tuple[str, str]]], dict[str, tuple[str, str]], dict[str, str]]:
    """Group README sections into pages. Returns (page -> [(title, body)], anchor -> (page, anchor), page -> nav title)."""
    pages: dict[str, list[tuple[str, str]]] = {}
    anchors: dict[str, tuple[str, str]] = {}
    titles: dict[str, str] = {}
    for title, body in readme_sections(readme):
        page, nav = SECTIONS.get(title, (None, None))
        if page is None:
            page, nav = github_slug(title), title
            warn(f"README section {title!r} is new: it gets its own page, /{page}/ (see SECTIONS)")
            REFERENCE.append(page)
        first = page not in pages
        body = gfm_lists(body)
        pages.setdefault(page, []).append((title, body))
        if nav:
            titles[page] = nav
        # The section's own anchor points at the page (or at its heading when it isn't first).
        anchors[github_slug(title)] = (page, "" if first else github_slug(title))
        fenced = False
        for line in body.splitlines():
            if line.startswith("```"):
                fenced = not fenced
            m = not fenced and re.match(r"^#{3,6} (.+)$", line)
            if m:
                anchors[github_slug(m.group(1))] = (page, github_slug(m.group(1)))
    return pages, anchors, titles


LIST_ITEM = re.compile(r"^( *)(?:[*+-]|\d{1,9}[.)])[ \t]")


def gfm_lists(text: str) -> str:
    """Lists as GitHub reads them (the README's, and ours under docs/pages/), written so
    Python-Markdown reads them the same:
    - GitHub starts a list right under a paragraph; Python-Markdown needs a blank line first, or
      the `* item` lines run on as text;
    - GitHub nests an item indented by 2 or 3 spaces; Python-Markdown wants 4 per level, or the
      sub-items flatten into their parent's text.
    Code blocks are left alone."""
    out: list[str] = []
    stack: list[tuple[int, int]] = []     # (indent in the source, indent written) of the open items
    fenced = after_blank = False
    for line in text.splitlines():
        if line.lstrip().startswith(("```", "~~~")):
            fenced = not fenced
            stack = [] if not line[0].isspace() else stack
        elif not fenced:
            indent = len(line) - len(line.lstrip(" "))
            item = LIST_ITEM.match(line)
            if item:
                if out and out[-1].strip() and not stack:
                    out.append("")
                while stack and stack[-1][0] > indent:
                    stack.pop()
                if stack and stack[-1][0] == indent:
                    written = stack.pop()[1]
                elif stack:
                    written = stack[-1][1] + 4
                else:
                    written = 0 if indent < 4 else indent
                stack.append((indent, written))
                line = " " * written + line[indent:]
            elif line.strip() and stack:
                if after_blank and not indent:
                    stack = []        # a paragraph after the list
                else:                 # an item's own text, moved along with its item
                    owner = [w - i for i, w in stack if i < indent]
                    line = " " * (indent + (owner[-1] if owner else 0)) + line[indent:]
            after_blank = not line.strip()
        out.append(line)
    return "\n".join(out) + ("\n" if text.endswith("\n") else "")


def rewrite_readme_links(text: str, page: str, anchors: dict[str, tuple[str, str]], commit: str) -> str:
    """Point README links at the pages their targets went to, and repository paths at GitHub."""
    def link(m: re.Match) -> str:
        label, target = m.group(1), m.group(2)
        if target.startswith("#"):
            key = target[1:].lower()
            if key not in anchors:
                warn(f"/{page}/: README link to {target} has no target; left as is")
                return m.group(0)
            to, anchor = anchors[key]
            here = "" if to == page else f"{to}.md"
            return f"[{label}]({here}{'#' + anchor if anchor else ''})" if (here or anchor) else f"[{label}](#)"
        if target.startswith("./") or not re.match(r"^[a-z]+:", target):
            path = target.removeprefix("./")
            return f"[{label}]({SUPERGREEN}/blob/{commit}/{path})"
        return m.group(0)
    return re.sub(r"(?<!!)\[([^\]]+)\]\(([^)\s]+)\)", link, text)


def shift_headings(text: str, by: int) -> str:
    """Demote markdown headings by `by` levels, outside of code blocks."""
    out, fenced = [], False
    for line in text.splitlines():
        if line.startswith("```"):
            fenced = not fenced
        if not fenced and re.match(r"^#{1,5} ", line):
            line = "#" * by + line
        out.append(line)
    return "\n".join(out) + "\n"


def rewrite_cargo_links(text: str, commands: set[str], book: str) -> str:
    """The Cargo Book's relative links, made absolute, except those to commands we document."""
    def target(href: str) -> str:
        if re.match(r"^[a-z]+:|^#", href):
            return href
        path, _, frag = href.partition("#")
        frag = "#" + frag if frag else ""
        m = re.fullmatch(r"cargo-([a-z-]+)\.(?:md|html)", path)
        if m and m.group(1) in commands:
            return f"../{m.group(1)}/{frag}"
        path = re.sub(r"\.md$", ".html", path)
        if path.startswith("../../"):            # out of the Cargo Book: rustc, clippy, ...
            return "https://doc.rust-lang.org/" + path[6:] + frag
        if path.startswith("../"):
            return f"{book}/{path[3:]}{frag}"
        return f"{book}/commands/{path}{frag}"

    text = re.sub(r'href="([^"]+)"', lambda m: f'href="{target(m.group(1))}"', text)
    text = re.sub(r"^(\[[^\]]+\]: )(\S+)", lambda m: m.group(1) + target(m.group(2)), text, flags=re.M)
    return re.sub(r"(?<!!)\]\(([^)\s]+)\)", lambda m: f"]({target(m.group(1))})", text)


def absolute_page_links(text: str, commands: set[str]) -> str:
    """Our rewritten `../build/` links, as mkdocs-checked links to the page's source."""
    return re.sub(r"\]\(\.\./([a-z-]+)/(#[^)]*)?\)",
                  lambda m: f"]({m.group(1)}.md{m.group(2) or ''})" if m.group(1) in commands else m.group(0),
                  text)


PENCIL = ('<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" '
          'stroke-linejoin="round" aria-hidden="true"><path d="M21.174 6.812a1 1 0 0 0-3.986-3.987L3.842 16.174a2 2 0 0 0-.5.83'
          'l-1.321 4.352a.5.5 0 0 0 .623.622l4.353-1.32a2 2 0 0 0 .83-.497z"/><path d="m15 5 4 4"/></svg>')


def with_edit(text: str, url: str) -> str:
    """A page's source, with `edit: url` in its front matter."""
    if text.startswith("---\n"):
        return f"---\nedit: {url}\n" + text[4:]
    return f"---\nedit: {url}\n---\n\n" + text


def edit_link(url: str, what: str) -> str:
    """A pencil after an upstream note, to edit that source on GitHub."""
    label = html.escape(f"Edit {what} on GitHub", quote=True)
    return f' <a class="edit" href="{url}" title="{label}" aria-label="{label}">{PENCIL}</a>'


def command_page(command: str, lock: dict, commands: set[str]) -> str:
    fields, body = front_matter((COMMANDS / f"{command}.md").read_text(encoding="utf-8"))
    body = gfm_lists(body)
    tag, rust = lock["cargo"]["tag"], lock["cargo"]["rust"]
    book = CARGO_BOOK
    aliases = [a for a, c in ALIASES.items() if c == command and a in lock["handled"]]

    upstream = (UPSTREAM / "cargo" / f"cargo-{command}.md").read_text(encoding="utf-8")
    upstream = re.sub(r"\A# [^\n]*\n", "", upstream)              # our title replaces cargo-build(1)
    upstream = rewrite_cargo_links(upstream, commands, book)
    upstream = absolute_page_links(upstream, commands)
    upstream = shift_headings(upstream, 1)

    source = f"{CARGO}/blob/{tag}/doc/book/src/commands/cargo-{command}.md"
    parts = [
        "---",
        f"title: {yaml_str('cargo green ' + command)}",
        f"description: {yaml_str(fields.get('description', ''))}",
        f"edit: {EDIT_OURS}commands/{command}.md",
        "---",
        "",
        f'# cargo <span class="hl">green</span> {command}',
        "",
        f'<p class="lede">{fields.get("lede", "")}</p>' if fields.get("lede") else "",
        "",
        body.rstrip(),
        "",
    ]
    if aliases:
        parts += ["", "!!! tip \"Alias\"",
                  "    " + ", ".join(f"`cargo green {a}`" for a in aliases)
                  + f" is short for `cargo green {command}`, as with `cargo`.", ""]
    parts += [
        f"## `cargo {command}` reference",
        "",
        f'<div class="upstream" markdown>Everything below is <a href="{book}/commands/cargo-{command}.html">'
        f"Cargo's own documentation</a> for `cargo {command}`, from [cargo {tag}]({source}) (Rust {rust}). "
        f"`cargo green {command}` takes the same options and passes them on to `cargo`."
        f"{edit_link(EDIT_CARGO.format(command=command), f'the cargo-{command} man page')}</div>",
        "",
        upstream.strip(),
        "",
    ]
    if command == "clippy":
        clippy = (UPSTREAM / "clippy-usage.md").read_text(encoding="utf-8")
        clippy = re.sub(r"\A# [^\n]*\n", "", clippy)
        clippy = re.sub(r"\]\(([a-z_/-]+)\.md(#[^)]*)?\)",
                        lambda m: f"](https://doc.rust-lang.org/clippy/{m.group(1)}.html{m.group(2) or ''})", clippy)
        clippy = re.sub(r"^\[([^\]]+)\]: ([a-z_/-]+)\.md(#\S*)?$",
                        lambda m: f"[{m.group(1)}]: https://doc.rust-lang.org/clippy/{m.group(2)}.html{m.group(3) or ''}",
                        clippy, flags=re.M)
        clippy_tag = lock["clippy"]["tag"]
        parts += [
            "## Clippy usage",
            "",
            f'<div class="upstream" markdown>From the Clippy Book\'s '
            f'[Usage]({CLIPPY}/blob/{clippy_tag}/book/src/usage.md) chapter, at `{clippy_tag}`.'
            f'{edit_link(EDIT_CLIPPY, "the Usage chapter")}</div>',
            "",
            shift_headings(clippy, 1).strip(),
            "",
        ]
    return "\n".join(parts)


def readme_page(page: str, sections: list[tuple[str, str]], title: str, lock: dict,
                anchors: dict[str, tuple[str, str]], intro: str = "") -> str:
    commit = lock["supergreen"]["commit"]
    parts = ["---", f"title: {yaml_str(title)}", "---", "", f"# {title}", ""]
    if intro:
        parts += [intro.rstrip(), ""]
    for i, (heading, body) in enumerate(sections):
        if i:
            parts += [f"## {heading}", ""]
        parts += [rewrite_readme_links(body, page, anchors, commit).rstrip(), ""]
    parts += ["", f'<div class="upstream" markdown>This page is the *{sections[0][0]}* section of '
                  f"[supergreen's README]({SUPERGREEN}/blob/{commit}/README.md#{github_slug(sections[0][0])})."
                  f"{edit_link(EDIT_README, 'the README')}</div>", ""]
    return "\n".join(parts)


def compose(lock: dict) -> tuple[Path, list[str]]:
    """Write every page's source and mkdocs.yml under WORK. Returns (config path, commands)."""
    if WORK.exists():
        shutil.rmtree(WORK)
    src = WORK / "src"
    shutil.copytree(PAGES, src, ignore=shutil.ignore_patterns("commands"))
    for page in src.rglob("*.md"):             # hand-written, so written as on GitHub too
        text = gfm_lists(page.read_text(encoding="utf-8"))
        page.write_text(with_edit(text, EDIT_OURS + page.relative_to(src).as_posix()), encoding="utf-8")
    shutil.copytree(DOCS / "overrides", WORK / "overrides")

    names = lock["handled"]
    commands = [n for n in names if n not in ALIASES and n != "supergreen"]
    documented = set(commands) | {"supergreen"}
    missing = [c for c in sorted(documented) if not (COMMANDS / f"{c}.md").exists()]
    if missing:
        raise SystemExit(f"main.rs handles {', '.join(missing)}: write {COMMANDS.relative_to(ROOT)}/<name>.md for each")
    extra = sorted(p.stem for p in COMMANDS.glob("*.md") if p.stem not in documented)
    if extra:
        warn(f"{COMMANDS.relative_to(ROOT)}/ documents what main.rs no longer handles: {', '.join(extra)}")

    for command in commands:
        (src / f"{command}.md").write_text(command_page(command, lock, set(commands)), encoding="utf-8")

    # The commands index: a card per command, with its lede.
    cards = []
    for command in commands + ["supergreen"]:
        lede = front_matter((COMMANDS / f"{command}.md").read_text(encoding="utf-8"))[0].get("lede", "")
        cards.append(f"-   [**`cargo green {command}`**]({command}.md)\n\n    {lede}\n")
    index = src / "commands.md"
    index.write_text(index.read_text(encoding="utf-8").replace(
        "{{ commands }}", '<div class="grid cards" markdown>\n\n' + "\n".join(cards) + "\n</div>"), encoding="utf-8")

    readme = (UPSTREAM / "README.md").read_text(encoding="utf-8")
    pages, anchors, titles = readme_pages(readme)
    for page, sections in pages.items():
        if page == "supergreen":
            continue
        (src / f"{page}.md").write_text(readme_page(page, sections, titles[page], lock, anchors), encoding="utf-8")

    # `cargo green supergreen`: our words, then the README's usage.
    fields, body = front_matter((COMMANDS / "supergreen.md").read_text(encoding="utf-8"))
    body = gfm_lists(body)
    usage = rewrite_readme_links(pages["supergreen"][0][1], "supergreen", anchors, lock["supergreen"]["commit"])
    (src / "supergreen.md").write_text("\n".join([
        "---", f"title: {yaml_str('cargo green supergreen')}",
        f"description: {yaml_str(fields.get('description', ''))}",
        f"edit: {EDIT_OURS}commands/supergreen.md", "---", "",
        "# cargo green supergreen", "",
        f'<p class="lede">{fields.get("lede", "")}</p>' if fields.get("lede") else "", "",
        body.replace("{{ usage }}", usage.strip()).rstrip(), ""]), encoding="utf-8")

    config = (DOCS / "mkdocs.yml").read_text(encoding="utf-8")
    cmd_nav = "".join(f"      - {c}.md\n" for c in commands + ["supergreen"])
    ref_nav = "".join(f"      - {p}.md\n" for p in REFERENCE if p in pages)
    config = config.replace("      # commands: filled in by docs.py, one page per subcommand main.rs handles\n", cmd_nav)
    config = config.replace("      # reference: filled in by docs.py, one page per section of supergreen's README\n", ref_nav)
    if "filled in by docs.py" in config:
        raise SystemExit("docs/mkdocs.yml: lost track of the nav placeholders")
    path = WORK / "mkdocs.yml"
    path.write_text(config, encoding="utf-8")
    return path, commands


# ─────────────────────────────  render & publish  ─────────────────────────────

def render(config: Path) -> Path:
    # Files the container writes must end up ours: with rootless docker its root is us already.
    info = subprocess.run(["docker", "info", "--format", "{{.SecurityOptions}}"], capture_output=True, text=True)
    user = [] if "rootless" in info.stdout else ["--user", f"{os.getuid()}:{os.getgid()}"]
    cmd = ["docker", "run", "--rm", *user, "--network=none", "--env", "NO_MKDOCS_2_WARNING=1",
           "-v", f"{WORK}:/docs", MKDOCS_IMAGE, "build", "--config-file", f"/docs/{config.name}"]
    run = subprocess.run(cmd, capture_output=True, text=True)
    noise = ("INFO", "Cleaning site directory", "Building documentation", "Documentation built")
    for line in (run.stdout + run.stderr).splitlines():
        if line.strip() and not any(n in line for n in noise):
            print(line, file=sys.stderr)
    if run.returncode != 0:
        raise SystemExit("mkdocs build failed")
    return WORK / "site"


class Landing(HTMLParser):
    """The landing page's English text, cut where its headings link to themselves (#problem,
    #how, ...): one search entry per piece, the text above the first one being the page's own."""

    SKIP = {"script", "style", "svg", "template", "button", "select"}
    BLOCKS = {"p", "li", "dt", "dd", "h1", "h2", "h3", "h4", "summary", "pre", "td", "th", "div", "section", "details"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.entries = [{"location": "", "title": "", "text": []}]
        self.skipping = 0
        self.in_main = False
        self.in_title = self.in_heading_link = False
        self.in_pre = False
        self.heading: list[str] = []

    def handle_starttag(self, tag: str, attrs: list) -> None:
        a = dict(attrs)
        if tag == "main" and a.get("id") == "main":
            self.in_main = True
        if tag == "title":
            self.in_title = True
        if not self.in_main:
            return
        if tag in self.SKIP or a.get("id") == "term" or "hidden" in a:
            self.skipping += 1
        elif self.skipping:
            return
        elif tag == "a" and "heading-link" in (a.get("class") or "").split() and a.get("href", "").startswith("#"):
            self.entries.append({"location": a["href"], "title": "", "text": []})
            self.in_heading_link, self.heading = True, []
        elif tag in self.BLOCKS:
            self.entries[-1]["text"].append("\n")
            self.in_pre = self.in_pre or tag == "pre"
        elif tag == "code":
            self.entries[-1]["text"].append("<code>")

    def handle_startendtag(self, tag: str, attrs: list) -> None:
        if self.in_main and not self.skipping and tag == "br":
            self.entries[-1]["text"].append(" ")

    def handle_endtag(self, tag: str) -> None:
        if tag == "title":
            self.in_title = False
        if not self.in_main:
            return
        if tag == "main":
            self.in_main = False
        elif self.skipping:
            if tag in self.SKIP or tag == "div":   # #term and [hidden] are divs; good enough for this page
                self.skipping -= 1
        elif tag == "a" and self.in_heading_link:
            self.in_heading_link = False
            self.entries[-1]["title"] = " ".join("".join(self.heading).split())
        elif tag == "code":
            self.entries[-1]["text"].append("</code>")
        elif tag in self.BLOCKS:
            self.entries[-1]["text"].append("\n")
            self.in_pre = self.in_pre and tag != "pre"

    def handle_data(self, data: str) -> None:
        if self.in_title and not self.entries[0]["title"]:
            self.entries[0]["title"] = " ".join(data.split())
        if not self.in_main or self.skipping:
            return
        if self.in_heading_link:
            self.heading.append(data)
        else:
            if self.in_pre:   # a code block's lines stay together, as one paragraph
                data = data.replace("\n", "\0")
            self.entries[-1]["text"].append(html.escape(data, quote=False))


def landing_search(page: Path) -> list[dict[str, str]]:
    """Search entries for the landing page (index.html, from ./build.py), in mkdocs' format."""
    english = page.read_text(encoding="utf-8").split("<template", 1)[0]
    parser = Landing()
    parser.feed(english)
    # The header's link to a section names it ("Enterprise"), often in words its heading doesn't use.
    header = re.search(r'<header id="nav".*?</header>', english, re.S)
    names = dict(reversed(re.findall(r'<a href="(#[\w-]+)"[^>]*>([^<]+)</a>', header.group(0) if header else "")))
    docs = []
    for entry in parser.entries:
        name = names.get(entry["location"], "")
        if name and name.lower() not in entry["title"].lower():
            entry["text"].insert(0, html.escape(name, quote=False) + "\n")
        paragraphs = ["".join(p.split()) and " ".join(p.split()) for p in "".join(entry["text"]).split("\n")]
        text = " ".join(f"<p>{p}</p>" for p in paragraphs if p).replace("\0", "\n")
        text = re.sub(r"<code>\s*</code>", "", text)
        if entry["title"] and text:
            docs.append({"location": entry["location"], "title": entry["title"], "text": text})
    return docs


def add_landing(site: Path) -> int:
    """Index the landing page next to the docs, so that searching from any page finds both."""
    page = ROOT / "index.html"
    if not page.exists():
        warn("no index.html to index: run `make` first, then `make docs`, or search won't find the landing page")
        return 0
    path = site / "search" / "search_index.json"
    index = json.loads(path.read_text(encoding="utf-8"))
    entries = landing_search(page)
    index["docs"] = entries + index["docs"]
    path.write_text(json.dumps(index, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    return len(entries)


def redirect(to: str) -> str:
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>Redirecting…</title>
<link rel="canonical" href="{to}">
<meta name="robots" content="noindex">
<meta http-equiv="refresh" content="0; url={to}">
<script>location.replace({json.dumps(to)} + location.hash)</script>
</head>
<body><a href="{to}">{to}</a></body>
</html>
"""


def publish(site: Path, lock: dict) -> list[str]:
    """Copy the rendered site into ROOT, next to the landing page. Removes what an earlier build
    wrote and this one didn't. Refuses to overwrite a file it didn't write itself."""
    for alias, command in ALIASES.items():
        if alias in lock["handled"]:
            (site / alias).mkdir(exist_ok=True)
            (site / alias / "index.html").write_text(redirect(f"../{command}/"), encoding="utf-8")

    before = set(PUBLISHED.read_text(encoding="utf-8").split()) if PUBLISHED.exists() else set()
    files = sorted(str(p.relative_to(site)) for p in site.rglob("*") if p.is_file())
    for rel in files:
        if rel in OURS or rel.split("/")[0] in ("docs", ".git"):
            raise SystemExit(f"the docs would overwrite {rel}: rename that page")
        dest = ROOT / rel
        if dest.exists() and rel not in before:
            raise SystemExit(f"the docs would overwrite {rel}, which they didn't write: rename that page")
    for rel in sorted(before - set(files)):
        stale = ROOT / rel
        if stale.is_file():
            stale.unlink()
            parent = stale.parent
            while parent != ROOT and not any(parent.iterdir()):
                parent.rmdir()
                parent = parent.parent
    for rel in files:
        dest = ROOT / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(site / rel, dest)
    PUBLISHED.write_text("\n".join(files) + "\n", encoding="utf-8")
    return files


def build() -> None:
    lock = json.loads(LOCK.read_text(encoding="utf-8"))
    config, commands = compose(lock)
    site = render(config)
    for page in site.rglob("*.html"):
        page.write_text(green_words(page.read_text(encoding="utf-8")), encoding="utf-8")
    landing = add_landing(site)
    files = publish(site, lock)
    pages = sum(1 for f in files if f.endswith("index.html"))
    print(f"built {pages} docs pages ({len(commands)} commands) from supergreen@{lock['supergreen']['commit'][:10]}, "
          f"cargo {lock['cargo']['tag']}, and {landing} search entries for the landing page: "
          f"{len(files)} files listed in {PUBLISHED.relative_to(ROOT)}")


def main() -> None:
    args = sys.argv[1:]
    if args == ["fetch"]:
        fetch()
    elif args == ["build"]:
        build()
    else:
        print(__doc__.strip(), file=sys.stderr)
        raise SystemExit(2)


if __name__ == "__main__":
    main()
