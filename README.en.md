# Traductor Flotante

A floating, always-on-top translator for Windows. It translates what you are **writing**
and what you are **reading** in any application (Telegram, Discord, WhatsApp, Slack, a
browser form, a game chat...) without leaving the window.

No API key, no account, no data leaves the machine except the text you ask it to
translate.

![version](https://img.shields.io/badge/version-1.2.0-blue) ![platform](https://img.shields.io/badge/platform-Windows%2010%2F11-lightgrey) ![python](https://img.shields.io/badge/python-3.12-green) ![license](https://img.shields.io/badge/license-MIT-green)

## Features

- **F8 - translate what you write.** Select the whole field (`Ctrl+A`), press `F8`, the
  text is replaced with its translation in the selected target language.
- **F9 - translate what you read.** Select any text (`Ctrl+C`), press `F9`. The source
  language is detected automatically for the `EN <-> ES` pair and the translation appears
  in a floating popup with *Copy* / *Close*.
- **Always-on-top window**, draggable, dark theme.
- **System tray**: the `X` button minimises to the background instead of closing; the tray
  icon shows an online/offline indicator with a *Show* / *Hide* / *Quit* menu.
- **Single instance**: only one copy can run at a time.
- **Three providers** - Google, MyMemory and Libre - with automatic failover and an
  in-app cache.

## Requirements

- Windows 10 or 11
- Python 3.10+ to run from source

## Install from source

```bash
git clone https://github.com/vRos02/traductor-flotante.git
cd traductor-flotante
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python src/traductor.py
```

## Build a standalone executable

```bash
pip install pyinstaller
pyinstaller TraductorFlotante.spec
```

The result is written to `dist/TraductorFlotante.exe`.

## Usage

1. Start the app (double click the executable, or run `python src/traductor.py`).
2. Pick the target language in the dropdown (English by default).
3. In any app: `Ctrl+A` then `F8` to translate what you are writing.
4. Select any text in any app, `Ctrl+C`, then `F9` to read the translation.

> Run the translator with the same elevation level as the target application. If the
> target runs as administrator, the simulated `Ctrl+A` / `Ctrl+C` / `Ctrl+V` keystrokes
> will not reach it otherwise.

## Self test

```bash
python src/traductor.py --selftest
```

The self test verifies the imports, builds the Tk window, checks the default target
language and reads the clipboard. The result is written to `traductor_selftest.log`.

## Project layout

```
traductor-flotante/
├── src/traductor.py          # application source
├── tests/test_helpers.py     # unit tests for the pure helpers
├── assets/                   # application icons
├── docs/                     # design notes
├── TraductorFlotante.spec    # PyInstaller recipe
└── README.md                 # Spanish documentation
```

## Documentation

- [`README.md`](README.md) - full Spanish documentation (original).
- [`docs/traductor-py-traductor-flotante-codigo-completo.md`](docs/traductor-py-traductor-flotante-codigo-completo.md)
  - annotated walkthrough of the implementation.

## License

MIT - see [`LICENSE`](LICENSE).
