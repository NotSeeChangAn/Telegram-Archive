# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller 打包配置：onedir，数据目录与程序目录分离。"""
import os
import sys

block_cipher = None
ROOT = os.path.abspath(os.getcwd())

a = Analysis(
    ["main.py"],
    pathex=[ROOT],
    binaries=[],
    datas=[],
    hiddenimports=[
        "telethon.tl.types", "telethon.tl.functions", "telethon.crypto",
        "qrcode", "argon2", "cryptography.hazmat.primitives.ciphers.aead",
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["tkinter", "PIL", "numpy", "pandas", "matplotlib", "pytest"],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)
pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)
exe = EXE(
    pyz, a.scripts, [], exclude_binaries=True, name="Telegram_Archive",
    debug=False, bootloader_ignore_signals=False, strip=False, upx=False,
    console=False, disable_windowed_traceback=False, argv_emulation=False,
    target_arch=None, codesign_identity=None, entitlements_file=None,
    icon=None,
)
coll = COLLECT(
    exe, a.binaries, a.zipfiles, a.datas, strip=False, upx=False,
    upx_exclude=[], name="Telegram_Archive",
)
