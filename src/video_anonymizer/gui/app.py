"""The pywebview window: file dialogs and lifecycle around `Session`. The page is loaded as a string, so there is no
local web server; unblurred pixels only ever travel over the in-process bridge."""
import json
import threading
from pathlib import Path

import webview

from ..i18n import for_page, languages, system_language
from ..media import VIDEO_EXTENSIONS
from .session import Session


CONFIG = Path.home() / "Library/Application Support/video-anonymizer/window.json"


def _language(config: Path | None) -> str:
    """The language chosen in the window before, else the first one of the system that we have."""
    try:
        lang = json.loads(config.read_text())["language"] if config else None
    except (OSError, ValueError, KeyError, TypeError):
        lang = None
    return lang if lang in languages() else system_language()


class Api(Session):
    """`Session` plus what needs the window."""

    def __init__(self, output: Path, models_dir: Path, first: Path | None = None,
                 config: Path | None = None):
        super().__init__(output, models_dir, language=_language(config), config=config)
        self._window: webview.Window | None = None
        self._first = first

    def start(self) -> dict:
        """First call of the page: opens the video given on the command line, if any."""
        first, self._first = self._first, None
        return self.open(str(first)) if first else self.state()

    def choose_video(self) -> dict | None:
        types = (f"Video ({';'.join('*' + e for e in sorted(VIDEO_EXTENSIONS))})",)
        picked = self._window.create_file_dialog(webview.FileDialog.OPEN, file_types=types)
        return self.open(picked[0]) if picked else None

    def choose_output(self) -> dict | None:
        picked = self._window.create_file_dialog(webview.FileDialog.FOLDER)
        if not picked:
            return None
        with self._lock:
            self._refuse_while_running()
            before = self._output
            self._output = Path(picked[0] if isinstance(picked, (list, tuple)) else picked)
            try:
                return self.open(str(self._video.info.path)) if self._video else self.state()
            except Exception:
                self._output = before  # the open video still belongs to the old folder
                raise


def create(output: Path, models_dir: Path, first: Path | None = None,
           config: Path | None = CONFIG) -> tuple[Api, webview.Window]:
    api = Api(output, models_dir, first, config)
    html = (Path(__file__).parent / "index.html").read_text(encoding="utf-8")
    html = html.replace("__I18N__", for_page("w.")).replace("__LANG__", api._language)
    window = webview.create_window("Video Anonymizer", html=html, js_api=api, width=1360, height=880,
                                   min_size=(980, 640), text_select=False)
    api._window = window

    def closing():
        if api._job.get("running"):
            # From another thread: the page cannot answer while the window's own thread waits for this handler.
            msg = json.dumps(api._say("closing"))
            threading.Thread(target=lambda: window.evaluate_js(f"toast({msg})"), daemon=True).start()
            return False
        return True

    window.events.closing += closing
    return api, window


def run(output: Path, models_dir: Path, first: Path | None = None) -> int:
    api, _ = create(output, models_dir, first)
    webview.start()
    api.cancel()  # e.g. Cmd-Q during a job: let it clean up its partial file
    if api._thread:
        api._thread.join(timeout=30)
    return 0
