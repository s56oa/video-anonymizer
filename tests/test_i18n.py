import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

import video_anonymizer
from video_anonymizer.gui.session import Session
from video_anonymizer.i18n import for_page, languages, pick, say, texts
from video_anonymizer.report_html import TEMPLATE, render_html

SRC = Path(video_anonymizer.__file__).parent
WINDOW = (SRC / "gui/index.html").read_text(encoding="utf-8")
PYTHON = "".join((SRC / "gui" / f).read_text(encoding="utf-8") for f in ("session.py", "app.py"))


def test_every_language_has_every_text_with_the_same_placeholders():
    marks = {c: {k: sorted(re.findall(r"\{\w+\}", v)) for k, v in texts(c).items()} for c in languages()}
    assert {"sl", "en"} <= set(languages())
    for code in languages():
        assert marks[code] == marks["en"], code
        assert all(v.strip() for v in texts(code).values()), code


def test_the_code_uses_exactly_the_texts_that_exist():
    """Dynamic keys (`'w.s_'+k`) count by their prefix."""
    used = set(re.findall(r"""["'](w\.\w+)["'](?!\s*\+)""", WINDOW))
    used |= {f"w.{k}" for k in re.findall(r"'(th_\w+)'", WINDOW)}
    used |= {f"m.{k}" for k in re.findall(r'_say\("(\w+)"', PYTHON)}
    used |= set(re.findall(r'data-i18n="(r\.\w+)"', TEMPLATE)) | {f"r.{k}" for k in re.findall(r"say\('(\w+)'(?!\s*\+)", TEMPLATE)}
    have = {k for k in texts("en") if not k.startswith("_")}
    assert used - have == set()
    dynamic = ("w.s_", "w.one_", "r.cand_")
    assert {k for k in have - used if not k.startswith(dynamic)} == {"r.face", "r.plate"}  # say(x.kind)


def test_no_text_is_left_in_the_pages_or_the_window_code():
    for source in (WINDOW, TEMPLATE, PYTHON):
        assert re.findall(r"[čšžČŠŽ]", source) == []


def test_language_is_picked_from_the_users_preferences():
    assert pick(["hr-HR", "sl-SI", "en-GB"]) == "sl"
    assert pick(["en_US"]) == "en"
    assert pick(["ja-JP"]) == pick([]) == "en"


def test_messages_follow_the_chosen_language_which_is_remembered(tmp_path):
    config = tmp_path / "settings/window.json"
    s = Session(tmp_path, tmp_path, config=config)
    with pytest.raises(RuntimeError, match="Najprej odprite video"):
        s.summary({})
    s.set_language("en")
    with pytest.raises(RuntimeError, match="Open a video first"):
        s.summary({})
    assert json.loads(config.read_text()) == {"language": "en"}
    with pytest.raises(RuntimeError):
        s.set_language("../en")


def test_texts_cannot_break_out_of_the_script():
    assert "</" not in for_page("w.")
    assert say("en", "m.not_video", name="{odd}.txt").endswith("{odd}.txt")


@pytest.mark.skipif(not shutil.which("osascript"), reason="needs the macOS JavaScript engine")
def test_review_page_script_compiles():
    card = {"key": "plate:0:1", "kind": "plate", "cand": True}
    source = render_html("clip", [card], [], 1).split("<script>")[1].split("</script>")[0]
    js = f"try{{new Function({json.dumps(source)});'ok'}}catch(e){{String(e)}}"
    assert subprocess.run(["osascript", "-l", "JavaScript", "-e", js], capture_output=True, text=True).stdout.strip() == "ok"
