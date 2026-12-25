import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

import video_anonymizer.gui

PAGE = (Path(video_anonymizer.gui.__file__).parent / "index.html").read_text(encoding="utf-8")


def test_every_static_control_has_a_handler():
    """The tabs once shipped without a click handler: visible, enabled and dead."""
    html, script = PAGE.split("<script>")
    ids = re.findall(r'<(?:button|select)[^>]*\bid="(\w+)"', html)
    assert len(ids) > 10
    read_only_on_use = {"grid"}  # read when a detection is started
    listed = set(re.findall(r"'(\w+)'", re.search(r"for\(const i of (\[[^\]]*\])\)\$\(i\)\.onchange", script).group(1)))
    dead = [i for i in ids if not re.search(rf"\$\('{i}'\)\.on(click|change)=", script)
            and i not in listed | read_only_on_use]
    assert dead == []
    for group in ("#tabs button", "[data-step]"):
        assert re.search(rf"querySelectorAll\('{re.escape(group)}'\)\.forEach\(b=>b\.onclick=", script), group


def test_buttons_without_id_belong_to_a_wired_group():
    html = PAGE.split("<script>")[0]
    for tag in re.findall(r"<button[^>]*>", html):
        assert " id=" in tag or "data-t=" in tag or "data-step=" in tag, tag


def _run_js(script: str) -> str:
    return subprocess.run(["osascript", "-l", "JavaScript", "-e", script], capture_output=True, text=True,
                          check=True).stdout.strip()


needs_js = pytest.mark.skipif(not shutil.which("osascript"), reason="needs the macOS JavaScript engine")


@needs_js
def test_page_script_compiles():
    """One syntax error (such as a name declared twice) leaves the whole window dead."""
    source = PAGE.split("<script>")[1].split("</script>")[0]
    assert _run_js(f"try{{new Function({json.dumps(source)});'ok'}}catch(e){{String(e)}}") == "ok"


@needs_js
def test_paging_drops_the_waiting_crops_of_pages_already_left():
    """Flipping through pages once queued 24 frame decodes per page, so the shown page stayed blank for many seconds."""
    loader = re.search(r"^const shots=new Map.*?(?=^function showPage)", PAGE, re.S | re.M).group()
    reset = re.search(r"^function showPage\(\)\{(queue=\[\];)", PAGE, re.M).group(1)
    script = """
    let V={}, asked=[], jobs=[], shown=[], failed=[];
    const api=()=>({crop:f=>{asked.push(f);const j={};jobs.push(j);
      return {then(ok){j.ok=ok;return {catch(bad){j.bad=bad;return {finally(end){j.end=end}}}}}}}});
    const finish=()=>{const j=jobs.shift();j.ok('img');j.end()};
    """ + loader + """
    const page=p=>{""" + reset + """for(let i=0;i<24;i++){const f=p*100+i;loadShot({frame:f,stream:0,box:[1,2,3,4]},()=>shown.push(f),()=>failed.push(f))}pump()};
    for(let p=0;p<6;p++)page(p);
    const flipped=asked.length;
    while(jobs.length)finish();
    const out={flipped,asked:asked.length,last:shown.filter(f=>f>=500).length};
    shown=[];page(5);out.again=shown.length;out.askedAgain=asked.length;
    page(6);const j=jobs.shift();j.bad('x');j.end();while(jobs.length)finish();
    out.failed=failed.length;out.afterFailure=shown.filter(f=>f>=600).length;
    JSON.stringify(out)"""
    out = json.loads(_run_js(script))
    assert out == {"flipped": 4, "asked": 28, "last": 24, "again": 24, "askedAgain": 28, "failed": 1, "afterFailure": 23}
