# Changelog

All notable changes to Traductor Flotante are documented here.
The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project
uses [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [1.2.0]

### Added

- **F8** - translate the focused text field: select all, press `F8`, the field is replaced
  with the translation in the selected target language.
- **F9** - translate the selection with automatic `EN <-> ES` detection and a floating
  popup with *Copy* / *Close*.
- Always-on-top, draggable window with a dark theme.
- System tray integration: minimises to the background, shows the connection state and
  offers *Show* / *Hide* / *Quit*.
- Single-instance guard.
- Three translation providers (Google, MyMemory, Libre) with automatic failover and a
  bounded in-memory cache.
- Configurable hotkeys, persisted in `traductor_config.json`.

### Fixed

- The clipboard is polled with a bounded number of retries, so a slow target application no
  longer leaves a stale translation in the popup.
- The global hotkey listener is stopped before the window is closed, so the application no
  longer lingers in the tray after quitting.

## [Unreleased]

### Added

- English documentation (`README.en.md`).
- Unit tests for the dependency-free helpers (`tests/test_helpers.py`).
- Windows CI that compiles the application, runs the unit tests and the built-in self test.
