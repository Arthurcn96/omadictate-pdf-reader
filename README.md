# Omadictate PDF reader

An Omarchy bar widget and GTK 4 PDF reader. The popup opens straight into the compact text-only reader with the last book on its saved paragraph; the full window also shows the PDF pages. It offers ten Microsoft Edge neural voices, live word/sentence highlighting, a five-word live reading ticker in the bar, and chart/figure and line-number skip filters.

<p align="center"><img src="preview.png" alt="Omadictate PDF reader app icon" width="256"></p>

## Demo

https://github.com/user-attachments/assets/87ec7388-37a1-410a-a65a-ccc1be4d5e9a

The bar popup reads the same book in its compact text mode, with the spoken sentence highlighted and the neighbouring lines faded:

<p align="center"><img src="media/demo-popup.png" alt="The Omadictate bar popup reading a book in text mode with the current sentence highlighted" width="429"></p>

Based on [Neotech3000/omadictate-pdf-reader](https://github.com/Neotech3000/omadictate-pdf-reader) by Enoch Lawrence (AGPL-3.0-or-later). This fork keeps the original history and adds an independent reader UI, a text-only bar popup, per-book reading memory and progress tracking.

The app uses the supplied `app-icon-for-omadictate.jpg`, cropped to a square PNG for desktop icon compatibility.

## Install on Omarchy

The plugin repository contains the launcher; the separate installer sets up the desktop app and its Python environment. The plugin manager does **not** run install scripts.

```bash
omarchy plugin add https://github.com/Arthurcn96/omadictate-pdf-reader.git
cd ~/.config/omarchy/plugins/arthurcn96.omadictate
./install.sh
omarchy plugin enable arthurcn96.omadictate
```

Click the book icon in the Omarchy bar to open the small text-only reader popup, or right-click it (or use the **Open app** button) for the full window. You can also search for **Omadictate PDF reader** in the app launcher. The app installer is user-local and does not use `sudo`.

### Dependencies

Omarchy supplies GTK 4, PyGObject, and GStreamer. MP3 playback needs the GStreamer good plugins. Install `tesseract` for OCR on scanned PDFs; without it, text-based PDFs still work. Python package dependencies are installed into a private virtual environment.

![The Omadictate library with the continue reading block and per-book progress](media/demo-library.png)

## Features

- Ten curated US and UK neural voices in a dropdown.
- Audio streams to playback as it is generated, with pause/resume.
- Compact lyric-style text view in both the bar popup and the full window, with the spoken word in the accent color and neighbouring sentences faded.
- Embedded PDF viewer with word or sentence highlights and five highlight colors. Switching between PDF and text keeps the same audio playing.
- Opens PDFs immediately and extracts page layout in the background, starting with the current page. OCR runs only when a page needs it, at reduced CPU priority to help avoid audio underruns.
- The bar popup stays open in the text view and keeps reading when closed; the full app has the PDF view, settings, and library folders.
- The last book reopens on launch at the remembered paragraph, with a Kindle-style progress bar, page x/y and percentage, and a Continue reading block in the library.
- Optional **Charts / figures** and **Line numbers** skip filters. Ordinary numbered lists are intended to remain intact.
- Uses the active Omarchy theme and the system GTK font settings.

![The settings sidebar with voice, speed, highlight color and skip filters](media/demo-config.png)

Layout analysis is local. It looks for image/vector regions and figure captions, plus numeric columns aligned at the page margin. It is heuristic: unusual layouts may not be classified correctly. Skipping charts removes detected chart-area text and captions; it cannot interpret or summarize a graph.

## Privacy

Layout detection and PDF rendering happen locally. For online neural speech, the text of the page being read is sent to Microsoft's Edge text-to-speech service through the community `edge-tts` client. Internet access is required; no API key is needed. The service and client are not an official Microsoft API integration.

## Remove

```bash
cd ~/.config/omarchy/plugins/arthurcn96.omadictate
./uninstall.sh
omarchy plugin remove arthurcn96.omadictate
```

## Development

Run the reader straight from the checkout with its private virtualenv:

```bash
./run.sh path/to/book.pdf
```

Validate the Omarchy manifest with:

```bash
omarchy plugin validate .
```

## License

AGPL-3.0-or-later. PyMuPDF is distributed under its AGPL-3.0 or commercial license; `edge-tts` is a separate GPL-licensed dependency. See [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
