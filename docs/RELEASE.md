# Выпуск релиза

1. Обновите версию:
   - `installer/setup_clicker.py` → `APP_VERSION`;
   - `installer/version_info.txt` → `filevers`, `prodvers`, `FileVersion`,
     `ProductVersion`;
   - `CHANGELOG.md` — добавьте раздел с датой.
2. Проверьте сборку локально:

   ```powershell
   python -m pip install -r requirements-build.txt
   python -m unittest discover -s tests -v
   powershell -ExecutionPolicy Bypass -File installer/build.ps1
   ```

3. Закоммитьте изменения и поставьте тег:

   ```powershell
   git add -A
   git commit -m "Release v1.1.0"
   git tag v1.1.0
   git push origin main --tags
   ```

4. GitHub Actions соберёт `OBS-Clicker-Setup.exe`, приложит его к релизу
   `v1.1.0` и сгенерирует release notes.
5. Проверьте релиз: скачайте exe, запустите на чистой машине (или копии
   конфига OBS), убедитесь, что установка и удаление работают.

## Проверка перед публикацией

- [ ] Нет личных путей, конфигов OBS, бэкапов и временных файлов.
- [ ] Тесты проходят.
- [ ] `git status` не показывает `build/`, `dist/`, `*.spec`, `tmp/`.
- [ ] Версия совпадает в трёх местах (см. выше).
- [ ] В README обновлены ссылки на релиз/установку, если нужно.
