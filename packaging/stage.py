from pathlib import Path
import shutil, zipfile, fnmatch
from PIL import Image

out = Path(".private/bundle")
out.mkdir(exist_ok=True)
with zipfile.ZipFile(".private/embed.zip") as z:
    z.extractall(out)
(out / "python312._pth").write_text(
    "python312.zip\n.\nLib/site-packages\nimport site\n"
)
Image.open("512.png").save(
    ".private/icon.ico", sizes=[(32, 32), (48, 48), (128, 128), (256, 256)]
)


def copy(src, dest, match="*", skip=""):
    for p in Path(src).iterdir():
        if not any(fnmatch.fnmatch(p.name, pat) for pat in match.split()):
            continue
        if any(fnmatch.fnmatch(p.name, pat) for pat in skip.split()):
            continue
        d = out / dest / p.name
        d.parent.mkdir(parents=True, exist_ok=True)
        if p.is_dir():
            shutil.copytree(
                p,
                d,
                dirs_exist_ok=True,
                ignore=shutil.ignore_patterns(
                    "__pycache__",
                    "*.pyc",
                    "*.lib",
                    "*.pdb",
                    ".cache",
                    "tests",
                    "test",
                    "include",
                ),
            )
        else:
            shutil.copy2(p, d)


site = "Lib/site-packages"
copy(
    ".venv/" + site,
    site,
    skip="playwright* greenlet* pip* ruff* __pycache__ *.pth example.py isympy.py",
)
copy(
    "D:/AI/VoxCPM/.venv/" + site,
    site,
    "av av-* av.libs ctranslate2* faster_whisper* flatbuffers* google/protobuf huggingface_hub* httpcore httpcore-* httpx httpx-* onnxruntime* packaging packaging-* protobuf-* pyyaml* tokenizers* tqdm* yaml _yaml",
)
copy("D:/AI/VoxCPM/.venv/Lib/site-packages/google", site + "/google", "protobuf")
copy(
    "D:/AI/models/faster-whisper-small",
    "whisper",
    "config.json model.bin tokenizer.json vocabulary.txt",
)
copy("D:/LocalAI/llama.cpp-b13171-vulkan", "llama", "*.dll llama-server.exe LICENSE*")
for dest in (".", "llama"):
    copy(
        "C:/Windows/System32",
        dest,
        "msvcp140.dll msvcp140_1.dll msvcp140_2.dll vcruntime140.dll vcruntime140_1.dll concrt140.dll vcomp140.dll",
    )
copy(".private", ".private", "yolo11s.pt yunet.onnx")
copy(".", ".", "yolo11n-seg.pt")
