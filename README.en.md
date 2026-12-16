<p align="center">
  <img src="assets/icon.png" width="120" alt="OBS Clicker Scene Switcher">
</p>

# OBS Clicker Scene Switcher

Switch OBS Studio scenes with a presentation clicker: **forward** = `PageDown`,
**back** = `PageUp`. Scenes are cycled in the order of the OBS scene list.

The project contains:

- a **Lua script** for OBS that registers two hotkeys and cycles scenes;
- a **Windows installer** that installs the script and registers it in the
  selected scene collections with default key bindings.

[Русское описание](README.md)

## Features

- Next / previous scene, wrapping around the list.
- Works while OBS is not focused.
- Respects the current scene (also after switching scenes manually).
- Works in Studio Mode (switches Program).
- Bindings can be changed in **Settings → Hotkeys**.
- Installer finds the OBS config automatically (including custom `[Locations]`
  paths), supports portable OBS, installs into one or all scene collections,
  creates backups, does not duplicate entries and can uninstall the script.

## Quick start

1. Download `OBS-Clicker-Setup.exe` from **Releases**.
2. Close OBS completely (if it is in the tray, right-click the icon → Exit).
3. Run the installer, choose a scene collection (or “all collections”) and
   click **Install**.
4. Start OBS and test the clicker buttons.

The executable is not code-signed, so SmartScreen may warn. Choose
“More info” → “Run anyway”.

### Manual installation

1. OBS → **Tools → Scripts** → `+` → select `src/obs-scene-cycle.lua`.
2. **Settings → Hotkeys**:
   - `Кликер: следующая сцена` → `PageDown`;
   - `Кликер: предыдущая сцена` → `PageUp`.
3. Click **OK**.

The script UI strings are in Russian; hotkey names are listed in the Hotkeys
settings window.

## Requirements

- Windows 10/11 (for the installer).
- OBS Studio with Lua scripting support (tested with 33.0.3).
- A clicker that sends `PageDown` / `PageUp` (most USB presenters do).
  Use [`tools/key-tester.ps1`](tools/key-tester.ps1) to check.

## Limitations

- While OBS is running, the regular keyboard `PageUp`/`PageDown` keys also
  switch scenes: OBS cannot distinguish the input device.
- Some clickers send `Shift+F5` followed by `Win+P` for the “start
  presentation” button; `Win+P` opens the Windows projection panel.
- In Studio Mode the script switches Program.
- `Esc` and `B` buttons are not used by the script.

## Build

```powershell
pip install -r requirements-build.txt
powershell -ExecutionPolicy Bypass -File installer/build.ps1
```

Output: `dist/OBS-Clicker-Setup.exe`. See [docs/BUILD.md](docs/BUILD.md).

Tests:

```powershell
python -m unittest discover -s tests -v
```

## AI-assisted development

**Some of the code, documentation, and build scripts were written with the
help of artificial intelligence** — the OpenCode assistant and large language
models — under the direction, review, and editing of the project author. AI
tools were used for drafting code, texts, build instructions, debugging, and
release materials. The author is responsible for the final code, architectural
decisions, licensing, and distribution; AI is not credited as, or considered to
be, an author or copyright holder.

## License

[MIT](LICENSE)
