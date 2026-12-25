"""Click through the labelling tab of the real window. Usage: drive_window.py <video> <scratch copy of the output folder>

The scenario sets a label, so never pass the user's own output folder.
"""
import json
import sys
import threading
import time
from pathlib import Path

import AppKit
import webview
from PyObjCTools import AppHelper

from video_anonymizer.gui import app

video, output = Path(sys.argv[1]), Path(sys.argv[2])
if output.resolve() == (Path.cwd() / "output").resolve():
    sys.exit("refusing to run on the real output folder: pass a copy")
_, window = app.create(output, Path("models"), video, config=output / "window.json")  # not the user's own choice of language
js = window.evaluate_js
failed = []


def click(selector: str) -> None:
    x, y = json.loads(js(f"""(()=>{{const e=document.querySelector({json.dumps(selector)});
        e.scrollIntoView({{block:'nearest'}});const r=e.getBoundingClientRect();
        return JSON.stringify([r.x+r.width/2,r.y+r.height/2])}})()"""))

    def send():
        native = window.native
        height = native.contentView().frame().size.height
        for kind in (AppKit.NSEventTypeLeftMouseDown, AppKit.NSEventTypeLeftMouseUp):
            native.sendEvent_(AppKit.NSEvent.mouseEventWithType_location_modifierFlags_timestamp_windowNumber_context_eventNumber_clickCount_pressure_(
                kind, (x, height - y), 0, AppKit.NSProcessInfo.processInfo().systemUptime(), native.windowNumber(),
                None, 0, 1, 1.0))

    AppHelper.callAfter(send)
    time.sleep(0.25)


def check(name: str, ok, detail="") -> None:
    print("ok  " if ok else "FAIL", name, detail, flush=True)
    if not ok:
        failed.append(name)


def page_loads(name: str, number: int, limit: float = 8) -> None:
    """The given page is shown and all its pictures arrive within `limit` seconds."""
    start = time.time()
    while time.time() - start < limit:
        shown, images, cards = json.loads(js("""JSON.stringify([page+1,
            document.querySelectorAll('#cards img').length,$('cards').children.length])"""))
        if shown == number and images == cards > 0:
            break
        time.sleep(0.1)
    else:
        return check(name, False, f"page {shown}, {images}/{cards} pictures")
    check(name, True, f"{time.time() - start:.1f} s")


def scenario() -> None:
    click("#tabs button[data-t=labeling]")
    page_loads("first page", 1)
    click("#nextPage")
    page_loads("next page", 2)
    for _ in range(6):
        click("#nextPage")
    page_loads("after fast paging", 8)
    for _ in range(6):
        click("#prevPage")
    page_loads("back to a loaded page", 2, limit=3)
    click("#nextPage")
    click("#tabs button[data-t=preview]")
    time.sleep(2.5)
    click("#tabs button[data-t=labeling]")
    page_loads("left the tab while loading", 3)
    visible = js("[...document.querySelectorAll('#cards .shot .box')].filter(b=>b.getBoundingClientRect().width>1).length")
    check("frames drawn around the objects", visible == js("$('cards').children.length"), visible)
    before = js("document.querySelector('.card .yes').classList.contains('on')")
    click(".card .yes")
    check("label button toggles", js("document.querySelector('.card .yes').classList.contains('on')") != before)


def languages() -> None:
    """The menu is a native popup that synthetic clicks cannot operate, so the choice is set like the popup does."""
    seen = {}
    for lang in js("Object.keys(LANGS)"):
        js(f"$('lang').value='{lang}';$('lang').dispatchEvent(new Event('change'))")
        time.sleep(1)
        seen[lang] = js("document.body.innerText")
        page_loads(f"cards in {lang}", js("page+1"))
        empty = js("[...document.querySelectorAll('[data-i18n]')].filter(e=>!e.textContent.trim()).length")
        check(f"no empty texts in {lang}", empty == 0, empty)
        wide = js("[...document.querySelectorAll('header,aside,.card .row')].filter(e=>e.scrollWidth>e.clientWidth+1).length")
        check(f"texts fit in {lang}", wide == 0, wide)
        check(f"choice of {lang} remembered", json.loads((output / "window.json").read_text())["language"] == lang)
    check("languages differ", len(set(seen.values())) == len(seen))


def main() -> None:
    try:
        deadline = time.time() + 20
        while not js("typeof V!=='undefined'&&!!V&&V.detected"):
            if time.time() > deadline:
                raise RuntimeError("the page did not open the video with its detections")
            time.sleep(0.2)
        js("window._errors=[];addEventListener('error',e=>_errors.push(e.message));"
           "addEventListener('unhandledrejection',e=>_errors.push(String(e.reason)))")
        scenario()
        languages()
        check("no script errors", js("_errors.length") == 0, js("_errors.join()"))
    except Exception as e:  # noqa: BLE001 - reported as a failed check
        check("scenario ran", False, repr(e))
    finally:
        window.destroy()


threading.Thread(target=main, daemon=True).start()
webview.start()
sys.exit(1 if failed else 0)
