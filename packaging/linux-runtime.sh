#!/bin/bash
# Run in a fresh python:3.12-slim-bookworm build container after installing dependencies.
set -eu
cd /bundle
mkdir -p bin lib app/.private tessdata
cp /usr/local/bin/python3.12 bin/python
cp /usr/local/lib/libpython3.12.so.1.0 lib/
tar -C /usr/local/lib --exclude=__pycache__ --exclude='*.pyc' --exclude='torch/include' --exclude='site-packages/pip' -cf - python3.12 | tar -C lib -xf -
cp /usr/bin/tesseract bin/
cp /usr/share/tesseract-ocr/5/tessdata/{rus,eng}.traineddata tessdata/
pip freeze >app/linux-packages.txt
# Collect dynamically linked non-glibc dependencies (including OCR and OpenMP).
for f in /usr/bin/tesseract /usr/local/lib/python3.12/lib-dynload/*.so /usr/local/lib/python3.12/site-packages/{cv2/cv2*,onnxruntime/capi/onnxruntime_pybind*,torch/lib/libtorch_cpu,ctranslate2/_ext*}.so /bundle/app/llama/llama-server; do
  ldd "$f" 2>/dev/null || true
done | awk '$3 ~ /^\/(usr\/)?lib\/x86_64-linux-gnu\// {print $3}' | sort -u | while read -r file; do
  case "$(basename "$file")" in libc.so.*|libdl.so.*|libpthread.so.*|libm.so.*|librt.so.*|libresolv.so.*|libutil.so.*|libmvec.so.*) continue;; esac
  cp -L "$file" lib/
done
cp -r /usr/share/doc /bundle/licenses
tar -cf - bin lib tessdata licenses app/whisper app/llama app/.private/yolo11s.pt app/.private/yunet.onnx app/yolo11n-seg.pt app/linux-packages.txt | gzip -1 > /runtime.gz
du -sh /bundle /runtime.gz
