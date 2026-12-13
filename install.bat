@echo off
chcp 65001 >nul
setlocal
set TARGET=%LOCALAPPDATA%\Programs\TelegramArchive
if not exist "dist\Telegram_Archive\Telegram_Archive.exe" (
  echo 未找到 dist\Telegram_Archive，请先运行 build_exe.bat
  pause
  exit /b 1
)
echo 安装到 %TARGET%
if not exist "%TARGET%" mkdir "%TARGET%"
xcopy /E /I /Y "dist\Telegram_Archive\*" "%TARGET%" >nul
powershell -NoProfile -Command ^
  "$s=New-Object -ComObject WScript.Shell; $p=Join-Path $env:USERPROFILE 'Desktop\Telegram 消息存档.lnk'; $l=$s.CreateShortcut($p); $l.TargetPath=Join-Path $env:LOCALAPPDATA 'Programs\TelegramArchive\Telegram_Archive.exe'; $l.Save()"
echo 安装完成：%TARGET%\Telegram_Archive.exe
start "" "%TARGET%\Telegram_Archive.exe"
endlocal
