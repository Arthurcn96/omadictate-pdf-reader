#!/usr/bin/env python3
"""Omadictate — a calm PDF reader with online neural narration.

The PDF is the hero: the whole window is the page. Settings live behind the
gear button, the transport sits in a slim bar below the page, and every file
remembers the page you were on.
"""

from __future__ import annotations

import json
import math
import os
import queue
import sys
import threading
import time
import tomllib
from pathlib import Path

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
gi.require_version("Gdk", "4.0")
gi.require_version("Gst", "1.0")
from gi.repository import Adw, Gdk, Gio, GLib, Gst, Gtk

from pdf_read_aloud_engine import (
    PageAnalysis,
    PageData,
    TimedHighlight,
    WordBox,
    _tokens,
    analyze_page,
    load_document,
    load_document_progressive,
    reading_chunks,
    render_page,
    stream_page,
)

APP_ID = "io.github.arthurcn96.omadictate"

DOMAIN = "io.github.arthurcn96.omadictate"
CONFIG_DIR = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "omadictate"
STATE_DIR = Path(os.environ.get("XDG_STATE_HOME", Path.home() / ".local/state")) / "omadictate"
STATE_FILE = STATE_DIR / "state.json"
HANDOFF_FILE = STATE_DIR / "handoff.json"
THEME_COLORS = Path.home() / ".local/state/omarchy/current/theme/colors.toml"

VOICES = (
    ("Ava — expressive, warm (US)", "en-US-AvaMultilingualNeural"),
    ("Andrew — warm, confident (US)", "en-US-AndrewMultilingualNeural"),
    ("Emma — clear, upbeat (US)", "en-US-EmmaMultilingualNeural"),
    ("Brian — casual, approachable (US)", "en-US-BrianMultilingualNeural"),
    ("Aria — polished narrator (US)", "en-US-AriaNeural"),
    ("Jenny — friendly, clear (US)", "en-US-JennyNeural"),
    ("Guy — lively narrator (US)", "en-US-GuyNeural"),
    ("Christopher — steady, authoritative (US)", "en-US-ChristopherNeural"),
    ("Sonia — natural British English (UK)", "en-GB-SoniaNeural"),
    ("Ryan — friendly British English (UK)", "en-GB-RyanNeural"),
    ("Francisca — natural (Brasil)", "pt-BR-FranciscaNeural"),
    ("Antonio — natural (Brasil)", "pt-BR-AntonioNeural"),
    ("Thalita — multilingual (Brasil)", "pt-BR-ThalitaMultilingualNeural"),
)

HIGHLIGHT_COLORS = (
    ("Gold", "#FFD166"),
    ("Mint", "#67E8B3"),
    ("Sky", "#63B3FF"),
    ("Rose", "#FF7BAC"),
    ("Violet", "#B794F4"),
)

FALLBACK_COLORS = {
    "background": "#101315",
    "foreground": "#cacccc",
    "accent": "#798186",
    "selection": "#343d41",
    "muted": "#70777b",
}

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

# ---------------------------------------------------------------- strings ---


def _pick_language() -> str:
    raw = (
        os.environ.get("LC_ALL")
        or os.environ.get("LC_MESSAGES")
        or os.environ.get("LANG")
        or "en"
    )
    return "pt" if raw.lower().startswith("pt") else "en"


STRINGS = {
    "en": {
        "app_name": "Omadictate",
        "open": "Open PDF",
        "settings": "Settings",
        "play": "Read",
        "pause": "Pause",
        "resume": "Resume",
        "stop": "Stop",
        "prev": "Previous page",
        "next": "Next page",
        "page": "Page",
        "of": "of",
        "no_document": "No document",
        "empty_title": "Open a PDF to start",
        "empty_body": "Pick a document and Omadictate will read it aloud, \
highlighting each word as it goes.",
        "ready": "Ready",
        "voice": "Voice",
        "speed": "Speed",
        "highlight_mode": "Highlight",
        "word": "Word",
        "sentence": "Sentence",
        "color": "Color",
        "skip": "Skip",
        "skip_graphics": "Charts / figures",
        "skip_line_numbers": "Line numbers",
        "bar_ticker": "Showing the 5 spoken words in the bar",
        "view_pdf": "PDF",
        "view_text": "Text",
        "zoom_out": "Zoom out",
        "zoom_in": "Zoom in",
        "loading": "Loading…",
        "loading_progress": "Reading page layout {a} of {b}…",
        "opened": "{n} pages",
        "analyzing": "Analyzing page {n}…",
        "connecting": "Connecting to voice…",
        "reading": "Reading page {n} of {total}",
        "reading_progress_tip": "Reading progress: {percent}% · click to jump",
        "continue_reading": "Continue reading",
        "library_resume_line": "page {n} of {total}{percent}",
        "library_resume_progress": "page {n} of {total} · {percent}%",
        "paused": "Paused",
        "stopped": "Stopped",
        "finished": "Finished reading",
        "skipped": "Page {n} skipped by your filters",
        "voice_error": "Voice error: {error}",
        "audio_error": "Audio playback failed: {error}",
        "no_text": "No readable text found in this PDF.",
        "choose_first": "Choose a PDF first.",
        "open_pdf_title": "Choose a PDF",
        "pdf_filter": "PDF documents",
        "privacy": "Layout analysis stays on this device. Online voice sends the \
page text to Microsoft Edge TTS.",
        "toast_open_failed": "Could not open this PDF: {error}",
        "library": "Library",
        "library_scanning": "Looking for PDFs…",
        "library_empty_title": "No PDFs found",
        "library_empty_body": "Put PDFs in ~/Books, ~/Livros or ~/Documents/Books, \
or choose a folder under Settings.",
        "library_resume": "page {n}",
        "library_count": "{n} documents",
        "library_folder": "Library folder",
        "library_folder_default": "Default folders (~/Books, ~/Livros…)",
        "library_folder_choose": "Choose folder",
        "library_folder_reset": "Use defaults",
    },
    "pt": {
        "app_name": "Omadictate",
        "open": "Abrir PDF",
        "settings": "Configurações",
        "play": "Ler",
        "pause": "Pausar",
        "resume": "Continuar",
        "stop": "Parar",
        "prev": "Página anterior",
        "next": "Próxima página",
        "page": "Página",
        "of": "de",
        "no_document": "Nenhum documento",
        "empty_title": "Abra um PDF para começar",
        "empty_body": "Escolha um documento e o Omadictate lê em voz alta, \
destacando cada palavra conforme fala.",
        "ready": "Pronto",
        "voice": "Voz",
        "speed": "Velocidade",
        "highlight_mode": "Destaque",
        "word": "Palavra",
        "sentence": "Frase",
        "color": "Cor",
        "skip": "Pular",
        "skip_graphics": "Gráficos / figuras",
        "skip_line_numbers": "Números de linha",
        "bar_ticker": "Mostrar as 5 palavras faladas na barra",
        "view_pdf": "PDF",
        "view_text": "Texto",
        "zoom_out": "Diminuir zoom",
        "zoom_in": "Aumentar zoom",
        "loading": "Carregando…",
        "loading_progress": "Lendo layout da página {a} de {b}…",
        "opened": "{n} páginas",
        "analyzing": "Analisando página {n}…",
        "connecting": "Conectando à voz…",
        "reading": "Lendo página {n} de {total}",
        "reading_progress_tip": "Progresso da leitura: {percent}% · clique para ir",
        "continue_reading": "Continuar lendo",
        "library_resume_line": "página {n} de {total}{percent}",
        "library_resume_progress": "página {n} de {total} · {percent}%",
        "paused": "Pausado",
        "stopped": "Parado",
        "finished": "Leitura concluída",
        "skipped": "Página {n} pulada pelos filtros",
        "voice_error": "Erro na voz: {error}",
        "audio_error": "Falha no áudio: {error}",
        "no_text": "Nenhum texto legível neste PDF.",
        "choose_first": "Escolha um PDF primeiro.",
        "open_pdf_title": "Escolha um PDF",
        "pdf_filter": "Documentos PDF",
        "privacy": "A análise de layout fica neste dispositivo. A voz online \
envia o texto da página ao Microsoft Edge TTS.",
        "toast_open_failed": "Não foi possível abrir o PDF: {error}",
        "library": "Biblioteca",
        "library_scanning": "Procurando PDFs…",
        "library_empty_title": "Nenhum PDF encontrado",
        "library_empty_body": "Coloque PDFs em ~/Books, ~/Livros ou ~/Documents/Books, \
ou escolha uma pasta em Configurações.",
        "library_resume": "página {n}",
        "library_count": "{n} documentos",
        "library_folder": "Pasta da biblioteca",
        "library_folder_default": "Pastas padrão (~/Books, ~/Livros…)",
        "library_folder_choose": "Escolher pasta",
        "library_folder_reset": "Usar padrão",
    },
}

LANG = _pick_language()


def _t(key: str) -> str:
    return STRINGS[LANG].get(key, STRINGS["en"].get(key, key))


# ------------------------------------------------------------------ theme ---


def theme_colors() -> dict[str, str]:
    try:
        with THEME_COLORS.open("rb") as theme_file:
            values = tomllib.load(theme_file)
        return {key: values.get(key, fallback) for key, fallback in FALLBACK_COLORS.items()}
    except (OSError, tomllib.TOMLDecodeError):
        return FALLBACK_COLORS.copy()


# ------------------------------------------------------------------ state ---


class Store:
    """Tiny JSON store: settings + last page per absolute file path."""

    def __init__(self) -> None:
        self.data: dict = {
            "settings": dict(DEFAULT_SETTINGS),
            "documents": {},
            "last_document": "",
        }
        self._load()

    def _load(self) -> None:
        try:
            raw = json.loads(STATE_FILE.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        if isinstance(raw, dict):
            settings = raw.get("settings")
            if isinstance(settings, dict):
                for key, value in DEFAULT_SETTINGS.items():
                    if isinstance(settings.get(key), type(value)):
                        self.data["settings"][key] = settings[key]
            documents = raw.get("documents")
            if isinstance(documents, dict):
                clean = {}
                for path, entry in list(documents.items())[:500]:
                    if isinstance(entry, dict) and isinstance(entry.get("page"), int):
                        item = {"page": max(0, entry["page"])}
                        if isinstance(entry.get("paragraph"), int):
                            item["paragraph"] = max(0, entry["paragraph"])
                        if isinstance(entry.get("last_read"), (int, float)):
                            item["last_read"] = entry["last_read"]
                        if isinstance(entry.get("total_pages"), int) and entry["total_pages"] > 0:
                            item["total_pages"] = entry["total_pages"]
                        clean[str(path)] = item
                self.data["documents"] = clean
            last = raw.get("last_document")
            if isinstance(last, str):
                self.data["last_document"] = last

    def save(self) -> None:
        try:
            STATE_DIR.mkdir(parents=True, exist_ok=True)
            tmp = STATE_FILE.with_suffix(".tmp")
            tmp.write_text(json.dumps(self.data, indent=2), encoding="utf-8")
            os.replace(tmp, STATE_FILE)
        except OSError:
            pass

    @property
    def settings(self) -> dict:
        return self.data["settings"]

    def page_for(self, path: str) -> int:
        return int(self.data["documents"].get(path, {}).get("page", 0))

    def entry_for(self, path: str) -> dict:
        entry = self.data["documents"].get(path)
        return entry if isinstance(entry, dict) else {}

    def paragraph_for(self, path: str) -> int:
        value = self.entry_for(path).get("paragraph", 0)
        return int(value) if isinstance(value, int) else 0

    def remember_page(self, path: str, page: int, paragraph: int | None = None) -> None:
        entry = dict(self.entry_for(path))
        page = int(page)
        paragraph = int(paragraph) if paragraph is not None else int(entry.get("paragraph", 0))
        entry["page"] = page
        entry["paragraph"] = paragraph
        entry["last_read"] = time.time()
        self.data["documents"][path] = entry
        self.save()

    def remember_paragraph(self, path: str, page: int, paragraph: int) -> None:
        self.remember_page(path, page, paragraph)

    def remember_document(self, path: str) -> None:
        entry = self.data.setdefault("documents", {}).setdefault(str(path), {"page": 0})
        entry["last_read"] = time.time()
        self.data["last_document"] = str(path)
        self.save()

    def remember_total_pages(self, path: str, total: int) -> None:
        if total <= 0:
            return
        entry = self.data.setdefault("documents", {}).setdefault(str(path), {"page": 0})
        if entry.get("total_pages") == total:
            return
        entry["total_pages"] = int(total)
        self.save()


# -------------------------------------------------------------------- app ---


class OmadictateApp(Adw.Application):
    def __init__(self) -> None:
        super().__init__(application_id=APP_ID, flags=Gio.ApplicationFlags.DEFAULT_FLAGS)
        Gst.init(None)
        self.store = Store()

        self.window: Adw.ApplicationWindow | None = None
        self.pdf_path: Path | None = None
        self.pages: list[PageData | None] = []
        self.page_analyses: dict[int, PageAnalysis] = {}
        self.analysis_inflight: set[tuple[int, int]] = set()
        self.pending_analyses: set[int] = set()
        self.pages_loading = False
        self.autoplay_page: int | None = None
        self.document_token = 0
        self.current_page = 0

        self.view_mode = self.store.settings["view"]
        self.zoom = 1.0
        self.render_token = 0
        self.rendering_request: tuple[int, int, int] | None = None
        self.page_image_index: int | None = None
        self.page_image_scale = (1.0, 1.0)
        self.highlight_layer: Gtk.DrawingArea | None = None
        self.active_rects: tuple[tuple[float, float, float, float], ...] = ()
        self.scroll_anim_source = 0
        self.scroll_anim_start = 0.0
        self.scroll_anim_target = 0.0
        self.scroll_anim_start_time = 0

        self.lyric_slots: list[Gtk.Label] = []
        self.text_phrases: list[dict] = []
        self.text_token_index: list[tuple[str, int, int]] = []
        self.text_spans: list[tuple[list[str], int, int]] = []
        self.text_cursor = 0
        self.text_spans_page: int | None = None
        self.active_phrase_index: int | None = None
        self.active_word_indices: set[int] = set()
        self.paragraph_for_word: dict[int, int] = {}
        self.paragraph_first_word: list[int] = []
        self.page_paragraphs: list[int] = []
        self.current_paragraph = 0
        self.current_word = 0
        self.current_text_word_index: int | None = None

        self.events: queue.Queue[tuple[str, object]] = queue.Queue()
        self.read_generation = 0
        self.cancel = threading.Event()
        self.reading = False
        self.paused = False
        self.active_page: int | None = None
        self.waiting_page: int | None = None
        self.resume_word: int | None = None
        self.active_start_word = 0
        self.active_highlights: list[TimedHighlight] = []
        self.last_highlight_index: int | None = None
        self.player: Gst.Pipeline | None = None
        self.audio_source: Gst.Element | None = None
        self.css_provider = Gtk.CssProvider()
        self.theme_stamp: int | None = None
        self.viewport_width = 0
        self.resize_source = 0

    # ------------------------------------------------------------ activate --

    def do_activate(self) -> None:
        if self.window:
            self.window.present()
            self.apply_handoff()
            return

        self.window = Adw.ApplicationWindow(application=self)
        self.window.set_title(_t("app_name"))
        self.window.set_default_size(1100, 820)

        self.title_widget = Adw.WindowTitle(title=_t("app_name"), subtitle=_t("ready"))

        # Header bar ------------------------------------------------------
        header = Adw.HeaderBar()
        header.set_title_widget(self.title_widget)

        self.gear_button = Gtk.ToggleButton()
        self.gear_button.set_child(Gtk.Image.new_from_icon_name("emblem-system-symbolic"))
        self.gear_button.set_tooltip_text(_t("settings"))
        self.gear_button.add_css_class("flat")
        self.gear_button.connect("toggled", self.on_gear_toggled)
        header.pack_start(self.gear_button)

        self.open_button = Gtk.Button()
        open_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        open_box.append(Gtk.Image.new_from_icon_name("document-open-symbolic"))
        self.open_label = Gtk.Label(label=_t("open"))
        open_box.append(self.open_label)
        self.open_button.set_child(open_box)
        self.open_button.set_tooltip_text(_t("open_pdf_title"))
        self.open_button.connect("clicked", self.open_file_picker)
        header.pack_end(self.open_button)

        self.library_button = Gtk.Button()
        library_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        library_box.append(Gtk.Image.new_from_icon_name("view-grid-symbolic"))
        self.library_label = Gtk.Label(label=_t("library"))
        library_box.append(self.library_label)
        self.library_button.set_child(library_box)
        self.library_button.set_tooltip_text(_t("library"))
        self.library_button.add_css_class("flat")
        self.library_button.connect("clicked", self.on_library_clicked)
        header.pack_end(self.library_button)

        # Settings sidebar -------------------------------------------------
        self.split_view = Adw.OverlaySplitView()
        self.split_view.set_sidebar(self.build_sidebar())
        self.split_view.set_content(self.build_main())
        self.split_view.set_sidebar_position(Gtk.PackType.END)
        self.split_view.set_pin_sidebar(False)
        self.split_view.set_show_sidebar(False)
        self.split_view.set_min_sidebar_width(300)
        self.split_view.set_max_sidebar_width(340)
        self.split_view.set_collapsed(False)
        self.split_view.connect("notify::show-sidebar", self.on_sidebar_visibility)

        # Below this width the settings panel overlays the reader instead of
        # squeezing it (or blocking the window from shrinking), and header
        # buttons drop their labels to keep the window narrow-friendly.
        narrow_bp = Adw.Breakpoint.new(
            Adw.BreakpointCondition.parse("max-width: 780px")
        )
        narrow_bp.add_setter(self.split_view, "collapsed", True)
        narrow_bp.add_setter(self.open_label, "visible", False)
        narrow_bp.add_setter(self.library_label, "visible", False)
        self.window.add_breakpoint(narrow_bp)
        wide_bp = Adw.Breakpoint.new(
            Adw.BreakpointCondition.parse("min-width: 781px")
        )
        wide_bp.add_setter(self.split_view, "collapsed", False)
        wide_bp.add_setter(self.open_label, "visible", True)
        wide_bp.add_setter(self.library_label, "visible", True)
        self.window.add_breakpoint(wide_bp)

        # Root ------------------------------------------------------------
        toolbar = Adw.ToolbarView()
        toolbar.add_top_bar(header)
        toolbar.set_content(self.split_view)
        self.window.set_content(toolbar)

        keys = Gtk.EventControllerKey()
        keys.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        keys.connect("key-pressed", self.on_key_pressed)
        self.window.add_controller(keys)

        self.window.connect("close-request", self.on_close)
        self.install_window_session()
        self.install_theme()
        self.window.present()
        GLib.timeout_add(50, self.process_events)
        GLib.timeout_add(40, self.update_timed_highlight)
        GLib.timeout_add_seconds(2, self.refresh_theme)
        self.pdf_toggle.set_active(self.view_mode == "pdf")
        self.text_toggle.set_active(self.view_mode == "text")
        self.zoom_box.set_visible(self.view_mode == "pdf")
        self.set_controls()

        handed_off = self.apply_handoff()
        pending = getattr(self, "pending_path", None)
        if not handed_off and pending:
            self.set_pdf(Path(pending))
        elif not handed_off and getattr(self, "start_library", False):
            self.stack.set_visible_child_name("library")
            self.scan_library()
        elif not handed_off:
            last = self.last_readable_document()
            if last is not None:
                self.set_pdf(last)
        if getattr(self, "start_settings", False):
            GLib.timeout_add(150, self._open_settings_deferred)

    def last_readable_document(self) -> Path | None:
        """The most recently read PDF that still exists on disk."""
        candidates: list[str] = []
        last = self.store.data.get("last_document")
        if isinstance(last, str) and last:
            candidates.append(last)
        documents = self.store.data.get("documents", {})
        if isinstance(documents, dict):
            ordered = sorted(
                documents.items(),
                key=lambda item: item[1].get("last_read", 0) if isinstance(item[1], dict) else 0,
                reverse=True,
            )
            candidates.extend(path for path, _entry in ordered)
        for candidate in candidates:
            path = Path(candidate)
            if path.is_file() and path.suffix.lower() == ".pdf":
                return path
        return None

    def apply_handoff(self) -> bool:
        """Continue a reading session handed over from the bar popup."""
        try:
            raw = json.loads(HANDOFF_FILE.read_text(encoding="utf-8"))
            HANDOFF_FILE.unlink(missing_ok=True)
        except (OSError, ValueError):
            return False
        if not self.window or not isinstance(raw, dict):
            return False
        created = raw.get("created")
        if not isinstance(created, (int, float)) or time.time() - created > 60:
            return False
        path = raw.get("path")
        if not isinstance(path, str) or not Path(path).is_file():
            return False
        page = raw.get("page", 0)
        word = raw.get("word", 0)
        page = max(0, int(page)) if isinstance(page, (int, float)) else 0
        word = max(0, int(word)) if isinstance(word, (int, float)) else 0
        reading = raw.get("reading") is True
        self.store.remember_page(path, page)
        self.set_pdf(Path(path))
        self.resume_paragraph = 0
        self.resume_paragraph_pending = 0
        if reading:
            self.resume_word = word
            self.autoplay = True
        return True

    def _open_settings_deferred(self) -> bool:
        self.gear_button.set_active(True)
        return GLib.SOURCE_REMOVE

    # ------------------------------------------------------------ sidebar --

    def build_sidebar(self) -> Gtk.Widget:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=18)
        box.set_margin_top(18)
        box.set_margin_bottom(18)
        box.set_margin_start(18)
        box.set_margin_end(18)

        heading = Gtk.Label(label=_t("settings"))
        heading.set_xalign(0)
        heading.add_css_class("title-4")
        box.append(heading)

        def form_label(text: str) -> Gtk.Label:
            label = Gtk.Label(label=text)
            label.set_xalign(0)
            label.add_css_class("dim-label")
            return label

        # Voice
        box.append(form_label(_t("voice")))
        voices = Gtk.StringList.new([label for label, _voice in VOICES])
        self.voice_dropdown = Gtk.DropDown(model=voices)
        self.voice_dropdown.set_selected(self.voice_index())
        self.voice_dropdown.connect("notify::selected", self.on_voice_changed)
        box.append(self.voice_dropdown)

        # Speed
        speed_header = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        speed_label = form_label(_t("speed"))
        speed_label.set_hexpand(True)
        speed_header.append(speed_label)
        self.speed_value = Gtk.Label(label=f"{self.store.settings['rate']} wpm")
        self.speed_value.add_css_class("dim-label")
        speed_header.append(self.speed_value)
        box.append(speed_header)
        self.speed_scale = Gtk.Scale.new_with_range(
            Gtk.Orientation.HORIZONTAL, 100, 250, 5
        )
        self.speed_scale.set_draw_value(False)
        self.speed_scale.set_hexpand(True)
        self.speed_scale.set_value(self.store.settings["rate"])
        self.speed_scale.connect("value-changed", self.on_speed_changed)
        box.append(self.speed_scale)

        # Highlight mode + colour
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        col.set_hexpand(True)
        col.append(form_label(_t("highlight_mode")))
        self.highlight_mode = Gtk.DropDown.new_from_strings([_t("word"), _t("sentence")])
        self.highlight_mode.set_selected(int(self.store.settings["highlight"]))
        self.highlight_mode.connect("notify::selected", self.on_highlight_mode_changed)
        col.append(self.highlight_mode)
        row.append(col)

        col2 = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        col2.set_hexpand(True)
        col2.append(form_label(_t("color")))
        self.highlight_color = Gtk.DropDown.new_from_strings(
            [name for name, _color in HIGHLIGHT_COLORS]
        )
        self.highlight_color.set_selected(int(self.store.settings["color"]))
        self.highlight_color.connect("notify::selected", self.on_color_changed)
        col2.append(self.highlight_color)
        row.append(col2)
        box.append(row)

        # Skip filters
        box.append(form_label(_t("skip")))
        self.skip_graphics = Gtk.Switch()
        self.skip_graphics.set_active(bool(self.store.settings["skip_graphics"]))
        self.skip_graphics.connect("notify::active", self.on_skip_changed)
        box.append(self.switch_row(_t("skip_graphics"), self.skip_graphics))

        self.skip_line_numbers = Gtk.Switch()
        self.skip_line_numbers.set_active(bool(self.store.settings["skip_line_numbers"]))
        self.skip_line_numbers.connect("notify::active", self.on_skip_changed)
        box.append(self.switch_row(_t("skip_line_numbers"), self.skip_line_numbers))

        self.bar_ticker = Gtk.Switch()
        self.bar_ticker.set_active(bool(self.store.settings["bar_ticker"]))
        self.bar_ticker.connect("notify::active", self.on_skip_changed)
        box.append(self.switch_row(_t("bar_ticker"), self.bar_ticker))

        # Library folder
        box.append(form_label(_t("library_folder")))
        self.library_folder_label = Gtk.Label()
        self.library_folder_label.set_xalign(0)
        self.library_folder_label.set_wrap(True)
        self.library_folder_label.add_css_class("caption")
        self.update_library_folder_label()
        box.append(self.library_folder_label)
        folder_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        choose = Gtk.Button(label=_t("library_folder_choose"))
        choose.connect("clicked", self.choose_library_folder)
        folder_row.append(choose)
        reset = Gtk.Button(label=_t("library_folder_reset"))
        reset.add_css_class("flat")
        reset.connect("clicked", self.reset_library_folder)
        folder_row.append(reset)
        box.append(folder_row)

        privacy = Gtk.Label(label=_t("privacy"))
        privacy.set_xalign(0)
        privacy.set_wrap(True)
        privacy.add_css_class("dim-label")
        privacy.add_css_class("caption")
        box.append(privacy)

        scroller = Gtk.ScrolledWindow()
        scroller.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroller.set_child(box)
        return scroller

    @staticmethod
    def switch_row(text: str, switch: Gtk.Switch) -> Gtk.Box:
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        label = Gtk.Label(label=text)
        label.set_xalign(0)
        label.set_hexpand(True)
        row.append(label)
        row.append(switch)
        return row

    # --------------------------------------------------------------- main --

    def build_main(self) -> Gtk.Widget:
        main = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)

        # Stack: empty state / PDF page / text page
        self.stack = Gtk.Stack()
        self.stack.set_hexpand(True)
        self.stack.set_vexpand(True)
        # Only measure the visible page, so hidden pages (StatusPage, etc.)
        # never impose a minimum window size while reading.
        self.stack.set_hhomogeneous(False)
        self.stack.set_vhomogeneous(False)
        self.stack.set_transition_type(Gtk.StackTransitionType.CROSSFADE)
        self.stack.set_transition_duration(220)

        status = Adw.StatusPage()
        status.set_icon_name("folder-documents-symbolic")
        status.set_title(_t("empty_title"))
        status.set_description(_t("empty_body"))
        empty_button = Gtk.Button()
        empty_button.set_halign(Gtk.Align.CENTER)
        empty_button.add_css_class("pill")
        empty_button.add_css_class("accent-button")
        empty_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        empty_box.append(Gtk.Image.new_from_icon_name("document-open-symbolic"))
        empty_box.append(Gtk.Label(label=_t("open")))
        empty_button.set_child(empty_box)
        empty_button.connect("clicked", self.open_file_picker)
        status.set_child(empty_button)
        self.stack.add_named(status, "empty")

        # PDF page
        self.pdf_scroll = Gtk.ScrolledWindow()
        self.pdf_scroll.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
        self.pdf_scroll.add_css_class("pdf-viewer")
        self.viewer_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.viewer_box.set_halign(Gtk.Align.CENTER)
        self.viewer_box.set_valign(Gtk.Align.START)
        self.viewer_box.set_margin_top(18)
        self.viewer_box.set_margin_bottom(18)
        self.viewer_box.set_margin_start(18)
        self.viewer_box.set_margin_end(18)
        self.viewer_placeholder = Gtk.Label(label=_t("loading"))
        self.viewer_placeholder.add_css_class("dim-label")
        self.viewer_box.append(self.viewer_placeholder)
        self.pdf_scroll.set_child(self.viewer_box)
        self.stack.add_named(self.pdf_scroll, "pdf")

        # Text page: lyric-style focused lines (no long scrolling text)
        self.text_page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.text_page.set_hexpand(True)
        self.text_page.set_vexpand(True)
        self.text_page.set_overflow(Gtk.Overflow.HIDDEN)
        clamp = Adw.Clamp()
        clamp.set_maximum_size(760)
        clamp.set_tightening_threshold(640)
        clamp.set_vexpand(True)
        clamp.set_hexpand(True)
        self.lyric_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        self.lyric_box.set_valign(Gtk.Align.CENTER)
        self.lyric_box.set_halign(Gtk.Align.FILL)
        self.lyric_box.set_margin_top(18)
        self.lyric_box.set_margin_bottom(18)
        self.lyric_box.set_margin_start(36)
        self.lyric_box.set_margin_end(36)
        self.lyric_slots = []
        for _offset in range(-2, 3):
            label = Gtk.Label()
            label.set_wrap(True)
            label.set_justify(Gtk.Justification.CENTER)
            label.set_xalign(0.5)
            label.set_halign(Gtk.Align.FILL)
            label.set_max_width_chars(46)
            label.set_use_markup(True)
            label.add_css_class("lyric")
            label.add_css_class("far")
            label.set_can_focus(False)
            self.lyric_box.append(label)
            self.lyric_slots.append(label)
        clamp.set_child(self.lyric_box)
        self.text_page.append(clamp)
        self.stack.add_named(self.text_page, "text")

        # Library page
        self.library_page = self.build_library()
        self.stack.add_named(self.library_page, "library")

        # The transport is a real toolbar bottom bar, so a tall page can
        # scroll inside the stack but can never push the controls off-screen.
        inner = Adw.ToolbarView()
        inner.set_content(self.stack)
        inner.add_bottom_bar(self.build_transport())
        return inner

    # ------------------------------------------------------------ library --

    def library_roots(self) -> list[Path]:
        configured = self.store.settings.get("library_folder", "")
        if configured:
            root = Path(configured).expanduser()
            return [root] if root.is_dir() else []
        candidates = [
            "~/Books",
            "~/Livros",
            "~/Documents/Books",
            "~/Documents/Livros",
            "~/Documents/Ebooks",
            "~/Documents/EPUB",
            "~/Calibre Library",
        ]
        return [Path(c).expanduser() for c in candidates if Path(c).expanduser().is_dir()]

    def build_library(self) -> Gtk.Widget:
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.library_continue_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        self.library_continue_box.set_margin_top(16)
        self.library_continue_box.set_margin_start(24)
        self.library_continue_box.set_margin_end(24)
        self.library_continue_box.set_visible(False)
        self.library_resume_title = Gtk.Label()
        self.library_resume_title.set_xalign(0)
        self.library_resume_title.add_css_class("title-4")
        self.library_continue_box.append(self.library_resume_title)
        self.library_resume_sub = Gtk.Label()
        self.library_resume_sub.set_xalign(0)
        self.library_resume_sub.add_css_class("dim-label")
        self.library_continue_box.append(self.library_resume_sub)
        resume_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        resume_row.set_margin_top(4)
        self.library_resume_progress = Gtk.ProgressBar()
        self.library_resume_progress.set_hexpand(True)
        resume_row.append(self.library_resume_progress)
        self.library_resume_button = Gtk.Button(label=_t("continue_reading"))
        self.library_resume_button.add_css_class("pill")
        self.library_resume_button.add_css_class("accent-button")
        self.library_resume_button.connect("clicked", self._on_resume_clicked)
        resume_row.append(self.library_resume_button)
        self.library_continue_box.append(resume_row)
        page.append(self.library_continue_box)
        self.library_status = Gtk.Label()
        self.library_status.set_halign(Gtk.Align.CENTER)
        self.library_status.add_css_class("dim-label")
        self.library_status.set_margin_top(12)
        self.library_status.set_visible(False)
        page.append(self.library_status)

        self.library_flow = Gtk.FlowBox()
        self.library_flow.set_selection_mode(Gtk.SelectionMode.NONE)
        self.library_flow.set_homogeneous(True)
        self.library_flow.set_column_spacing(16)
        self.library_flow.set_row_spacing(18)
        self.library_flow.set_max_children_per_line(6)
        self.library_flow.set_min_children_per_line(2)
        self.library_flow.set_valign(Gtk.Align.START)
        self.library_flow.set_halign(Gtk.Align.CENTER)
        self.library_flow.set_margin_top(24)
        self.library_flow.set_margin_bottom(24)
        self.library_flow.set_margin_start(24)
        self.library_flow.set_margin_end(24)
        self.library_flow.connect("child-activated", self.on_book_activated)

        self.library_scroll = Gtk.ScrolledWindow()
        self.library_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self.library_scroll.set_child(self.library_flow)
        self.library_scroll.set_vexpand(True)
        page.append(self.library_scroll)

        self.library_empty = Adw.StatusPage()
        self.library_empty.set_icon_name("folder-documents-symbolic")
        self.library_empty.set_title(_t("library_empty_title"))
        self.library_empty.set_description(_t("library_empty_body"))
        self.library_empty.set_vexpand(True)
        self.library_empty.set_visible(False)
        page.append(self.library_empty)
        return page

    def _on_resume_clicked(self, *_args) -> None:
        last = self.last_readable_document()
        if last is not None:
            self.set_pdf(last)

    def update_library_resume(self) -> None:
        path = self.last_readable_document()
        if path is None:
            self.library_continue_box.set_visible(False)
            return
        entry = self.store.entry_for(str(path))
        page = self.store.page_for(str(path))
        total = int(entry.get("total_pages", 0)) if isinstance(entry, dict) else 0
        if isinstance(total, bool) or total < 0:
            total = 0
        self.library_resume_title.set_text(path.stem)
        percent_text = ""
        if total > 0:
            percent_text = f" · {round(100 * (page + 1) / total)}%"
        self.library_resume_sub.set_text(
            _t("library_resume_line").format(n=page + 1, total=total or "?", percent=percent_text)
        )
        if total > 0:
            self.library_resume_progress.set_fraction(min(1.0, max(0.0, (page + 1) / total)))
        else:
            self.library_resume_progress.set_fraction(0)
        self.library_continue_box.set_visible(True)

    def on_library_clicked(self, *_args) -> None:
        if self.stack.get_visible_child_name() == "library":
            self.show_current_view()
            return
        self.stack.set_visible_child_name("library")
        self.update_library_resume()
        self.scan_library()

    def show_current_view(self) -> None:
        if not self.pages:
            self.stack.set_visible_child_name("empty")
        elif self.view_mode == "text":
            self.stack.set_visible_child_name("text")
            self.ensure_text_page(self.current_page)
        else:
            self.stack.set_visible_child_name("pdf")

    def scan_library(self) -> None:
        roots = self.library_roots()
        child = self.library_flow.get_first_child()
        while child:
            nxt = child.get_next_sibling()
            self.library_flow.remove(child)
            child = nxt
        self.library_empty.set_visible(False)
        self.library_scroll.set_visible(True)
        if not roots:
            self.library_empty.set_visible(True)
            self.library_scroll.set_visible(False)
            return
        self.library_status.set_text(_t("library_scanning"))
        self.library_status.set_visible(True)
        generation = getattr(self, "library_generation", 0) + 1
        self.library_generation = generation
        threading.Thread(
            target=self.library_worker, args=(roots, generation), daemon=True
        ).start()

    def library_worker(self, roots: list[Path], generation: int) -> None:
        found: list[Path] = []
        seen: set[str] = set()
        for root in roots:
            try:
                for path in root.rglob("*.pdf"):
                    name = str(path)
                    if name in seen or not path.is_file():
                        continue
                    seen.add(name)
                    found.append(path)
            except OSError:
                continue
        # Recently read first, then alphabetical; cap the gallery.
        last = self.store.data.get("last_document", "")
        documents = self.store.data.get("documents", {})

        def sort_key(path: Path) -> tuple[int, float, str]:
            name = str(path)
            entry = documents.get(name, {}) if isinstance(documents, dict) else {}
            stamp = entry.get("last_read", 0) if isinstance(entry, dict) else 0
            return (0 if name == last else 1, -float(stamp), name.lower())

        found.sort(key=sort_key)
        found = found[:120]
        self.events.put(("library-count", (generation, len(found))))
        cache_dir = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache")) / "omadictate" / "covers"
        try:
            cache_dir.mkdir(parents=True, exist_ok=True)
        except OSError:
            pass
        for path in found:
            cover = None
            try:
                stat = path.stat()
                key = f"{abs(hash((str(path), stat.st_mtime_ns, stat.st_size)))}"
                cover_file = cache_dir / f"{key}.png"
                if cover_file.is_file():
                    cover = cover_file.read_bytes()
                else:
                    image, _xs, _ys = render_page(path, 0, 300)
                    cover = image
                    cover_file.write_bytes(image)
            except Exception:  # noqa: BLE001
                cover = None
            self.events.put(("library-item", (generation, str(path), cover)))

    def make_book_tile(self, path: str, cover: bytes | None) -> Gtk.Widget:
        button = Gtk.Button()
        button.add_css_class("book-tile")
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        if cover is not None:
            texture = Gdk.Texture.new_from_bytes(GLib.Bytes.new(cover))
            picture = Gtk.Picture.new_for_paintable(texture)
            picture.set_can_shrink(True)
            picture.set_content_fit(Gtk.ContentFit.CONTAIN)
            picture.set_size_request(150, 200)
            box.append(picture)
        else:
            placeholder = Gtk.Image.new_from_icon_name("x-office-document-symbolic")
            placeholder.set_pixel_size(64)
            placeholder.set_size_request(150, 200)
            box.append(placeholder)
        title = Path(path).stem
        label = Gtk.Label(label=title)
        label.set_ellipsize(3)
        label.set_max_width_chars(18)
        label.set_justify(Gtk.Justification.CENTER)
        label.add_css_class("caption")
        box.append(label)
        page = self.store.page_for(path)
        entry = self.store.entry_for(path)
        total = int(entry.get("total_pages", 0)) if isinstance(entry, dict) else 0
        if page or total:
            if total > 0:
                percent = round(100 * (page + 1) / total)
                text = _t("library_resume_progress").format(n=page + 1, total=total, percent=percent)
            else:
                text = _t("library_resume").format(n=page + 1)
            sub = Gtk.Label(label=text)
            sub.add_css_class("dim-label")
            sub.add_css_class("caption")
            sub.set_ellipsize(3)
            sub.set_max_width_chars(24)
            box.append(sub)
        button.set_child(box)
        button.set_tooltip_text(path)
        button.connect("clicked", lambda *_: self.open_from_library(path))
        child = Gtk.FlowBoxChild()
        child.set_child(button)
        child.book_path = path
        return child

    def open_from_library(self, path: str) -> None:
        self.set_pdf(Path(path))

    def update_library_folder_label(self) -> None:
        configured = self.store.settings.get("library_folder", "")
        if configured:
            self.library_folder_label.set_text(configured)
        else:
            self.library_folder_label.set_text(_t("library_folder_default"))

    def choose_library_folder(self, *_args) -> None:
        dialog = Gtk.FileDialog()
        dialog.set_title(_t("library_folder"))
        dialog.select_folder(self.window, None, self._folder_picked)

    def _folder_picked(self, dialog: Gtk.FileDialog, result: Gio.AsyncResult) -> None:
        try:
            selected = dialog.select_folder_finish(result)
        except GLib.Error:
            return
        folder = selected.get_path() if selected else None
        if not folder:
            return
        self.store.settings["library_folder"] = folder
        self.store.save()
        self.update_library_folder_label()
        if self.stack.get_visible_child_name() == "library":
            self.scan_library()

    def reset_library_folder(self, *_args) -> None:
        self.store.settings["library_folder"] = ""
        self.store.save()
        self.update_library_folder_label()
        if self.stack.get_visible_child_name() == "library":
            self.scan_library()

    def on_book_activated(self, _flowbox, child: Gtk.FlowBoxChild) -> None:
        path = getattr(child, "book_path", None)
        if path:
            self.open_from_library(path)

    def build_transport(self) -> Gtk.Widget:
        transport_outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        # Kindle-style reading progress, spanning the whole window just
        # above the transport buttons. Clicking it seeks to that point.
        self.reading_progress = Gtk.ProgressBar()
        self.reading_progress.set_hexpand(True)
        self.reading_progress.set_valign(Gtk.Align.CENTER)
        self.reading_progress.add_css_class("reading-progress")
        progress_click = Gtk.GestureClick()
        progress_click.connect("released", self._on_progress_clicked)
        self.reading_progress.add_controller(progress_click)
        self.reading_progress.set_can_focus(False)
        self.reading_progress.set_tooltip_text(_t("reading_progress_tip"))
        transport_outer.append(self.reading_progress)

        bar = Adw.WrapBox()
        bar.set_child_spacing(10)
        bar.set_line_spacing(6)
        bar.set_align(0.5)
        bar.set_justify_last_line(True)
        bar.set_margin_top(6)
        bar.set_margin_bottom(6)
        bar.set_margin_start(8)
        bar.set_margin_end(8)

        # Page navigation
        nav_group = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        nav_group.set_valign(Gtk.Align.CENTER)
        self.prev_button = Gtk.Button.new_from_icon_name("go-up-symbolic")
        self.prev_button.set_tooltip_text(_t("prev"))
        self.prev_button.connect("clicked", lambda *_: self.go_to_page(self.current_page - 1))
        nav_group.append(self.prev_button)

        page_group = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        page_group.set_valign(Gtk.Align.CENTER)
        page_group.append(self.dim_label(_t("page")))
        self.page_entry = Gtk.Entry()
        self.page_entry.set_width_chars(4)
        self.page_entry.set_max_width_chars(4)
        self.page_entry.set_alignment(0.5)
        self.page_entry.connect("activate", self.on_page_entry)
        page_group.append(self.page_entry)
        self.page_total = self.dim_label(_t("of"))
        page_group.append(self.page_total)
        nav_group.append(page_group)

        self.next_button = Gtk.Button.new_from_icon_name("go-down-symbolic")
        self.next_button.set_tooltip_text(_t("next"))
        self.next_button.connect("clicked", lambda *_: self.go_to_page(self.current_page + 1))
        nav_group.append(self.next_button)
        bar.append(nav_group)

        # Transport
        transport_group = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        transport_group.set_valign(Gtk.Align.CENTER)
        self.play_button = Gtk.Button()
        self.play_content = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        self.play_content.append(Gtk.Image.new_from_icon_name("media-playback-start-symbolic"))
        self.play_label = Gtk.Label(label=_t("play"))
        self.play_label.set_margin_start(8)
        self.play_revealer = Gtk.Revealer()
        self.play_revealer.set_transition_type(Gtk.RevealerTransitionType.SLIDE_LEFT)
        self.play_revealer.set_transition_duration(220)
        self.play_revealer.set_reveal_child(True)
        self.play_revealer.set_child(self.play_label)
        self.play_content.append(self.play_revealer)
        self.play_button.set_child(self.play_content)
        self.play_button.set_tooltip_text(_t("play"))
        self.play_button.add_css_class("accent-button")
        self.play_button.connect("clicked", self.on_play_clicked)
        transport_group.append(self.play_button)

        self.pause_button = Gtk.Button.new_from_icon_name("media-playback-pause-symbolic")
        self.pause_button.set_tooltip_text(_t("pause"))
        self.pause_button.connect("clicked", self.on_pause_clicked)
        transport_group.append(self.pause_button)

        self.stop_button = Gtk.Button.new_from_icon_name("media-playback-stop-symbolic")
        self.stop_button.set_tooltip_text(_t("stop"))
        self.stop_button.add_css_class("flat")
        self.stop_button.connect("clicked", self.stop_reading)
        transport_group.append(self.stop_button)
        bar.append(transport_group)

        # View toggle (PDF / Text)
        self.view_toggle = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        self.view_toggle.set_valign(Gtk.Align.CENTER)
        self.view_toggle.add_css_class("linked")
        self.pdf_toggle = Gtk.ToggleButton(label=_t("view_pdf"))
        self.text_toggle = Gtk.ToggleButton(label=_t("view_text"))
        self.pdf_toggle.connect("toggled", self.on_view_toggled, "pdf")
        self.text_toggle.connect("toggled", self.on_view_toggled, "text")
        self.view_toggle.append(self.pdf_toggle)
        self.view_toggle.append(self.text_toggle)
        bar.append(self.view_toggle)

        # Zoom (PDF mode only)
        self.zoom_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        self.zoom_box.set_valign(Gtk.Align.CENTER)
        zoom_out = Gtk.Button.new_from_icon_name("zoom-out-symbolic")
        zoom_out.set_tooltip_text(_t("zoom_out"))
        zoom_out.add_css_class("flat")
        zoom_out.connect("clicked", lambda *_: self.nudge_zoom(-0.1))
        self.zoom_box.append(zoom_out)
        self.zoom_label = Gtk.Label(label="100%")
        self.zoom_label.set_width_chars(5)
        self.zoom_box.append(self.zoom_label)
        zoom_in = Gtk.Button.new_from_icon_name("zoom-in-symbolic")
        zoom_in.set_tooltip_text(_t("zoom_in"))
        zoom_in.add_css_class("flat")
        zoom_in.connect("clicked", lambda *_: self.nudge_zoom(0.1))
        self.zoom_box.append(zoom_in)
        bar.append(self.zoom_box)

        # Transport buttons should never keep keyboard focus, otherwise Space
        # would re-trigger the last clicked button instead of play/pause.
        for button in (self.prev_button, self.next_button, self.play_button,
                       self.pause_button, self.stop_button,
                       self.pdf_toggle, self.text_toggle,
                       zoom_out, zoom_in):
            button.set_can_focus(False)

        transport_outer.append(bar)
        return transport_outer

    def progress_fraction(self) -> float:
        if not self.pages:
            return 0.0
        total = len(self.pages)
        return min(1.0, max(0.0, (self.current_page + 1) / total))

    def update_reading_progress(self) -> None:
        if not hasattr(self, "reading_progress"):
            return
        self.reading_progress.set_fraction(self.progress_fraction())
        if self.pages:
            percent = round(100 * self.progress_fraction())
            self.reading_progress.set_tooltip_text(
                _t("reading_progress_tip").format(percent=percent)
            )
        else:
            self.reading_progress.set_tooltip_text(_t("reading_progress_tip").format(percent=0))

    def _on_progress_clicked(
        self, gesture: Gtk.GestureClick, _n_press: int, x: float, _y: float
    ) -> None:
        if not self.pages:
            return
        width = self.reading_progress.get_width()
        if width <= 0:
            return
        fraction = min(1.0, max(0.0, x / width))
        total = len(self.pages)
        page = int(fraction * total)
        page = max(0, min(total - 1, page))
        self.go_to_page(page)
        gesture.set_state(Gtk.EventSequenceState.CLAIMED)

    def update_progress_subtitle(self, base: str) -> None:
        if not self.pages:
            self.title_widget.set_subtitle(base)
            return
        total = len(self.pages)
        percent = round(100 * self.progress_fraction())
        self.title_widget.set_subtitle(
            f"{base} · {self.current_page + 1}/{total} · {percent}%"
        )

    @staticmethod
    def dim_label(text: str) -> Gtk.Label:
        label = Gtk.Label(label=text)
        label.add_css_class("dim-label")
        return label

    @staticmethod
    def button_content(icon_name: str, label: str) -> Gtk.Box:
        box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        box.append(Gtk.Image.new_from_icon_name(icon_name))
        box.append(Gtk.Label(label=label))
        return box

    # ------------------------------------------------------------ shortcuts --

    def focus_is_editable(self) -> bool:
        """True when the focused widget is the page entry or inside it.

        Gtk.Entry focuses an internal Gtk.Text, so Entry.has_focus() is False
        while the user is typing in the page field.
        """
        if not self.window:
            return False
        node = self.window.get_focus()
        while node is not None:
            if node is self.page_entry or isinstance(node, Gtk.Editable):
                return True
            node = node.get_parent()
        return False

    def on_key_pressed(self, _controller, keyval: int, _keycode: int, state: Gdk.ModifierType) -> bool:
        name = Gdk.keyval_name(keyval) or ""
        ctrl = bool(state & Gdk.ModifierType.CONTROL_MASK)
        if ctrl and name.lower() == "o":
            self.open_file_picker()
            return True
        if ctrl and name == "comma":
            self.gear_button.set_active(not self.gear_button.get_active())
            return True
        if ctrl:
            return False
        if name in ("space", "Return", "KP_Enter"):
            if self.focus_is_editable():
                return False
            if self.reading:
                self.toggle_pause()
            else:
                self.start_reading()
            return True
        if name == "Escape":
            if self.reading:
                self.stop_reading(None)
                return True
            return False
        if name.lower() == "t":
            self.set_view("pdf" if self.view_mode == "text" else "text")
            return True
        if name in ("F11", "f"):
            if self.window:
                self.window.set_fullscreened(not self.window.get_fullscreened())
            return True
        if name in ("Page_Up", "p"):
            self.go_to_page(self.current_page - 1)
            return True
        if name in ("Page_Down", "n"):
            self.go_to_page(self.current_page + 1)
            return True
        if name in ("equal", "plus", "KP_Add"):
            self.nudge_zoom(0.1)
            return True
        if name in ("minus", "KP_Subtract"):
            self.nudge_zoom(-0.1)
            return True
        if name == "0":
            self.zoom = 1.0
            self.zoom_label.set_text("100%")
            if self.pages:
                self.request_page_render(self.current_page, force=True)
            return True
        return False

    # ------------------------------------------------------------ handlers --

    def voice_index(self) -> int:
        current = self.store.settings["voice"]
        for index, (_label, voice) in enumerate(VOICES):
            if voice == current:
                return index
        return 0

    def current_voice(self) -> str:
        index = min(self.voice_dropdown.get_selected(), len(VOICES) - 1)
        return VOICES[index][1]

    def current_color(self) -> str:
        index = min(self.highlight_color.get_selected(), len(HIGHLIGHT_COLORS) - 1)
        return HIGHLIGHT_COLORS[index][1]

    def on_gear_toggled(self, button: Gtk.ToggleButton) -> None:
        self.split_view.set_show_sidebar(button.get_active())

    def on_sidebar_visibility(self, *_args) -> None:
        show = self.split_view.get_show_sidebar()
        if self.gear_button.get_active() != show:
            self.gear_button.set_active(show)

    def on_voice_changed(self, *_args) -> None:
        self.store.settings["voice"] = self.current_voice()
        self.store.save()

    def on_speed_changed(self, scale: Gtk.Scale) -> None:
        rate = int(round(scale.get_value()))
        self.speed_value.set_text(f"{rate} wpm")
        self.store.settings["rate"] = rate
        self.store.save()

    def on_highlight_mode_changed(self, *_args) -> None:
        self.store.settings["highlight"] = int(self.highlight_mode.get_selected())
        self.store.save()

    def on_color_changed(self, *_args) -> None:
        self.store.settings["color"] = int(self.highlight_color.get_selected())
        self.store.save()
        self.render_lyrics()
        if self.highlight_layer:
            self.highlight_layer.queue_draw()

    def on_skip_changed(self, *_args) -> None:
        self.store.settings["skip_graphics"] = bool(self.skip_graphics.get_active())
        self.store.settings["skip_line_numbers"] = bool(self.skip_line_numbers.get_active())
        self.store.settings["bar_ticker"] = bool(self.bar_ticker.get_active())
        self.store.save()

    def on_view_toggled(self, button: Gtk.ToggleButton, mode: str) -> None:
        if not button.get_active():
            return
        self.set_view(mode)

    def set_view(self, mode: str) -> None:
        if mode not in ("pdf", "text"):
            return
        if self.view_mode == mode:
            return
        self.view_mode = mode
        self.store.settings["view"] = mode
        self.store.save()

        if mode == "pdf":
            self.text_toggle.set_active(False)
            self.pdf_toggle.set_active(True)
        else:
            self.pdf_toggle.set_active(False)
            self.text_toggle.set_active(True)

        self.zoom_box.set_visible(mode == "pdf")
        if not self.pages:
            self.stack.set_visible_child_name("empty")
        elif mode == "pdf":
            self.stack.set_visible_child_name("pdf")
            if self.page_image_index != self.current_page or self.highlight_layer is None:
                self.request_page_render(self.current_page, force=True)
        else:
            self.stack.set_visible_child_name("text")
            self.ensure_text_page(self.current_page)
            self.sync_text_to_playback()
        if mode == "pdf" and self.reading:
            # Redraw the active rects on the newly shown page.
            self.last_highlight_index = None
        self.set_controls()

    def on_page_entry(self, entry: Gtk.Entry) -> None:
        text = entry.get_text().strip()
        entry.set_text("")
        if not text.isdigit() or not self.pages:
            self.sync_page_entry()
            return
        self.go_to_page(int(text) - 1)

    def nudge_zoom(self, delta: float) -> None:
        self.zoom = max(0.5, min(3.0, round(self.zoom + delta, 2)))
        self.zoom_label.set_text(f"{round(self.zoom * 100)}%")
        if self.pages:
            self.request_page_render(self.current_page, force=True)

    def watch_viewport(self) -> None:
        width = self.pdf_scroll.get_width()
        if width <= 0 or width == self.viewport_width:
            return
        self.viewport_width = width
        if self.reading or not self.pages or self.view_mode != "pdf":
            return
        if self.resize_source:
            GLib.source_remove(self.resize_source)
        self.resize_source = GLib.timeout_add(140, self._resize_rerender)

    def _resize_rerender(self) -> bool:
        self.resize_source = 0
        if self.pages and self.view_mode == "pdf" and not self.reading:
            self.request_page_render(self.current_page, force=True)
        return GLib.SOURCE_REMOVE

    # ---------------------------------------------------------- open file --

    def open_file_picker(self, *_args) -> None:
        dialog = Gtk.FileDialog()
        dialog.set_title(_t("open_pdf_title"))
        file_filter = Gtk.FileFilter()
        file_filter.set_name(_t("pdf_filter"))
        file_filter.add_mime_type("application/pdf")
        file_filter.add_pattern("*.pdf")
        filters = Gio.ListStore.new(Gtk.FileFilter)
        filters.append(file_filter)
        dialog.set_filters(filters)
        dialog.open(self.window, None, self._file_picked)

    def _file_picked(self, dialog: Gtk.FileDialog, result: Gio.AsyncResult) -> None:
        try:
            selected = dialog.open_finish(result)
        except GLib.Error:
            return
        path = selected.get_path() if selected else None
        if path:
            self.set_pdf(Path(path))

    def set_pdf(self, path: Path) -> None:
        if path.suffix.lower() != ".pdf" or not path.is_file():
            return
        self.stop_reading(None, update_status=False)
        self.resume_word = None
        self.active_start_word = 0
        self.document_token += 1
        token = self.document_token
        self.pdf_path = path
        self.store.remember_document(str(path))
        self.pages = []
        self.page_analyses.clear()
        self.analysis_inflight.clear()
        self.pending_analyses.clear()
        self.pages_loading = True
        self.autoplay_page = None
        self.current_page = 0
        self.page_image_index = None
        self.rendering_request = None
        self.text_spans = []
        self.text_token_index = []
        self.text_phrases = []
        self.text_cursor = 0
        self.text_spans_page = None
        self.active_phrase_index = None
        self.active_word_indices = set()
        self.render_lyrics()
        self.viewer_placeholder = Gtk.Label(label=_t("loading"))
        self.viewer_placeholder.add_css_class("dim-label")
        self._set_viewer(self.viewer_placeholder)
        self.title_widget.set_title(path.name)
        self.title_widget.set_subtitle(_t("loading"))
        self.set_controls()
        saved = self.store.page_for(str(path))
        self.resume_paragraph = self.store.paragraph_for(str(path))
        self.resume_paragraph_pending = self.resume_paragraph
        self.current_paragraph = self.resume_paragraph
        self.current_word = 0
        self.active_start_word = 0
        self.update_reading_progress()
        threading.Thread(
            target=self.load_document_worker, args=(path, token, saved), daemon=True
        ).start()

    def _set_viewer(self, widget: Gtk.Widget) -> None:
        child = self.viewer_box.get_first_child()
        while child:
            nxt = child.get_next_sibling()
            self.viewer_box.remove(child)
            child = nxt
        self.viewer_box.append(widget)

    def load_document_worker(self, path: Path, token: int, saved_page: int) -> None:
        try:
            try:
                os.setpriority(os.PRIO_PROCESS, threading.get_native_id(), 10)
            except OSError:
                pass

            def on_open(total: int, priority: int) -> None:
                self.events.put(("document-opened", (token, total, priority)))

            def on_page(index: int, total: int, data: PageData) -> None:
                self.events.put(("page-loaded", (token, index, total, data)))

            load_document_progressive(
                path,
                saved_page,
                on_open,
                on_page,
                cancelled=lambda: token != self.document_token,
            )
            self.events.put(("document-loaded", (token, None, None)))
        except Exception as error:  # noqa: BLE001
            self.events.put(("document-loaded", (token, [], str(error))))

    # ------------------------------------------------------- page control --

    def go_to_page(self, page_index: int) -> None:
        if not self.pages:
            return
        index = max(0, min(len(self.pages) - 1, page_index))
        if self.reading:
            self.stop_reading(None, update_status=False)
        if index == self.current_page and self.page_image_index == index:
            self.show_page(index)
            return
        self.show_page(index)

    def show_page(self, page_index: int) -> None:
        if not 0 <= page_index < len(self.pages):
            return
        changed_page = page_index != self.current_page
        self.current_page = page_index
        if changed_page and not getattr(self, "_preserve_resume", False):
            self.current_paragraph = 0
            self.resume_paragraph_pending = 0
            self.resume_paragraph = 0
        self._preserve_resume = False
        if self.pdf_path:
            self.store.remember_page(str(self.pdf_path), page_index, self.current_paragraph)
        self.sync_page_entry()
        self.update_reading_progress()
        if self.view_mode == "pdf":
            self.stack.set_visible_child_name("pdf")
            self.request_page_render(page_index)
        else:
            self.stack.set_visible_child_name("text")
            self.ensure_text_page(page_index)
        self.set_controls()

    def sync_page_entry(self) -> None:
        if self.pages:
            self.page_entry.set_text(str(self.current_page + 1))
            self.page_total.set_text(f"{_t('of')} {len(self.pages)}")
            self.page_entry.set_sensitive(True)
        else:
            self.page_entry.set_text("")
            self.page_total.set_text("")
            self.page_entry.set_sensitive(False)

    def request_page_render(self, page_index: int, force: bool = False) -> None:
        if not self.pdf_path or not 0 <= page_index < len(self.pages):
            return
        self.render_token += 1
        token = self.render_token
        document_token = self.document_token
        target_width = self.target_render_width()
        if (
            not force
            and self.page_image_index == page_index
            and self.page_image_scale != (1.0, 1.0)
        ):
            # Same page already rendered: only re-render if the width changed.
            pass
        self.rendering_request = (document_token, page_index, target_width)
        if self.page_image_index != page_index:
            self.viewer_placeholder = Gtk.Label(label=_t("loading"))
            self.viewer_placeholder.add_css_class("dim-label")
            self._set_viewer(self.viewer_placeholder)
        threading.Thread(
            target=self.render_page_worker,
            args=(self.pdf_path, page_index, token, document_token, target_width),
            daemon=True,
        ).start()

    def target_render_width(self) -> int:
        viewport = max(self.pdf_scroll.get_width() - 40, 320)
        return int(max(320, min(2600, viewport * self.zoom)))

    def render_page_worker(
        self, path: Path, page_index: int, token: int, document_token: int, target_width: int
    ) -> None:
        try:
            image, x_scale, y_scale = render_page(path, page_index, target_width)
            payload = (token, document_token, page_index, image, x_scale, y_scale, None)
        except Exception as error:  # noqa: BLE001
            payload = (token, document_token, page_index, b"", 1.0, 1.0, str(error))
        self.events.put(("page-rendered", payload))

    def cancel_pdf_scroll_animation(self) -> None:
        if self.scroll_anim_source:
            GLib.source_remove(self.scroll_anim_source)
            self.scroll_anim_source = 0

    def animate_pdf_scroll(self, target: float) -> None:
        adjustment = self.pdf_scroll.get_vadjustment()
        page_size = adjustment.get_page_size()
        upper = max(adjustment.get_lower(), adjustment.get_upper() - page_size)
        target = max(adjustment.get_lower(), min(upper, target))
        current = adjustment.get_value()
        if abs(target - current) < 2.0:
            return
        self.cancel_pdf_scroll_animation()
        self.scroll_anim_start = current
        self.scroll_anim_target = target
        self.scroll_anim_start_time = GLib.get_monotonic_time()
        self.scroll_anim_source = GLib.timeout_add(16, self._step_pdf_scroll)

    def _step_pdf_scroll(self) -> bool:
        adjustment = self.pdf_scroll.get_vadjustment()
        elapsed = (GLib.get_monotonic_time() - self.scroll_anim_start_time) / 1_000_000
        progress = min(1.0, elapsed / 0.32)
        eased = 1.0 - (1.0 - progress) ** 3
        value = self.scroll_anim_start + (
            self.scroll_anim_target - self.scroll_anim_start
        ) * eased
        adjustment.set_value(value)
        if progress >= 1.0:
            self.scroll_anim_source = 0
            return GLib.SOURCE_REMOVE
        return GLib.SOURCE_CONTINUE

    def keep_active_in_view(
        self, rects: tuple[tuple[float, float, float, float], ...]
    ) -> None:
        """Keep the highlighted line near the middle of the PDF viewport."""
        if (
            self.view_mode != "pdf"
            or not rects
            or self.page_image_index is None
            or self.active_page is None
            or self.page_image_index != self.active_page
        ):
            return
        adjustment = self.pdf_scroll.get_vadjustment()
        page_size = adjustment.get_page_size()
        if page_size <= 0:
            page_size = float(self.pdf_scroll.get_height())
        if page_size <= 0:
            return
        y_scale = self.page_image_scale[1]
        margin_top = 18.0  # viewer_box top margin
        tops = [rect[1] for rect in rects]
        bottoms = [rect[3] for rect in rects]
        line_top = min(tops) * y_scale + margin_top
        line_bottom = max(bottoms) * y_scale + margin_top
        content_y = (line_top + line_bottom) / 2.0

        focus_ratio = 0.46
        value = adjustment.get_value()
        visible_focus = value + page_size * focus_ratio
        comfort_band = page_size * 0.18
        too_high = line_top < value + page_size * 0.16
        too_low = line_bottom > value + page_size * 0.74
        far_from_focus = abs(content_y - visible_focus) > comfort_band
        if not (too_high or too_low or far_from_focus):
            return
        target = content_y - page_size * focus_ratio
        self.animate_pdf_scroll(target)

    def display_page_image(
        self, page_index: int, image: bytes, x_scale: float, y_scale: float
    ) -> None:
        self.cancel_pdf_scroll_animation()
        texture = Gdk.Texture.new_from_bytes(GLib.Bytes.new(image))
        picture = Gtk.Picture.new_for_paintable(texture)
        picture.set_can_shrink(False)
        width = texture.get_width()
        height = texture.get_height()
        picture.set_size_request(width, height)

        overlay = Gtk.Overlay()
        overlay.set_size_request(width, height)
        overlay.set_child(picture)
        self.highlight_layer = Gtk.DrawingArea()
        self.highlight_layer.set_content_width(width)
        self.highlight_layer.set_content_height(height)
        self.highlight_layer.set_size_request(width, height)
        self.highlight_layer.set_can_target(False)
        self.highlight_layer.set_draw_func(self.draw_highlights)
        overlay.add_overlay(self.highlight_layer)

        frame = Gtk.Frame()
        frame.add_css_class("pdf-page")
        frame.set_child(overlay)
        self._set_viewer(frame)
        self.page_image_index = page_index
        self.page_image_scale = (x_scale, y_scale)
        self.active_rects = ()
        self.last_highlight_index = None
        self.pdf_scroll.get_vadjustment().set_value(0)

    def draw_highlights(self, _area: Gtk.DrawingArea, context, _width: int, _height: int) -> None:
        color_text = self.current_color()
        color = Gdk.RGBA()
        color.parse(color_text)
        x_scale, y_scale = self.page_image_scale
        context.set_source_rgba(color.red, color.green, color.blue, 0.43)
        for x0, y0, x1, y1 in self.active_rects:
            context.rectangle(
                x0 * x_scale,
                y0 * y_scale,
                max(2, (x1 - x0) * x_scale),
                max(3, (y1 - y0) * y_scale),
            )
        context.fill()

    # ---------------------------------------------------------- text view --

    def prepare_page_text(self, page_index: int, analysis=None) -> None:
        """Build the sentence/paragraph map for a page without showing it."""
        if analysis is None:
            analysis = self.page_analyses.get(page_index)
        if analysis is None:
            return
        words = analysis.speech_words(
            bool(self.skip_graphics.get_active()),
            bool(self.skip_line_numbers.get_active()),
        )
        self.fill_text(words)
        self.text_spans_page = page_index
        if self.view_mode == "text":
            self.position_text_at_word(0)

    def ensure_text_page(self, page_index: int) -> None:
        if not self.pdf_path:
            return
        if self.text_spans_page == page_index and self.text_phrases:
            self.stack.set_visible_child_name("text")
            self.render_lyrics()
            return
        analysis = self.page_analyses.get(page_index)
        if analysis is None:
            self.request_analysis(page_index)
            self.fill_text((), placeholder=_t("analyzing").format(n=page_index + 1))
            return
        words = analysis.speech_words(
            bool(self.skip_graphics.get_active()),
            bool(self.skip_line_numbers.get_active()),
        )
        self.fill_text(words)
        self.text_spans_page = page_index
        pending_paragraph = int(getattr(self, "resume_paragraph_pending", 0) or 0)
        if pending_paragraph and page_index == self.current_page:
            self.position_text_at_word(self.paragraph_start_word(pending_paragraph))
            self.current_paragraph = pending_paragraph
        self.stack.set_visible_child_name("text")

    @staticmethod
    def ends_sentence(text: str) -> bool:
        stripped = text.rstrip("\"\'”’»)]}")
        return stripped.endswith((".", "!", "?", "…"))

    def fill_text(self, words: tuple[WordBox, ...], placeholder: str | None = None) -> None:
        self.text_phrases = []
        self.text_token_index = []
        self.text_spans = []
        self.text_cursor = 0
        self.active_phrase_index = None
        self.active_word_indices = set()
        self.paragraph_for_word = {}
        self.paragraph_first_word = []
        self.page_paragraphs = []
        if not words:
            if placeholder:
                self.text_phrases = [
                    {"words": [(placeholder, -1)], "placeholder": True}
                ]
                self.active_phrase_index = 0
            self.render_lyrics()
            return

        # Group words into sentence-like lyric lines. A new paragraph (block)
        # or sentence-ending punctuation starts a new line.
        word_chunk, self.paragraph_first_word = reading_chunks(words)
        raw_phrases: list[list[tuple[str, list[str], int]]] = []
        current: list[tuple[str, list[str], int]] = []
        block = None
        word_cursor = -1
        for word in words:
            if not word.text.strip():
                continue
            word_cursor += 1
            if block is not None and word.block != block and current:
                raw_phrases.append(current)
                current = []
            block = word.block
            current.append((word.text, _tokens(word.text), word_chunk[word_cursor]))
            if self.ends_sentence(word.text):
                raw_phrases.append(current)
                current = []
        if current:
            raw_phrases.append(current)

        word_index = 0
        for phrase_index, entries in enumerate(raw_phrases):
            display: list[tuple[str, int]] = []
            phrase_paragraph = entries[0][2] if entries else 0
            for word_text, tokens, p_idx in entries:
                display.append((word_text, word_index))
                for token in tokens:
                    self.text_token_index.append((token, phrase_index, word_index))
                self.paragraph_for_word[word_index] = p_idx
                word_index += 1
            self.page_paragraphs.append(phrase_paragraph)
            self.text_phrases.append({"words": display, "placeholder": False})
        self.active_phrase_index = 0
        self.current_text_word_index = None
        self.render_lyrics()

    def token_start_for_word(self, word_index: int) -> int:
        for index, (_token, _phrase, word) in enumerate(self.text_token_index):
            if word >= word_index:
                return index
        return len(self.text_token_index)

    def position_text_at_word(self, word_index: int, render: bool = True) -> None:
        if not self.text_token_index:
            return
        pos = self.token_start_for_word(word_index)
        if pos >= len(self.text_token_index):
            return
        self.text_cursor = pos
        self.active_phrase_index = self.text_token_index[pos][1]
        self.active_word_indices = {self.text_token_index[pos][2]}
        if render:
            self.render_lyrics()

    def paragraph_start_word(self, paragraph: int) -> int:
        if not self.paragraph_first_word:
            return 0
        index = max(0, min(paragraph, len(self.paragraph_first_word) - 1))
        return self.paragraph_first_word[index]

    def save_reading_position(self) -> None:
        if not self.pdf_path:
            return
        self.store.remember_paragraph(
            str(self.pdf_path), self.current_page, self.current_paragraph
        )

    def remember_current_position(self, paragraph: int | None = None, word: int | None = None) -> None:
        if paragraph is not None:
            self.current_paragraph = max(0, int(paragraph))
        if word is not None:
            self.current_word = max(0, int(word))
        self.store.remember_page(
            str(self.pdf_path), self.current_page, self.current_paragraph
        )

    def lyric_markup(self, phrase: dict) -> str:
        parts = []
        color = self.current_color()
        for word_text, word_index in phrase["words"]:
            escaped = GLib.markup_escape_text(word_text)
            if word_index in self.active_word_indices:
                parts.append(
                    f'<span foreground="{color}" weight="bold">{escaped}</span>'
                )
            else:
                parts.append(escaped)
        return " ".join(parts)

    def render_lyrics(self) -> None:
        if not self.lyric_slots:
            return
        active = self.active_phrase_index
        for offset, label in zip(range(-2, 3), self.lyric_slots):
            for css_class in ("current", "near", "far"):
                label.remove_css_class(css_class)
            if active is None or not self.text_phrases:
                label.set_markup(" ")
                label.add_css_class("far")
                continue
            index = active + offset
            if not 0 <= index < len(self.text_phrases):
                # Keep the empty slot so the current line stays centered.
                label.set_markup(" ")
                label.add_css_class("far")
                continue
            phrase = self.text_phrases[index]
            if phrase.get("placeholder"):
                text = GLib.markup_escape_text(phrase["words"][0][0])
                if offset == 0:
                    label.set_markup(text)
                    label.add_css_class("near")
                else:
                    label.set_markup(" ")
                    label.add_css_class("far")
                continue
            if offset == 0:
                label.set_markup(self.lyric_markup(phrase))
                label.add_css_class("current")
            else:
                plain = " ".join(text for text, _ in phrase["words"])
                label.set_markup(GLib.markup_escape_text(plain))
                label.add_css_class("near" if abs(offset) == 1 else "far")

    def clear_text_highlight(self) -> None:
        self.current_text_word_index = None
        if self.active_word_indices:
            self.active_word_indices = set()
            self.render_lyrics()

    def apply_text_highlight(self, spoken: str, render: bool = True) -> None:
        if not self.text_token_index:
            return
        tokens = _tokens(spoken)
        if not tokens:
            return
        start_index = None
        last_start = len(self.text_token_index) - len(tokens)
        for start in range(self.text_cursor, last_start + 1):
            if all(
                self.text_token_index[start + k][0] == tokens[k]
                for k in range(len(tokens))
            ):
                start_index = start
                break
        if start_index is None:
            return
        self.text_cursor = start_index + len(tokens)
        phrase_index = self.text_token_index[start_index][1]
        self.active_phrase_index = phrase_index
        self.active_word_indices = {
            self.text_token_index[start_index + k][2]
            for k in range(len(tokens))
        }
        self.current_text_word_index = min(self.active_word_indices) if self.active_word_indices else None
        if render:
            self.render_lyrics()

    def current_highlight_index(self) -> int | None:
        if not self.player or not self.active_highlights:
            return None
        ok, position = self.player.query_position(Gst.Format.TIME)
        if not ok:
            return None
        seconds = position / Gst.SECOND
        for index, item in enumerate(self.active_highlights):
            if item.start <= seconds < item.end:
                return index
        return None

    def sync_text_to_playback(self) -> None:
        """Apply all highlights up to the current audio position at once.

        Used when jumping from PDF to Text while reading, so the lyric view
        opens already on the phrase being spoken.
        """
        if not self.reading or self.active_page is None:
            return
        floor = 0
        if self.active_start_word > 0 and self.text_token_index:
            floor = min(
                self.token_start_for_word(self.active_start_word),
                len(self.text_token_index) - 1,
            )
        if self.text_token_index:
            self.text_cursor = floor
            self.active_phrase_index = self.text_token_index[floor][1]
            self.active_word_indices = {self.text_token_index[floor][2]}
        active_index = self.current_highlight_index()
        if active_index is None:
            self.render_lyrics()
            return
        self.text_cursor = floor
        self.active_phrase_index = (
            self.text_token_index[floor][1] if self.text_token_index else None
        )
        self.active_word_indices = set()
        for index, item in enumerate(self.active_highlights[: active_index + 1]):
            self.apply_text_highlight(
                item.text, render=index == active_index
            )

    # ------------------------------------------------------------- reading --

    def request_analysis(self, page_index: int) -> None:
        if not self.pdf_path or not 0 <= page_index < len(self.pages):
            return
        if page_index in self.page_analyses:
            return
        if self.pages[page_index] is None:
            self.pending_analyses.add(page_index)
            return
        page = self.pages[page_index]
        if page is None:
            # Still being extracted in the background; analyse once ready.
            self.pending_analyses.add(page_index)
            return
        self.pending_analyses.discard(page_index)
        request = (self.document_token, page_index)
        if request in self.analysis_inflight:
            return
        self.analysis_inflight.add(request)
        threading.Thread(
            target=self.analysis_worker,
            args=(self.document_token, page_index, self.pdf_path, page),
            daemon=True,
        ).start()

    def analysis_worker(
        self, document_token: int, page_index: int, path: Path, page: PageData
    ) -> None:
        try:
            try:
                os.setpriority(os.PRIO_PROCESS, threading.get_native_id(), 10)
            except OSError:
                pass
            result = analyze_page(page, path, page_index)
            self.events.put(("analysis-ready", (document_token, page_index, result, None)))
        except Exception as error:  # noqa: BLE001
            self.events.put(("analysis-ready", (document_token, page_index, None, str(error))))

    def start_reading(self, *_args) -> None:
        if self.reading:
            return
        if not self.pages:
            self.title_widget.set_subtitle(_t("choose_first"))
            return
        index = self.next_readable_page(self.current_page)
        if index is None:
            self.title_widget.set_subtitle(_t("no_text"))
            return
        self.read_generation += 1
        self.cancel = threading.Event()
        self.reading = True
        self.paused = False
        self.active_page = None
        self.waiting_page = index
        self.active_highlights = []
        self.last_highlight_index = None
        self.active_start_word = 0
        # Reading starts at the beginning of the page unless resuming.
        self.text_cursor = 0
        self.active_phrase_index = 0 if self.text_phrases else None
        self.active_word_indices = set()
        self.render_lyrics()
        self.set_play_face(False)
        self.set_controls()
        self.update_progress_subtitle(_t("analyzing").format(n=index + 1))
        self._preserve_resume = True
        self.show_page(index)
        self._prepare_audio(index)

    def _focus_entry(self) -> bool:
        self.page_entry.grab_focus()
        return GLib.SOURCE_REMOVE

    def _autoplay_start(self) -> bool:
        self.start_reading()
        return GLib.SOURCE_REMOVE

    def next_readable_page(self, start: int) -> int | None:
        for index in range(max(0, start), len(self.pages)):
            page = self.pages[index]
            # Pages not yet extracted are optimistically readable; if one turns
            # out to be empty, _prepare_audio skips it when it arrives.
            if page is None or page.text.strip():
                return index
        return None

    def _prepare_audio(self, page_index: int) -> None:
        analysis = self.page_analyses.get(page_index)
        if analysis is None:
            self.request_analysis(page_index)
            return
        full_words = analysis.speech_words(
            bool(self.skip_graphics.get_active()),
            bool(self.skip_line_numbers.get_active()),
        )
        self.fill_text(full_words)
        self.text_spans_page = page_index
        start_word = 0
        if self.resume_word is not None and full_words:
            start_word = max(0, min(len(full_words) - 1, int(self.resume_word)))
        elif getattr(self, "resume_paragraph_pending", 0) and page_index == self.current_page:
            # Starting a fresh reading session (not a handoff): begin at the
            # paragraph where the last session stopped, so the listener gets
            # the context back.
            start_word = self.paragraph_start_word(int(self.resume_paragraph_pending))
        self.resume_word = None
        self.resume_paragraph_pending = 0
        self.resume_paragraph = 0
        self.active_start_word = start_word
        words = full_words[start_word:]
        text = " ".join(word.text for word in words)
        if not text.strip():
            self.title_widget.set_subtitle(_t("skipped").format(n=page_index + 1))
            self._advance_after(page_index)
            return
        self.clear_text_highlight()
        if start_word > 0:
            self.position_text_at_word(start_word)
        if self.view_mode == "text":
            self.stack.set_visible_child_name("text")
        voice = self.current_voice()
        boundary = "SentenceBoundary" if self.highlight_mode.get_selected() == 1 else "WordBoundary"
        rate_value = max(100, min(250, round(self.speed_scale.get_value())))
        rate_percent = max(-50, min(100, round((rate_value / 165 - 1) * 100)))
        rate = f"{rate_percent:+d}%"
        run_id = self.read_generation
        cancelled = self.cancel
        try:
            pipeline, source = self.create_stream_pipeline()
        except RuntimeError as error:
            self.stop_reading(None, update_status=False)
            self.title_widget.set_subtitle(str(error))
            return
        self.player = pipeline
        self.audio_source = source
        self.active_page = page_index
        self.waiting_page = None
        self.active_rects = ()
        self.last_highlight_index = None
        self.title_widget.set_subtitle(_t("connecting"))
        bus = pipeline.get_bus()
        bus.add_signal_watch()
        bus.connect("message::eos", self.on_audio_eos)
        bus.connect("message::error", self.on_audio_error)
        if pipeline.set_state(Gst.State.PLAYING) == Gst.StateChangeReturn.FAILURE:
            self.title_widget.set_subtitle(_t("audio_error").format(error="pipeline"))
            self.stop_reading(None, update_status=False)
            return
        threading.Thread(
            target=self.stream_worker,
            args=(run_id, page_index, text, words, voice, rate, boundary, source, cancelled),
            daemon=True,
        ).start()

    @staticmethod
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
        # 1 s of 24 kHz mono s16 = 48 kB; 64 kB is ~1.3 s of lead. A larger
        # queue let audio play while the streamer was still handing buffers
        # over, so a normal push could stall it for seconds on a big chunk.
        source.set_property("max-bytes", 64 * 1024)
        source.set_property("max-latency", 0)
        for element in (source, decoder, convert, resample, sink):
            pipeline.add(element)
        source.link(decoder)
        convert.link(resample)
        resample.link(sink)
        decoder.connect("pad-added", OmadictateApp.on_decode_pad_added, convert)
        return pipeline, source

    @staticmethod
    def on_decode_pad_added(_decoder: Gst.Element, pad: Gst.Pad, convert: Gst.Element) -> None:
        caps = pad.get_current_caps() or pad.query_caps(None)
        if not caps or not caps.get_size():
            return
        name = caps.get_structure(0).get_name()
        if not name.startswith("audio/"):
            return
        sink_pad = convert.get_static_pad("sink")
        if not sink_pad.is_linked():
            pad.link(sink_pad)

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

    def release_player(self) -> None:
        player = self.player
        self.player = None
        self.audio_source = None
        if player:
            player.get_bus().remove_signal_watch()
            player.set_state(Gst.State.NULL)

    def on_audio_eos(self, bus: Gst.Bus, _message: Gst.Message) -> None:
        if not self.player or bus != self.player.get_bus():
            return
        finished = self.active_page
        self.release_player()
        self.active_page = None
        self.waiting_page = None
        self.active_highlights = []
        self.active_rects = ()
        self.last_highlight_index = None
        self.clear_text_highlight()
        if self.highlight_layer:
            self.highlight_layer.queue_draw()
        if not self.reading or finished is None:
            return
        self._advance_after(finished)

    def prefetch_next_page(self, current_index: int) -> None:
        next_index = current_index + 1
        if not self.pages or next_index >= len(self.pages):
            return
        if self.pages[next_index] is None:
            # Progressive loader is already working forward through the book.
            return
        if next_index not in self.page_analyses:
            self.request_analysis(next_index)

    def _advance_after(self, finished_page: int) -> None:
        next_index = self.next_readable_page(finished_page + 1)
        if next_index is None:
            self.finish_reading()
            return
        self.current_page = next_index
        self.current_paragraph = 0
        self.current_word = 0
        self.resume_paragraph = 0
        self.resume_paragraph_pending = 0
        self.text_spans_page = None
        if self.pdf_path:
            self.store.remember_page(str(self.pdf_path), next_index, 0)
        self.sync_page_entry()
        self.update_reading_progress()
        self.waiting_page = next_index
        self.resume_word = None
        self.active_start_word = 0
        self.title_widget.set_subtitle(_t("analyzing").format(n=next_index + 1))
        if self.view_mode == "pdf":
            self.request_page_render(next_index)
        else:
            self.stack.set_visible_child_name("text")
        self._prepare_audio(next_index)

    def on_audio_error(self, bus: Gst.Bus, message: Gst.Message) -> None:
        if not self.player or bus != self.player.get_bus():
            return
        error, _debug = message.parse_error()
        self.title_widget.set_subtitle(_t("audio_error").format(error=error.message))
        self.stop_reading(None, update_status=False)

    def update_timed_highlight(self) -> bool:
        if not self.reading or self.active_page is None or not self.active_highlights:
            return GLib.SOURCE_CONTINUE
        if not self.player:
            return GLib.SOURCE_CONTINUE
        ok, position = self.player.query_position(Gst.Format.TIME)
        if not ok:
            return GLib.SOURCE_CONTINUE
        seconds = position / Gst.SECOND
        active_index = None
        for index, item in enumerate(self.active_highlights):
            if item.start <= seconds < item.end:
                active_index = index
                break
        if active_index is None and seconds >= self.active_highlights[-1].end:
            # The voice boundaries arrive in bursts, so playback can run past
            # the last boundary we have seen before the next one lands. Hold
            # the last spoken word instead of leaving a stale one from
            # earlier in the page on screen.
            active_index = len(self.active_highlights) - 1
        if active_index == self.last_highlight_index:
            return GLib.SOURCE_CONTINUE
        self.last_highlight_index = active_index
        if active_index is None:
            return GLib.SOURCE_CONTINUE
        highlight = self.active_highlights[active_index]
        if self.view_mode == "pdf":
            self.active_rects = highlight.rects
            if self.highlight_layer:
                self.highlight_layer.queue_draw()
            self.keep_active_in_view(highlight.rects)
        else:
            self.apply_text_highlight(highlight.text)
        word_index = self.current_text_word_index
        if self.view_mode == "pdf" and word_index is None:
            tokens = _tokens(highlight.text)
            if tokens:
                match = self.find_token_start(tokens, self.text_cursor)
                if match is not None:
                    self.text_cursor = match + len(tokens)
                    word_index = self.text_token_index[match][2]
        if word_index is not None:
            self.current_word = word_index
            paragraph = self.paragraph_for_word.get(word_index)
            if paragraph is not None and paragraph != self.current_paragraph:
                self.current_paragraph = paragraph
                self.save_reading_position()
        return GLib.SOURCE_CONTINUE

    def find_token_start(self, tokens: list[str], from_index: int = 0) -> int | None:
        if not self.text_token_index or not tokens:
            return None
        last_start = len(self.text_token_index) - len(tokens)
        for start in range(max(0, from_index), last_start + 1):
            if all(
                self.text_token_index[start + k][0] == tokens[k]
                for k in range(len(tokens))
            ):
                return start
        return None

    def on_play_clicked(self, *_args) -> None:
        if self.reading:
            if self.paused:
                self.resume_reading()
        else:
            self.start_reading()

    def on_pause_clicked(self, *_args) -> None:
        if self.reading and not self.paused:
            self.pause_reading()

    def toggle_pause(self, *_args) -> None:
        if not self.reading:
            return
        if self.paused:
            self.resume_reading()
        else:
            self.pause_reading()

    def pause_reading(self) -> None:
        if not self.reading or not self.player or self.active_page is None:
            return
        self.player.set_state(Gst.State.PAUSED)
        self.paused = True
        self.set_controls()
        self.save_reading_position()
        self.update_progress_subtitle(_t("paused"))

    def resume_reading(self) -> None:
        if not self.reading or not self.player or not self.paused:
            return
        self.player.set_state(Gst.State.PLAYING)
        self.paused = False
        self.set_controls()
        page = self.active_page if self.active_page is not None else self.current_page
        self.update_progress_subtitle(
            _t("reading").format(n=page + 1, total=len(self.pages))
        )

    def set_play_face(self, visible: bool) -> None:
        """Fade the Read button's icon + label out while reading is active.

        Stop (or reaching the end) restores it.
        """
        if not hasattr(self, "play_revealer"):
            return
        if visible:
            self.play_revealer.set_reveal_child(True)
            self.play_button.set_tooltip_text(_t("play"))
        else:
            self.play_revealer.set_reveal_child(False)
            self.play_button.set_tooltip_text(_t("resume"))

    def stop_reading(self, _button, update_status: bool = True) -> None:
        self.read_generation += 1
        self.cancel.set()
        self.cancel_pdf_scroll_animation()
        self.release_player()
        self.reading = False
        self.paused = False
        self.active_page = None
        self.waiting_page = None
        self.active_highlights = []
        self.active_rects = ()
        self.last_highlight_index = None
        self.resume_word = None
        self.active_start_word = 0
        self.clear_text_highlight()
        self.save_reading_position()
        if self.highlight_layer:
            self.highlight_layer.queue_draw()
        self.set_play_face(True)
        self.set_controls()
        if update_status:
            self.update_progress_subtitle(_t("stopped"))
            if self.view_mode == "text":
                self.ensure_text_page(self.current_page)

    def finish_reading(self) -> None:
        self.cancel_pdf_scroll_animation()
        self.release_player()
        self.reading = False
        self.paused = False
        self.active_page = None
        self.waiting_page = None
        self.active_highlights = []
        self.active_rects = ()
        self.last_highlight_index = None
        self.active_start_word = 0
        self.clear_text_highlight()
        self.save_reading_position()
        self.set_play_face(True)
        self.set_controls()
        self.update_progress_subtitle(_t("finished"))

    def set_controls(self) -> None:
        if not self.window:
            return
        has_doc = bool(self.pages)
        nav = has_doc and not self.reading
        # "Read aloud" is the play button: it starts, and it resumes when
        # paused. Pause and Stop only ever do their own job.
        self.play_button.set_sensitive(has_doc and (not self.reading or self.paused))
        self.pause_button.set_sensitive(self.reading and not self.paused)
        self.stop_button.set_sensitive(self.reading)
        self.prev_button.set_sensitive(nav and self.current_page > 0)
        self.next_button.set_sensitive(nav and self.current_page + 1 < len(self.pages))
        self.page_entry.set_sensitive(nav)
        self.voice_dropdown.set_sensitive(not self.reading)
        self.speed_scale.set_sensitive(not self.reading)
        self.highlight_mode.set_sensitive(not self.reading)
        self.skip_graphics.set_sensitive(not self.reading)
        self.skip_line_numbers.set_sensitive(not self.reading)
        self.open_button.set_sensitive(True)

    # -------------------------------------------------------------- events --

    def process_events(self) -> bool:
        self.watch_viewport()
        try:
            while True:
                event, payload = self.events.get_nowait()
                self._handle_event(event, payload)
        except queue.Empty:
            pass
        return GLib.SOURCE_CONTINUE

    def _handle_event(self, event: str, payload: object) -> None:
        if event == "load-progress":
            token, current, total = payload
            if token == self.document_token:
                self.title_widget.set_subtitle(
                    _t("loading_progress").format(a=current, b=total)
                )
        elif event == "document-opened":
            token, total, priority = payload
            if token != self.document_token:
                return
            # The page count is known immediately; page text is extracted in
            # the background, starting with the saved page.
            self.pages = [None] * total
            self.current_page = priority
            if self.pdf_path:
                self.store.remember_total_pages(str(self.pdf_path), total)
            self.update_progress_subtitle(_t("opened").format(n=total))
            self.sync_page_entry()
            self.update_reading_progress()
            self.set_controls()
            if self.view_mode == "text":
                self.stack.set_visible_child_name("text")
                self.ensure_text_page(priority)
            else:
                self.stack.set_visible_child_name("pdf")
                self.request_page_render(priority, force=True)
                self.request_analysis(priority)
            if getattr(self, "autoplay", False):
                self.autoplay_page = priority
            if getattr(self, "focus_entry", False):
                self.focus_entry = False
                GLib.timeout_add(300, self._focus_entry)
        elif event == "page-loaded":
            token, index, _total, data = payload
            if token != self.document_token or not 0 <= index < len(self.pages):
                return
            self.pages[index] = data
            if index in self.pending_analyses:
                self.request_analysis(index)
            if index == self.current_page and self.view_mode == "text":
                self.ensure_text_page(index)
            elif index == self.current_page and index not in self.page_analyses:
                self.request_analysis(index)
            if self.autoplay_page == index and getattr(self, "autoplay", False):
                self.autoplay = False
                self.autoplay_page = None
                GLib.timeout_add(120, self._autoplay_start)
        elif event == "document-loaded":
            token, pages, error = payload
            if token != self.document_token:
                return
            self.pages_loading = False
            if error:
                if self.pages and any(page is not None for page in self.pages):
                    # Some pages were extracted before the failure; keep what
                    # is usable and report the error in the subtitle.
                    self.title_widget.set_subtitle(
                        _t("toast_open_failed").format(error=error)
                    )
                    return
                self.pages = []
                self.stack.set_visible_child_name("empty")
                self.title_widget.set_title(_t("app_name"))
                self.title_widget.set_subtitle(_t("toast_open_failed").format(error=error))
                self.sync_page_entry()
                self.set_controls()
                return
        elif event == "analysis-ready":
            document_token, page_index, analysis, error = payload
            self.analysis_inflight.discard((document_token, page_index))
            if document_token != self.document_token or not 0 <= page_index < len(self.pages):
                return
            page_data = self.pages[page_index]
            if error or analysis is None or page_data is None:
                if page_data is None:
                    return
                analysis = PageAnalysis(page_data, frozenset(), frozenset(), 0)
            self.page_analyses[page_index] = analysis
            if page_index == self.current_page and self.text_spans_page != page_index and not self.reading:
                self.prepare_page_text(page_index, analysis)
            if self.view_mode == "text" and page_index == self.current_page:
                self.ensure_text_page(page_index)
            if self.reading and self.active_page is None and self.waiting_page == page_index:
                self._prepare_audio(page_index)
            if (
                self.reading
                and page_index == self.current_page
                and self.active_page == page_index
            ):
                self.prefetch_next_page(page_index)
        elif event == "page-rendered":
            token, document_token, index, image, x_scale, y_scale, error = payload
            if token != self.render_token or document_token != self.document_token:
                return
            self.rendering_request = None
            if error:
                self.viewer_placeholder = Gtk.Label(label=error)
                self._set_viewer(self.viewer_placeholder)
            else:
                self.display_page_image(index, image, x_scale, y_scale)
        elif event == "audio-started":
            run_id, page_index = payload
            if run_id == self.read_generation and self.active_page == page_index:
                if self.paused:
                    self.title_widget.set_subtitle(_t("paused"))
                else:
                    self.update_progress_subtitle(
                        _t("reading").format(n=page_index + 1, total=len(self.pages))
                    )
                self.prefetch_next_page(page_index)
        elif event == "timing":
            run_id, page_index, highlight = payload
            if run_id == self.read_generation and self.active_page == page_index:
                # Boundaries arrive ahead of the audio, so they are only
                # stored here. update_timed_highlight applies them according
                # to the actual playback position.
                self.active_highlights.append(highlight)
        elif event == "stream-error":
            run_id, _page_index, error = payload
            if run_id == self.read_generation and self.reading:
                self.stop_reading(None, update_status=False)
                self.title_widget.set_subtitle(_t("voice_error").format(error=error))
        elif event == "library-count":
            generation, count = payload
            if generation != getattr(self, "library_generation", 0):
                return
            if count == 0:
                self.library_status.set_visible(False)
                self.library_scroll.set_visible(False)
                self.library_empty.set_visible(True)
            else:
                self.library_status.set_text(_t("library_count").format(n=count))
                self.library_status.set_visible(True)
        elif event == "library-item":
            generation, path, cover = payload
            if generation != getattr(self, "library_generation", 0):
                return
            self.library_flow.append(self.make_book_tile(path, cover))

    # --------------------------------------------------------------- theme --

    def install_theme(self) -> None:
        display = Gdk.Display.get_default()
        if display:
            Gtk.StyleContext.add_provider_for_display(
                display, self.css_provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
            )
        self.refresh_theme()

    def refresh_theme(self) -> bool:
        try:
            stamp = THEME_COLORS.stat().st_mtime_ns
        except OSError:
            stamp = 0
        if stamp != self.theme_stamp:
            self.theme_stamp = stamp
            colors = theme_colors()
            background = colors["background"]
            foreground = colors["foreground"]
            accent = colors["accent"]
            selection = colors["selection"]
            muted = colors["muted"]
            css = f"""
                window {{ background-color: {background}; color: {foreground}; }}
                .dim-label {{ color: {muted}; }}
                .pdf-viewer {{ background-color: {background}; }}
                .pdf-page {{ background-color: white; border-radius: 4px; }}
                .accent-button {{
                    background-color: {accent};
                    color: {background};
                    font-weight: 600;
                }}
                .accent-button:hover {{ background-color: {foreground}; }}
                .lyric {{
                    font-size: 13pt;
                    color: {muted};
                    min-height: 1.5em;
                    transition: opacity 220ms ease, color 220ms ease;
                }}
                .lyric.near {{ opacity: 0.78; }}
                .lyric.far {{ opacity: 0.34; }}
                .lyric.current {{
                    font-size: 17pt;
                    font-weight: 700;
                    color: {foreground};
                    background-color: alpha({selection}, 0.6);
                    border-radius: 14px;
                    padding: 10px 18px;
                    opacity: 1;
                }}
                .book-tile {{ padding: 8px; border-radius: 10px; background: alpha({selection}, 0.35); }}
                .book-tile:hover {{ background: alpha({selection}, 0.75); }}
                progressbar.reading-progress {{
                    min-height: 6px;
                    margin: 0;
                    padding: 0;
                    border-radius: 0;
                    background-color: alpha({muted}, 0.25);
                }}
                progressbar.reading-progress trough {{
                    min-height: 6px;
                    border-radius: 0;
                    background-color: alpha({muted}, 0.25);
                }}
                progressbar.reading-progress progress {{
                    min-height: 6px;
                    border-radius: 0;
                    background-color: {accent};
                }}
                scale highlight {{ background-color: {accent}; }}
                scale slider {{ background-color: {accent}; }}
                switch:checked {{ background-color: {accent}; }}
                checkbutton check:checked {{ background-color: {accent}; }}
                dropdown > button {{ background-color: alpha({selection}, 0.5); }}
            """
            self.css_provider.load_from_data(css)
        return GLib.SOURCE_CONTINUE

    def on_close(self, _window: Gtk.Window) -> bool:
        self.stop_reading(None, update_status=False)
        self.store.save()
        self.window = None
        return False

    def install_window_session(self) -> None:
        # Pause when the window is minimized or hidden; the text-mode reader
        # resumes from the same paragraph. Nothing happens when the app is
        # covered by another window unless the user hides it.
        if not self.window:
            return
        self.window.connect("notify::minimized", self._on_minimized_changed)

    def _on_minimized_changed(self, window, _pspec) -> None:
        if window.get_minimized() and self.reading:
            self.pause_reading()


def main() -> None:
    Adw.init()
    app = OmadictateApp()
    for arg in sys.argv[1:]:
        if arg == "--library":
            app.start_library = True
        elif arg == "--read":
            app.autoplay = True
        elif arg == "--settings":
            app.start_settings = True
        elif arg == "--focus-entry":
            app.focus_entry = True
        elif not arg.startswith("-"):
            app.pending_path = arg
    app.run(None)


if __name__ == "__main__":
    main()
