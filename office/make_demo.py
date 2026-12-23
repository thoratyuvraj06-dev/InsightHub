"""Makes demo/, a page anyone can open to watch the example: python -m office.make_demo

It is a copy of office/page that needs no server. Any web host can show it, and a double-click on demo/index.html opens
it too. It holds no keys, no password and none of your reports. Run this again after a change to the page or to the
example.

index.html in the main folder only leads to the demo. GitHub Pages shows it at the project's short address.

When the demo is online, add its address, so that a shared link shows a picture:
    python -m office.make_demo --address https://your-name.github.io/InsightHub/demo
"""

from __future__ import annotations

import argparse
import re
import shutil
from pathlib import Path

ROOT = Path(__file__).parent.parent
PAGE = Path(__file__).parent / "page"
DEMO = ROOT / "demo"
COPIED = ("app.css", "CREDITS.txt", "fonts", "img", "icons/icon-180.png", "icons/icon-192.png")
TITLE = "InsightHub AI by Yuvraj Thorat"
ABOUT = "Watch eight AI agents make a news briefing in a pixel-art office. One of them checks every sentence against its source."


def cut(html: str, start: str, end: str, new: str) -> str:
    """Replace everything from `start` up to and including `end`. Both must be there exactly once."""
    if html.count(start) != 1 or end not in html[html.index(start) :]:
        raise ValueError(f"office/page/index.html has changed: {start!r} was not found once")
    first = html.index(start)
    return html[:first] + new + html[html.index(end, first) + len(end) :]


def link_preview(address: str = "") -> str:
    """What LinkedIn and others show for a shared link. They need the full address of the picture."""
    lines = [
        f'<meta name="description" content="{ABOUT}">',
        f'<meta property="og:title" content="{TITLE}">',
        f'<meta property="og:description" content="{ABOUT}">',
        '<meta property="og:type" content="website">',
    ]
    if address:
        address = address.rstrip("/")
        lines += [
            f'<meta property="og:url" content="{address}/">',
            f'<meta property="og:image" content="{address}/preview.png">',
            '<meta name="twitter:card" content="summary_large_image">',
        ]
    return "\n".join(lines)


def plain_scripts(folder: Path = PAGE / "js") -> dict[str, str]:
    """The page's modules as plain scripts, each one after those it needs. Browsers refuse modules on a page that was
    opened with a double-click."""
    scripts: dict[str, str] = {}

    def add(name: str) -> None:
        if name in scripts:
            return
        code = (folder / name).read_text(encoding="utf-8")
        for needed in re.findall(r"^import .* from '\./(.+)';$", code, re.M):
            add(needed)
        code = re.sub(r"^import .*\n", "", code, flags=re.M)
        scripts[name] = "'use strict';\n" + re.sub(r"^export ", "", code, flags=re.M)

    add("app.js")
    return scripts


def demo_page(html: str, address: str = "") -> str:
    """The page without what only its owner can use: signing in, settings and installing."""
    html = cut(html, "<html", ">", '<html lang="en" data-demo>')
    html = cut(html, "<title>", "</title>", f"<title>{TITLE}</title>")
    html = cut(html, '<meta name="description"', ">", link_preview(address))
    html = cut(html, '<link rel="manifest"', ">\n", "")
    html = cut(html, '<button type="button" class="go" id="play">', "</button>", '<button type="button" class="go" id="play">Watch the agents work</button>')
    html = cut(
        html,
        '<p class="hint">A recorded briefing',
        'type="submit">Sign in</button></div>',
        '<p class="hint">This is a demo: a recorded briefing with invented news. The real program reads live news and runs on its '
        "owner’s computer.</p>",
    )
    html = cut(
        html,
        "<p>Six agents read news feeds",
        "</p>",
        "<p>This demo plays a recording. Its news is invented, and the answers of the AI model are scripted.</p>\n"
        "  <p>In the real program, six agents read news feeds, official sites and market data, each in its own field. The source "
        "checker compares every sentence with the source it cites. The main agent writes the report. What you see them do in the "
        "office is what they are doing.</p>",
    )
    html = cut(html, '<div id="install">', "</div>", '<div id="install" hidden><button type="button" id="install-app"></button><p id="install-how"></p></div>')
    names = ["example.js", *plain_scripts()]
    return cut(
        html,
        '<script src="js/from-disk.js">',
        '<script type="module" src="js/app.js"></script>',
        "\n".join(f'<script src="js/{name}"></script>' for name in names),
    )


def front_page(address: str = "") -> str:
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>{TITLE}</title>
{link_preview(address)}
<meta http-equiv="refresh" content="0; url=demo/index.html">
</head>
<body><p><a href="demo/index.html">Watch the demo of InsightHub AI</a></p></body>
</html>
"""


def make(root: Path = ROOT, address: str = "") -> Path:
    folder = root / "demo"
    if folder.exists():
        shutil.rmtree(folder)
    texts = {
        root / "index.html": front_page(address),
        folder / "index.html": demo_page((PAGE / "index.html").read_text(encoding="utf-8"), address),
        folder / "js" / "example.js": f"window.RECORDING = {(PAGE / 'example.json').read_text(encoding='utf-8').strip()};\n",
        **{folder / "js" / name: code for name, code in plain_scripts().items()},
    }
    for file, text in texts.items():
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(text, encoding="utf-8", newline="\n")
    for name in COPIED:
        source, target = PAGE / name, folder / name
        target.parent.mkdir(parents=True, exist_ok=True)
        (shutil.copytree if source.is_dir() else shutil.copyfile)(source, target)
    shutil.copyfile(ROOT / "docs" / "preview.png", folder / "preview.png")
    return folder


if __name__ == "__main__":
    options = argparse.ArgumentParser(description="Makes the demo page in demo/.")
    options.add_argument("--address", default="", help="where the demo is, for example https://your-name.github.io/InsightHub/demo")
    made = make(address=options.parse_args().address)
    print(f"{sum(f.is_file() for f in made.rglob('*'))} files in {made}")
