"""demo/ is the page anyone may open. It must match the real page and hold nothing that belongs to its owner."""

import re

import pytest

from office.make_demo import DEMO, PAGE, ROOT, demo_page, front_page, make, plain_scripts

HTML = (PAGE / "index.html").read_text(encoding="utf-8")


def contents(folder):
    """Every file with its text. Pictures and fonts only by name: syncing or downloading can add hidden data to a picture."""
    texts = (".html", ".css", ".js", ".txt")
    return {
        file.relative_to(folder).as_posix(): file.read_text(encoding="utf-8") if file.suffix in texts else ""
        for file in folder.rglob("*")
        if file.is_file()
    }


def without_address(html):
    return re.sub(r'<meta (?:property="og:(?:url|image)"|name="twitter:card") .*>\n', "", html)


def test_the_demo_is_up_to_date(tmp_path):
    fresh, kept = contents(make(tmp_path)), contents(DEMO)
    kept["index.html"] = without_address(kept["index.html"])
    different = [name for name in fresh if fresh[name] != kept.get(name)]  # an old file that nothing uses does no harm
    assert not different, f"run: python -m office.make_demo ({different})"
    assert front_page() == without_address((ROOT / "index.html").read_text(encoding="utf-8"))


def test_visitors_get_no_password_field_and_no_settings():
    page = demo_page(HTML)
    assert "<html lang=\"en\" data-demo>" in page and "recorded briefing with invented news" in page
    for private in ('type="password"', "Sign in<", 'rel="manifest"', "Put it on your home screen"):
        assert private in HTML and private not in page, private


def test_with_an_address_a_shared_link_shows_a_picture():
    for page in (demo_page(HTML, "https://sample.github.io/InsightHub/demo/"), front_page("https://sample.github.io/InsightHub/demo")):
        assert '<meta property="og:image" content="https://sample.github.io/InsightHub/demo/preview.png">' in page
    assert "og:image" not in demo_page(HTML) + front_page()  # a shared link needs the full address of its picture
    assert (DEMO / "preview.png").read_bytes()[:4] == b"\x89PNG"


def test_the_demo_also_opens_with_a_double_click():
    """Browsers refuse modules on a page that is opened from a file, so the demo's scripts are plain ones."""
    scripts, page = plain_scripts(), demo_page(HTML)
    assert set(scripts) == {file.name for file in (PAGE / "js").glob("*.js")} - {"off.js", "from-disk.js"}
    assert re.findall(r'<script src="js/(.+?)"></script>', page) == ["example.js", *scripts] and "module" not in page
    code = "\n".join(scripts.values())
    assert not re.search(r"^(import|export) ", code, re.M)
    names = re.findall(r"^(?:async )?(?:const|let|class|function) ([\w$]+)", code, re.M)
    assert len(names) == len(set(names))  # plain scripts share their names, so none may be used twice


def test_a_change_to_the_page_that_the_demo_does_not_know_is_noticed():
    with pytest.raises(ValueError, match="has changed"):
        demo_page(HTML.replace('<div id="install">', '<div id="setup">'))
