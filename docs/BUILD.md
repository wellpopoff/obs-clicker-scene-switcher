# Сборка

## Требования

- Windows 10/11 (exe собирается только под Windows).
- Python 3.10+ с `pip`.
- Для тестов и утилит: Pillow; для сборки: PyInstaller.

```powershell
python -m pip install -r requirements-build.txt
```

## Тесты

```powershell
python -m unittest discover -s tests -v
```

Тесты не требуют OBS: они работают с временными копиями конфигурации и
проверяют установщик, пути `[Locations]`, портативный режим, крайние случаи
JSON и утилиту уменьшения изображений.

## Сборка exe

```powershell
powershell -ExecutionPolicy Bypass -File installer/build.ps1
```

Результат: `dist/OBS-Clicker-Setup.exe`.

Скрипт сборки:

1. Берёт `src/obs-scene-cycle.lua` и встраивает его в exe.
2. Добавляет иконку `installer/icon.ico`.
3. Добавляет версию из `installer/version_info.txt`.
4. Собирает one-file GUI (`--noconsole`).

## CI

`.github/workflows/build.yml` на каждый push/PR:

- запускает тесты;
- собирает exe;
- прикладывает его как artifact;
- при пуше тега `v*` создаёт GitHub Release и прикрепляет exe.

## Версия

Версия хранится в трёх местах:

- `installer/setup_clicker.py` → `APP_VERSION`;
- `installer/version_info.txt` → `filevers` / `prodvers` / `FileVersion` /
  `ProductVersion`;
- `CHANGELOG.md`.

При выпуске обновите все три.
