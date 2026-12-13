@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo [1/3] 清理旧构建...
if exist build rmdir /s /q build
if exist dist rmdir /s /q dist
echo [2/3] PyInstaller 打包（onedir）...
".venv\Scripts\python.exe" -m PyInstaller TelegramArchive.spec --noconfirm --clean
if errorlevel 1 (
  echo 打包失败，请看上方错误。
  pause
  exit /b 1
)
echo [3/3] 生成发布包...
".venv\Scripts\python.exe" tools\package_release.py
pause
