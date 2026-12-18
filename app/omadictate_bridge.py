#!/usr/bin/env python3
"""Headless text-only reading bridge for the Omarchy bar widget.

Reads the same state file as the desktop app, opens the last document on its
saved page, and streams the page aloud. It prints one JSON object per line on
stdout (the current lyric-style view) and accepts simple commands on stdin:

    toggle | play | pause | stop | sync | quit
"""

from __future__ import annotations

import json
import os
import queue
import sys
import threading
import time
from pathlib import Path

import gi

gi.require_version("Gst", "1.0")
from gi.repository import GLib, Gst  # noqa: E402

from pdf_read_aloud_engine import (  # noqa: E402
    TimedHighlight,
    WordBox,
    _tokens,
    analyze_page,
    extract_page,
    page_count,
    reading_chunks,
    stream_page,
)

Gst.init(None)

STATE_DIR = Path(os.environ.get("XDG_STATE_HOME", Path.home() / ".local/state")) / "omadictate"
STATE_FILE = STATE_DIR / "state.json"
HANDOFF_FILE = STATE_DIR / "handoff.json"

HIGHLIGHT_COLORS = ("#FFD166", "#67E8B3", "#63B3FF", "#FF7BAC", "#B794F4")

DEFAULT_SETTINGS = {
    "voice": "en-US-AvaMultilingualNeural",
    "rate": 165,
    "highlight": 0,
    "color": 0,
    "skip_graphics": False,
    "skip_line_numbers": False,
    "bar_ticker": True,
    "view": "pdf",
    "library_folder": "",
}


def read_state() -> tuple[dict, str, int]:
    settings = dict(DEFAULT_SETTINGS)
    documents: dict = {}
    last = ""
    try:
        raw = json.loads(STATE_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raw = {}
    if isinstance(raw, dict):
        saved_settings = raw.get("settings")
        if isinstance(saved_settings, dict):
            for key, value in DEFAULT_SETTINGS.items():
                if isinstance(saved_settings.get(key), type(value)):
                    settings[key] = saved_settings[key]
        saved_docs = raw.get("documents")
        if isinstance(saved_docs, dict):
            for path, entry in list(saved_docs.items())[:500]:
                if isinstance(entry, dict) and isinstance(entry.get("page"), int):
                    item = {"page": max(0, entry["page"])}
                    if isinstance(entry.get("paragraph"), int):
                        item["paragraph"] = max(0, entry["paragraph"])
                    documents[str(path)] = item
        if isinstance(raw.get("last_document"), str):
            last = raw["last_document"]
    if not last or not Path(last).is_file():
        last = ""
        for candidate in reversed(list(documents)):
            if Path(candidate).is_file():
                last = candidate
                break
    page = int(documents.get(last, {}).get("page", 0))
    return settings, last, page


def read_paragraph(path: str) -> int:
    if not path:
        return 0
    try:
        raw = json.loads(STATE_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return 0
    docs = raw.get("documents") if isinstance(raw, dict) else None
    entry = docs.get(path) if isinstance(docs, dict) else None
    value = entry.get("paragraph") if isinstance(entry, dict) else None
    return max(0, int(value)) if isinstance(value, int) else 0


_last_paragraph_save = (0.0, 0, 0)


def save_paragraph(path: str, page: int, paragraph: int) -> None:
    try:
        raw = json.loads(STATE_FILE.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            raw = {}
    except (OSError, ValueError):
        raw = {}
    documents = raw.get("documents")
    if not isinstance(documents, dict):
        documents = {}
        raw["documents"] = documents
    entry = documents.get(path)
    if not isinstance(entry, dict):
        entry = {}
        documents[path] = entry
    global _last_paragraph_save
    now = time.time()
    last_t, last_page, last_para = _last_paragraph_save
    if entry.get("paragraph") == int(paragraph) and entry.get("page") == int(page):
        return
    if now - last_t < 0.8 and last_page == int(page) and last_para == int(paragraph):
        return
    _last_paragraph_save = (now, int(page), int(paragraph))
    entry["paragraph"] = int(paragraph)
    entry["page"] = int(page)
    raw["last_document"] = path
    try:
        STATE_DIR.mkdir(parents=True, exist_ok=True)
        tmp = STATE_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(raw, indent=2), encoding="utf-8")
        os.replace(tmp, STATE_FILE)
    except OSError:
        pass


def save_page(path: str, page: int) -> None:
    try:
        raw = json.loads(STATE_FILE.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            raw = {}
    except (OSError, ValueError):
        raw = {}
    documents = raw.get("documents")
    if not isinstance(documents, dict):
        documents = {}
        raw["documents"] = documents
    entry = documents.get(path)
    if not isinstance(entry, dict):
        entry = {}
        documents[path] = entry
    changed = entry.get("page") != int(page) or raw.get("last_document") != path
    entry["page"] = int(page)
    raw["last_document"] = path
    entry.setdefault("paragraph", 0)
    if not changed:
        return
    try:
        STATE_DIR.mkdir(parents=True, exist_ok=True)
        tmp = STATE_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(raw, indent=2), encoding="utf-8")
        os.replace(tmp, STATE_FILE)
    except OSError:
        pass


def ends_sentence(text: str) -> bool:
    stripped = text.rstrip("\"'”’»)]}")
    return stripped.endswith((".", "!", "?", "…"))


def build_phrases(
    words: tuple[WordBox, ...],
) -> tuple[list[list[tuple[str, int]]], list[tuple[str, int, int]]]:
    """Group words into sentence-like lyric lines and a token index."""
    raw: list[list[tuple[str, list[str]]]] = []
    current: list[tuple[str, list[str]]] = []
    block = None
    for word in words:
        if block is not None and word.block != block and current:
            raw.append(current)
            current = []
        block = word.block
        if not word.text.strip():
            continue
        current.append((word.text, _tokens(word.text)))
        if ends_sentence(word.text):
            raw.append(current)
            current = []
    if current:
        raw.append(current)

    phrases: list[list[tuple[str, int]]] = []
    token_index: list[tuple[str, int, int]] = []
    word_index = 0
    for phrase_index, entries in enumerate(raw):
        display: list[tuple[str, int]] = []
        for word_text, tokens in entries:
            display.append((word_text, word_index))
            for token in tokens:
                token_index.append((token, phrase_index, word_index))
            word_index += 1
        phrases.append(display)
    return phrases, token_index


def create_stream_pipeline() -> tuple[Gst.Pipeline, Gst.Element]:
    pipeline = Gst.Pipeline.new(None)
    source = Gst.ElementFactory.make("appsrc", None)
    decoder = Gst.ElementFactory.make("decodebin", None)
    convert = Gst.ElementFactory.make("audioconvert", None)
    resample = Gst.ElementFactory.make("audioresample", None)
    sink = Gst.ElementFactory.make("autoaudiosink", None)
    if not all((pipeline, source, decoder, convert, resample, sink)):
        raise RuntimeError("GStreamer audio streaming plugins are unavailable")
    source.set_property(
        "caps",
        Gst.Caps.from_string("audio/mpeg,mpegversion=1,layer=3,rate=24000,channels=1"),
    )
    source.set_property("format", Gst.Format.TIME)
    source.set_property("block", True)
    # 1 s of 24 kHz mono s16 = 48 kB; 64 kB is ~1.3 s of lead. A larger queue
    # let audio play while the streamer was still handing buffers over, so a
    # normal push could stall it for seconds on a big chunk.
    source.set_property("max-bytes", 64 * 1024)
    source.set_property("max-latency", 0)
    for element in (source, decoder, convert, resample, sink):
        pipeline.add(element)
    source.link(decoder)
    convert.link(resample)
    resample.link(sink)
    decoder.connect("pad-added", on_decode_pad_added, convert)
    return pipeline, source


def on_decode_pad_added(
    _decoder: Gst.Element, pad: Gst.Pad, convert: Gst.Element
) -> None:
    caps = pad.get_current_caps() or pad.query_caps(None)
    if not caps or not caps.get_size():
        return
    if not caps.get_structure(0).get_name().startswith("audio/"):
        return
    sink_pad = convert.get_static_pad("sink")
    if not sink_pad.is_linked():
        pad.link(sink_pad)


class Bridge:
    def __init__(self) -> None:
        self.events: queue.Queue = queue.Queue()
        self.loop = GLib.MainLoop()
        self.last_view_json = ""
        self.book_token = 0
        self.pending_pages: set[tuple[int, int]] = set()
        self.page_cache: dict[int, tuple[object, object]] = {}
        self.settings = dict(DEFAULT_SETTINGS)

        self.pdf_path: Path | None = None
        self.title = ""
        self.total = 0
        self.current_page = 0
        self.page_data = None
        self.analysis = None
        self.phrases: list[list[tuple[str, int]]] = []
        self.token_index: list[tuple[str, int, int]] = []
        self.text_cursor = 0
        self.active_phrase = 0
        self.active_words: set[int] = set()
        self.active_word_index: int | None = None
        self.paragraph_first_word: list[int] = []
        self.paragraph_for_word: dict[int, int] = {}
        self.resume_paragraph = 0
        self.current_paragraph = 0

        self.reading = False
        self.paused = False
        self.active_page: int | None = None
        self.waiting_page: int | None = None
        self.read_generation = 0
        self.cancel: threading.Event | None = None
        self.reader: Gst.Element | None = None
        self.audio_source: Gst.Element | None = None
        self.active_highlights: list[TimedHighlight] = []
        self.last_highlight_index: int | None = None

        self.status = "empty"
        self.error = ""
        self.shutting_down = False
        self.has_stdin = True
        self.state_signature: tuple[int, int] | None = None

    # ------------------------------------------------------------- audio --

    def release_player(self) -> None:
        player = self.reader
        self.reader = None
        self.audio_source = None
        if player:
            player.set_state(Gst.State.NULL)

    def prepare_audio(self, page_index: int) -> None:
        if not self.reading or self.waiting_page != page_index:
            return
        cached = self.page_cache.get(page_index)
        if cached is None or cached[0] is None or cached[1] is None:
            self.request_page(page_index)
            return
        page_data, analysis = cached
        full_words = analysis.speech_words(
            bool(self.settings.get("skip_graphics")),
            bool(self.settings.get("skip_line_numbers")),
        )
        start_word = 0
        if self.resume_paragraph and self.paragraph_first_word:
            index = max(0, min(int(self.resume_paragraph), len(self.paragraph_first_word) - 1))
            start_word = self.paragraph_first_word[index]
        self.resume_paragraph = 0
        self.current_paragraph = self.paragraph_for_word.get(start_word, 0)
        self.text_cursor = self.token_start_for_word(start_word)
        self.active_words = set()
        self.active_word_index = None
        words = full_words[start_word:]
        text = " ".join(word.text for word in words)
        if not text.strip():
            self.advance_after(page_index)
            return
        run_id = self.read_generation
        cancelled = self.cancel or threading.Event()
        rate_value = max(100, min(250, round(self.settings.get("rate", 165))))
        rate_percent = max(-50, min(100, round((rate_value / 165 - 1) * 100)))
        boundary = (
            "SentenceBoundary"
            if int(self.settings.get("highlight", 0)) == 1
            else "WordBoundary"
        )
        try:
            pipeline, source = create_stream_pipeline()
        except RuntimeError as error:
            self.stop_reading()
            self.status = "error"
            self.error = str(error)
            return
        self.reader = pipeline
        self.audio_source = source
        self.active_page = page_index
        self.waiting_page = None
        self.active_highlights = []
        self.last_highlight_index = None
        self.status = "analyzing"
        if pipeline.set_state(Gst.State.PLAYING) == Gst.StateChangeReturn.FAILURE:
            self.stop_reading()
            self.status = "error"
            self.error = "Audio pipeline failed"
            return
        threading.Thread(
            target=self.stream_worker,
            args=(
                run_id,
                page_index,
                text,
                words,
                str(self.settings.get("voice")),
                f"{rate_percent:+d}%",
                boundary,
                source,
                cancelled,
            ),
            daemon=True,
        ).start()

    def stream_worker(
        self,
        run_id: int,
        page_index: int,
        text: str,
        words: tuple[WordBox, ...],
        voice: str,
        rate: str,
        boundary: str,
        source: Gst.Element,
        cancelled: threading.Event,
    ) -> None:
        byte_count = 0
        started = False

        def push_audio(data: bytes) -> None:
            nonlocal byte_count, started
            if cancelled.is_set():
                raise InterruptedError
            buffer = Gst.Buffer.new_allocate(None, len(data), None)
            buffer.fill(0, data)
            buffer.pts = byte_count * 8 * Gst.SECOND // 48_000
            buffer.dts = buffer.pts
            buffer.duration = len(data) * 8 * Gst.SECOND // 48_000
            buffer.offset = byte_count
            buffer.offset_end = byte_count + len(data)
            flow = source.emit("push-buffer", buffer)
            if flow != Gst.FlowReturn.OK:
                if cancelled.is_set():
                    raise InterruptedError
                raise RuntimeError(f"Audio stream stopped ({flow.value_nick}).")
            byte_count += len(data)
            if not started:
                started = True
                self.events.put(("audio-started", (run_id, page_index)))

        def add_highlight(highlight: TimedHighlight) -> None:
            self.events.put(("timing", (run_id, page_index, highlight)))

        try:
            stream_page(
                text, voice, rate, boundary, words, cancelled, push_audio, add_highlight
            )
            if not cancelled.is_set():
                flow = source.emit("end-of-stream")
                if flow != Gst.FlowReturn.OK:
                    raise RuntimeError(f"Could not finish audio stream ({flow.value_nick}).")
        except InterruptedError:
            return
        except Exception as error:  # noqa: BLE001
            if not cancelled.is_set():
                self.events.put(("stream-error", (run_id, page_index, str(error))))

    def poll_bus(self) -> None:
        player = self.reader
        if not player:
            return
        bus = player.get_bus()
        if not bus:
            return
        while True:
            message = bus.pop()
            if message is None:
                break
            message_type = message.type
            if message_type == Gst.MessageType.EOS:
                if player is self.reader:
                    self.on_audio_eos()
                break
            if message_type == Gst.MessageType.ERROR:
                if player is self.reader:
                    error, _debug = message.parse_error()
                    self.on_audio_error(error.message)
                break

    def on_audio_eos(self) -> None:
        finished = self.active_page
        self.release_player()
        self.active_page = None
        self.active_highlights = []
        self.last_highlight_index = None
        if not self.reading or finished is None:
            return
        self.advance_after(finished)

    def on_audio_error(self, message: str) -> None:
        self.stop_reading()
        self.status = "error"
        self.error = message

    def update_highlight(self) -> None:
        if (
            not self.reading
            or self.paused
            or self.active_page is None
            or self.active_page != self.current_page
            or not self.active_highlights
            or not self.reader
        ):
            return
        ok, position = self.reader.query_position(Gst.Format.TIME)
        if not ok:
            return
        seconds = position / Gst.SECOND
        active_index = None
        for index, item in enumerate(self.active_highlights):
            if item.start <= seconds < item.end:
                active_index = index
                break
        if active_index is None and seconds >= self.active_highlights[-1].end:
            # Boundaries arrive in bursts; keep the last spoken word lit while
            # playback is ahead of the boundary stream.
            active_index = len(self.active_highlights) - 1
        if active_index == self.last_highlight_index:
            return
        self.last_highlight_index = active_index
        if active_index is None:
            return
        highlight = self.active_highlights[active_index]
        self.apply_text_highlight(highlight.text)

    # ------------------------------------------------------------- text ---

    def apply_page_data(self, index: int, page_data, analysis) -> None:
        self.page_data = page_data
        self.analysis = analysis
        words = analysis.speech_words(
            bool(self.settings.get("skip_graphics")),
            bool(self.settings.get("skip_line_numbers")),
        )
        self.phrases, self.token_index = build_phrases(words)
        word_chunk, self.paragraph_first_word = reading_chunks(words)
        self.paragraph_for_word = dict(enumerate(word_chunk))
        self.text_cursor = 0
        self.active_phrase = 0
        self.active_words = set()
        self.active_word_index = None
        self.resume_paragraph = int(getattr(self, "loaded_paragraph", 0) or 0)
        self.loaded_paragraph = 0
        if not self.reading:
            self.status = "ready"
            self.error = ""

    def apply_text_highlight(self, spoken: str) -> None:
        if not self.token_index:
            return
        tokens = _tokens(spoken)
        if not tokens:
            return
        last_start = len(self.token_index) - len(tokens)
        start_index = None
        for start in range(max(0, self.text_cursor), last_start + 1):
            if all(
                self.token_index[start + k][0] == tokens[k]
                for k in range(len(tokens))
            ):
                start_index = start
                break
        if start_index is None:
            return
        self.text_cursor = start_index + len(tokens)
        self.active_phrase = self.token_index[start_index][1]
        self.active_words = {
            self.token_index[start_index + k][2] for k in range(len(tokens))
        }
        self.active_word_index = min(self.active_words) if self.active_words else None
        paragraph = self.paragraph_for_word.get(self.active_word_index) if self.active_word_index is not None else None
        if paragraph is not None and paragraph != self.current_paragraph:
            self.current_paragraph = paragraph
            if self.pdf_path is not None:
                save_paragraph(str(self.pdf_path), self.current_page, paragraph)
                self.state_signature = self.read_state_signature()

    def token_start_for_word(self, word_index: int) -> int:
        for index, (_token, _phrase, word) in enumerate(self.token_index):
            if word >= word_index:
                return index
        return len(self.token_index)

    def emit_view(self, force: bool = False) -> None:
        lines: list[list[list]] = [[] for _ in range(5)]
        if self.phrases:
            active = max(0, min(len(self.phrases) - 1, self.active_phrase))
            for slot, offset in enumerate(range(-2, 3)):
                index = active + offset
                if 0 <= index < len(self.phrases):
                    lines[slot] = [
                        [word_text, offset == 0 and word_index in self.active_words]
                        for word_text, word_index in self.phrases[index]
                    ]
        color_index = max(0, min(len(HIGHLIGHT_COLORS) - 1, int(self.settings.get("color", 0))))
        view = {
            "type": "view",
            "hasDoc": self.pdf_path is not None,
            "highlightColor": HIGHLIGHT_COLORS[color_index],
            "barTicker": bool(self.settings.get("bar_ticker", True)),
            "title": self.title,
            "path": str(self.pdf_path) if self.pdf_path else "",
            "page": self.current_page + 1 if self.pdf_path else 0,
            "total": self.total,
            "reading": self.reading,
            "paused": self.paused,
            "status": self.status,
            "error": self.error,
            "lines": lines,
        }
        encoded = json.dumps(view, ensure_ascii=False, separators=(",", ":"))
        if not force and encoded == self.last_view_json:
            return
        self.last_view_json = encoded
        try:
            sys.stdout.write(encoded + "\n")
            sys.stdout.flush()
        except (BrokenPipeError, OSError):
            self.loop.quit()

    # ----------------------------------------------------------- loading --

    def request_page(self, page_index: int) -> None:
        if self.pdf_path is None or not 0 <= page_index < self.total:
            return
        if page_index in self.page_cache:
            return
        token = (self.book_token, page_index)
        if token in self.pending_pages:
            return
        self.pending_pages.add(token)
        threading.Thread(
            target=self.page_worker,
            args=(self.book_token, page_index, self.pdf_path),
            daemon=True,
        ).start()

    def page_worker(self, book_token: int, page_index: int, path: Path) -> None:
        try:
            page_data = extract_page(path, page_index)
            analysis = analyze_page(page_data, path, page_index)
            self.events.put(
                ("page-ready", (book_token, page_index, page_data, analysis, None))
            )
        except Exception as error:  # noqa: BLE001
            self.events.put(
                ("page-ready", (book_token, page_index, None, None, str(error)))
            )

    def load_book(self, path: str, page: int, paragraph: int = 0) -> None:
        self.stop_reading(silent=True)
        self.book_token += 1
        self.pdf_path = None
        self.title = ""
        self.total = 0
        self.current_page = 0
        self.current_paragraph = int(paragraph or 0)
        self.resume_paragraph = 0
        self.loaded_paragraph = int(paragraph or 0)
        self.paragraph_first_word = []
        self.paragraph_for_word = {}
        self.page_data = None
        self.analysis = None
        self.phrases = []
        self.token_index = []
        self.active_phrase = 0
        self.active_words = set()
        self.active_word_index = None
        self.page_cache.clear()
        self.pending_pages.clear()
        self.status = "empty"
        self.error = ""
        if not path or not Path(path).is_file():
            return
        try:
            total = page_count(path)
            if total <= 0:
                raise ValueError("The PDF has no pages.")
        except Exception as error:  # noqa: BLE001
            self.status = "error"
            self.error = str(error)
            return
        self.pdf_path = Path(path)
        self.title = Path(path).stem
        self.total = total
        self.current_page = max(0, min(total - 1, int(page)))
        self.status = "loading"
        self.request_page(self.current_page)

    def read_state_signature(self) -> tuple[int, int] | None:
        try:
            info = STATE_FILE.stat()
        except OSError:
            return None
        return (info.st_mtime_ns, info.st_size)

    def clear_stale_handoff(self) -> None:
        try:
            raw = json.loads(HANDOFF_FILE.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        created = raw.get("created") if isinstance(raw, dict) else None
        if not isinstance(created, (int, float)) or time.time() - created > 60:
            try:
                HANDOFF_FILE.unlink(missing_ok=True)
            except OSError:
                pass

    def sync_state(self) -> None:
        settings, last, page = read_state()
        paragraph = read_paragraph(last)
        if self.reading:
            # Keep the current reading session; pick up settings next time.
            self.settings = settings
            return
        self.clear_stale_handoff()
        self.settings = settings
        if last:
            same = self.pdf_path is not None and str(self.pdf_path) == last
            if (
                not same
                or page != self.current_page
                or paragraph != self.current_paragraph
                or self.page_data is None
            ):
                if same and self.page_data is not None:
                    # The desktop app continued this book on another page.
                    self.stop_reading(silent=True)
                self.load_book(last, page, paragraph)
        elif self.pdf_path is not None:
            self.load_book("", 0)

    # ---------------------------------------------------------- playback --

    def start_reading(self) -> None:
        if self.reading:
            return
        if self.pdf_path is None:
            return
        self.read_generation += 1
        self.cancel = threading.Event()
        self.reading = True
        self.paused = False
        self.active_page = None
        self.waiting_page = self.current_page
        self.active_highlights = []
        self.last_highlight_index = None
        self.text_cursor = 0
        self.active_phrase = 0
        self.active_words = set()
        self.active_word_index = None
        self.status = "analyzing"
        self.error = ""
        cached = self.page_cache.get(self.current_page)
        if cached is not None and cached[0] is not None and cached[1] is not None:
            self.prepare_audio(self.current_page)
        else:
            self.request_page(self.current_page)

    def stop_reading(self, silent: bool = False) -> None:
        self.read_generation += 1
        if self.cancel is not None:
            self.cancel.set()
        self.release_player()
        self.reading = False
        self.paused = False
        self.active_page = None
        self.waiting_page = None
        self.active_highlights = []
        self.last_highlight_index = None
        self.active_words = set()
        self.active_word_index = None
        self.text_cursor = 0
        self.active_phrase = 0
        if not silent and self.page_data is not None and not self.shutting_down:
            self.resume_paragraph = self.current_paragraph
            if self.pdf_path is not None:
                save_paragraph(str(self.pdf_path), self.current_page, self.current_paragraph)
                self.state_signature = self.read_state_signature()
        if not silent:
            self.error = ""
            self.status = "ready" if self.page_data is not None else (
                "loading" if self.pdf_path is not None else "empty"
            )

    def pause_reading(self) -> None:
        if not self.reading or self.paused or not self.reader or self.active_page is None:
            return
        self.reader.set_state(Gst.State.PAUSED)
        self.paused = True
        self.status = "paused"

    def resume_reading(self) -> None:
        if not self.reading or not self.paused or not self.reader:
            return
        self.reader.set_state(Gst.State.PLAYING)
        self.paused = False
        self.status = "reading"

    def advance_after(self, finished_page: int) -> None:
        next_index = finished_page + 1
        if next_index >= self.total:
            self.reading = False
            self.paused = False
            self.active_page = None
            self.status = "ready" if self.page_data is not None else "empty"
            self.active_phrase = 0
            self.active_words = set()
            self.active_word_index = None
            return
        self.current_page = next_index
        self.current_paragraph = 0
        self.resume_paragraph = 0
        if self.pdf_path is not None:
            save_page(str(self.pdf_path), next_index)
            save_paragraph(str(self.pdf_path), next_index, 0)
            self.state_signature = self.read_state_signature()
        self.page_data = None
        self.analysis = None
        self.phrases = []
        self.token_index = []
        self.active_phrase = 0
        self.active_words = set()
        self.active_word_index = None
        self.text_cursor = 0
        self.active_page = None
        self.active_highlights = []
        self.last_highlight_index = None
        self.waiting_page = next_index
        self.status = "analyzing"
        self.request_page(next_index)

    # ----------------------------------------------------------- events ---

    def process_events(self) -> None:
        try:
            while True:
                event, payload = self.events.get_nowait()
                self.handle_event(event, payload)
        except queue.Empty:
            pass

    def handle_event(self, event: str, payload) -> None:
        if event == "command":
            self.handle_command(str(payload))
        elif event == "page-ready":
            book_token, index, page_data, analysis, error = payload
            self.pending_pages.discard((book_token, index))
            if book_token != self.book_token:
                return
            if not 0 <= index < self.total:
                return
            if error or page_data is None or analysis is None:
                if index == self.current_page:
                    self.status = "error"
                    self.error = str(error or "Could not read page")
                    if self.reading:
                        self.stop_reading(silent=True)
                return
            self.page_cache[index] = (page_data, analysis)
            if index == self.current_page:
                self.apply_page_data(index, page_data, analysis)
                if self.reading and self.waiting_page == index:
                    self.prepare_audio(index)
                elif self.reading:
                    # Page loaded for display while another page may be finishing.
                    pass
        elif event == "audio-started":
            run_id, page_index = payload
            if (
                run_id == self.read_generation
                and self.active_page == page_index
                and not self.paused
            ):
                self.status = "reading"
        elif event == "timing":
            run_id, page_index, highlight = payload
            if run_id == self.read_generation and self.active_page == page_index:
                self.active_highlights.append(highlight)
        elif event == "stream-error":
            run_id, _page_index, error = payload
            if run_id == self.read_generation and self.reading:
                self.stop_reading()
                self.status = "error"
                self.error = str(error)

    def write_handoff(self) -> None:
        target = str(self.pdf_path) if self.pdf_path else ""
        if not target:
            try:
                HANDOFF_FILE.unlink(missing_ok=True)
            except OSError:
                pass
            return
        save_page(target, self.current_page)
        payload = {
            "path": target,
            "page": self.current_page,
            "word": self.active_word_index if self.active_word_index is not None else 0,
            "reading": self.reading,
            "paused": self.paused,
            "created": time.time(),
        }
        try:
            STATE_DIR.mkdir(parents=True, exist_ok=True)
            tmp = HANDOFF_FILE.with_suffix(".tmp")
            tmp.write_text(json.dumps(payload), encoding="utf-8")
            os.replace(tmp, HANDOFF_FILE)
        except OSError:
            pass

    def handle_command(self, line: str) -> None:
        command = line.strip().lower()
        if not command:
            return
        if command == "toggle":
            if self.reading:
                if self.paused:
                    self.resume_reading()
                else:
                    self.pause_reading()
            else:
                self.start_reading()
        elif command == "play":
            if self.reading:
                if self.paused:
                    self.resume_reading()
            else:
                self.start_reading()
        elif command == "pause":
            self.pause_reading()
        elif command == "stop":
            self.stop_reading()
        elif command == "sync":
            self.sync_state()
        elif command == "handoff":
            self.write_handoff()
            self.stop_reading(silent=True)
            self.loop.quit()
        elif command == "quit":
            self.shutting_down = True
            self.loop.quit()

    # ------------------------------------------------------------- main ---

    def tick(self) -> bool:
        self.process_events()
        signature = self.read_state_signature()
        if signature != self.state_signature and not self.reading:
            self.state_signature = signature
            self.sync_state()
        elif signature != self.state_signature:
            self.state_signature = signature
        self.poll_bus()
        self.update_highlight()
        self.emit_view()
        return GLib.SOURCE_CONTINUE

    def read_stdin(self) -> None:
        try:
            for line in sys.stdin:
                self.events.put(("command", line))
        except (OSError, ValueError):
            pass
        if self.has_stdin:
            self.events.put(("command", "quit"))

    def run(self) -> None:
        self.has_stdin = sys.stdin is not None and not sys.stdin.closed
        if self.has_stdin:
            threading.Thread(target=self.read_stdin, daemon=True).start()
        self.state_signature = self.read_state_signature()
        self.sync_state()
        self.emit_view(force=True)
        GLib.timeout_add(40, self.tick)
        self.loop.run()
        self.shutting_down = True
        self.stop_reading(silent=True)


def main() -> None:
    Bridge().run()


if __name__ == "__main__":
    main()
