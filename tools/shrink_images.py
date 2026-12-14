"""Уменьшение слишком больших изображений (для «Плеера папки» OBS).

Оригинал переносится в папку backup, на его месте остаётся уменьшенная копия
с тем же именем. По умолчанию длинная сторона ограничена 3840 px.

Пример:
    python shrink_images.py "D:\\Pictures\\photo.jpg" --backup-dir backup
"""

import argparse
import os
import shutil
import tempfile

from PIL import Image, ImageOps

Image.MAX_IMAGE_PIXELS = None


def shrink(path, backup_dir, max_side=3840, quality=92):
    path = os.path.abspath(path)
    os.makedirs(backup_dir, exist_ok=True)

    with Image.open(path) as im:
        original_size = im.size
        fmt = im.format or "JPEG"

        # Быстрое уменьшение прямо при декодировании JPEG (экономит память).
        im.draft("RGB", (max_side, max_side))
        im = ImageOps.exif_transpose(im)
        im = im.convert("RGB")
        im.thumbnail((max_side, max_side), Image.LANCZOS)
        new_size = im.size

        suffix = ".jpg" if fmt.upper() in ("JPEG", "MPO") else ".png"
        fd, tmp_path = tempfile.mkstemp(prefix="shrink_", suffix=suffix, dir=os.path.dirname(path))
        os.close(fd)
        try:
            if suffix == ".jpg":
                im.save(tmp_path, "JPEG", quality=quality, optimize=True, progressive=True)
            else:
                im.save(tmp_path, "PNG", optimize=True)

            backup_path = os.path.join(backup_dir, os.path.basename(path))
            if os.path.exists(backup_path):
                base, ext = os.path.splitext(backup_path)
                backup_path = f"{base}.orig{ext}"
            shutil.move(path, backup_path)
            try:
                os.replace(tmp_path, path)
            except Exception:
                # Возвращаем оригинал на место, если не удалось записать новый файл.
                shutil.move(backup_path, path)
                raise
        except Exception:
            if os.path.exists(tmp_path):
                os.remove(tmp_path)
            raise

    return original_size, new_size, backup_path


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("files", nargs="+")
    parser.add_argument("--backup-dir", required=True)
    parser.add_argument("--max-side", type=int, default=3840)
    parser.add_argument("--quality", type=int, default=92)
    args = parser.parse_args()

    for f in args.files:
        old, new, backup = shrink(f, args.backup_dir, args.max_side, args.quality)
        print(f"{os.path.basename(f)}: {old[0]}x{old[1]} -> {new[0]}x{new[1]}")
        print(f"  оригинал: {backup}")


if __name__ == "__main__":
    main()
