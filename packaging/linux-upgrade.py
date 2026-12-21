"""Create both Linux 0.1.3 downloads using the bundled runtime of Linux 0.1.1."""

import io
import tarfile
from pathlib import Path

src = Path("dist/VizuClass-Linux-x86_64.run")
files = ["app.py", "vision.py", "index.html"]
with src.open("rb") as stream:
    stream.seek(-250000, 2)
    tail = stream.read()
    pos = tail.rindex(b"\x1f\x8b\x08")
    offset = stream.tell() - len(tail) + pos
    with (
        tarfile.open(fileobj=io.BytesIO(tail[pos:]), mode="r:gz") as old,
        Path("dist/VizuClass-Linux-0.1.3.run").open("wb") as out,
    ):
        assert old.getnames()[-1] == "start"
        stream.seek(0)
        while offset:
            block = stream.read(min(offset, 4 * 1024 * 1024))
            out.write(block)
            offset -= len(block)
        with tarfile.open(fileobj=out, mode="w:gz") as new:
            for info in old:
                if info.name in ["app/" + name for name in files]:
                    new.add(Path(info.name).name, arcname=info.name)
                else:
                    new.addfile(info, old.extractfile(info))
            for name in ("realtime.py", ".private/fast.onnx"):
                new.add(name, arcname="app/" + name)
files.extend(["realtime.py", ".private/fast.onnx"])
with Path("dist/VizuClass-update-0.1.3.sh").open("wb") as out:
    out.write(
        Path("packaging/linux-update.sh").read_text(encoding="utf8").rstrip().encode()
        + b"\n"
    )
    with tarfile.open(fileobj=out, mode="w:gz") as tar:
        for name in files:
            tar.add(name)
