@echo off
chcp 65001 >nul
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  python -m venv .venv
  ".venv\Scripts\python.exe" -m pip install -U pip -i https://repo.huaweicloud.com/repository/pypi/simple
  ".venv\Scripts\python.exe" -m pip install -r requirements.txt -i https://repo.huaweicloud.com/repository/pypi/simple
  ".venv\Scripts\python.exe" -m pip install pyinstaller pytest -i https://repo.huaweicloud.com/repository/pypi/simple
)
".venv\Scripts\python.exe" main.py
