@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" py -3.12 -m venv .venv
if not exist ".venv\Lib\site-packages\cv2_enumerate_cameras" .venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe launch.py %*
if errorlevel 1 pause
