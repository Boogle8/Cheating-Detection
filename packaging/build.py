from pathlib import Path
import shutil, zipfile, sys

base = Path(".private/Base.exe")


def write(z, p, name):
    z.write(p, str(name), compress_type=zipfile.ZIP_DEFLATED, compresslevel=2)


if "base" in sys.argv:
    shutil.copyfile(".private/Setup.exe", base)
    with zipfile.ZipFile(base, "a") as z:
        root = Path(".private/bundle")
        for p in root.rglob("*"):
            if (
                p.is_file()
                and "__pycache__" not in p.parts
                and p.suffix not in (".log", ".pyc")
            ):
                write(z, p, p.relative_to(root))
else:
    target = Path("dist/VizuClass-Setup.exe")
    with zipfile.ZipFile(base) as archive:
        offset = min(f.header_offset for f in archive.infolist())
    with base.open("rb") as old, target.open("wb") as new:
        new.write(Path(".private/Setup.exe").read_bytes())
        old.seek(offset)
        shutil.copyfileobj(old, new, 1024 * 1024)
    with zipfile.ZipFile(target, "a") as z:
        for name in "app.py desktop_ai.py vision.py head_motion.py solutions.py speech.py ocr.ps1 index.html manifest.webmanifest sw.js 180.png 192.png 512.png".split():
            write(z, name, name)
        write(z, ".private/VizuClass.exe", "VizuClass.exe")
        for p in Path("packaging").glob("*"):
            if p.is_file():
                write(z, p, p)
    print(target.stat().st_size)
