# Changelog

All notable changes to this project are documented in this file.

## [1.1.0] - 2026-12-14

### Added

- Support for custom OBS 33 `[Locations]` paths in `global.ini`
  (configuration and scene collections can be stored outside `%APPDATA%\obs-studio`).
- Support for all OBS portable-mode marker files.
- Tests for installer paths, edge cases and the image shrink helper.
- GitHub Actions workflow: tests, build and release asset.

### Fixed

- The script file is no longer deleted when it is still referenced by other
  scene collections.
- Per-collection errors are no longer ignored: the GUI shows a warning and the
  CLI exits with code 5.
- Backups are copied without the read-only attribute.
- The installer re-reads the JSON after writing to verify the entry.
- `scenes.json` (an OBS service file) is skipped when listing collections.
- Choosing a scene collections folder no longer guesses the config directory:
  it is resolved through `[Locations]`.
- `shrink_images.py` applies EXIF orientation and restores the original on a
  write failure.

## [1.0.0] - 2026-12-14

### Added

- OBS Lua script for next/previous scene switching with `PageDown` / `PageUp`.
- Windows installer with GUI: install/uninstall, backups, portable OBS support,
  multiple scene collections, preserving custom key bindings.
- Helper tools: clicker key tester, OBS WebSocket scene check, image shrinker.
