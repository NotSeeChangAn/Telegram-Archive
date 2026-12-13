"""生成两个发布资产：EXE 包（含 README/CHANGELOG/LICENSE/config）与源码包。"""
from __future__ import annotations

import hashlib
import shutil
import sys
import zipfile
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tgarchive import __version__  # noqa: E402
DIST = ROOT / "dist" / "Telegram_Archive"
RELEASE = ROOT / "release"


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def add_tree(zf: zipfile.ZipFile, base: Path, prefix: str, skip: tuple[str, ...] = ()):
    for p in base.rglob("*"):
        rel = p.relative_to(base)
        if any(part in skip or part.startswith("__pycache__") for part in rel.parts):
            continue
        if p.is_file():
            zf.write(p, f"{prefix}/{rel.as_posix()}")


def main() -> int:
    if not (DIST / "Telegram_Archive.exe").exists():
        print("没有 dist/Telegram_Archive，请先运行 build_exe.bat")
        return 1
    RELEASE.mkdir(exist_ok=True)
    for name in ("README.txt", "CHANGELOG.md", "LICENSE"):
        src = ROOT / name
        if src.exists():
            shutil.copy2(src, DIST / name)
    if not (DIST / "README.txt").exists() and (ROOT / "README.md").exists():
        shutil.copy2(ROOT / "README.md", DIST / "README.txt")
    (DIST / "config").mkdir(exist_ok=True)
    updater_dir = DIST / "updater"
    updater_dir.mkdir(exist_ok=True)
    (updater_dir / "README.txt").write_text(
        "更新由 Telegram_Archive.exe --update-apply 独立进程执行：\n"
        "校验 SHA-256 → 备份程序文件 → 替换 → 启动新版本 → 失败回滚。\n"
        "账号数据在 data 目录，更新不会删除。\n", "utf-8")

    exe_zip = RELEASE / f"TelegramArchive_EXE_v{__version__}.zip"
    with zipfile.ZipFile(exe_zip, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        add_tree(zf, DIST, "Telegram_Archive", skip=("data",))
    print("EXE 包:", exe_zip, exe_zip.stat().st_size)

    src_zip = RELEASE / f"TelegramArchive_Source_v{__version__}.zip"
    with zipfile.ZipFile(src_zip, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        for name in ("main.py", "requirements.txt", "TelegramArchive.spec",
                     "README.md", "CHANGELOG.md", "LICENSE", "build_exe.bat",
                     "run.bat", "install.bat"):
            if (ROOT / name).exists():
                zf.write(ROOT / name, f"Telegram_Archive_Source/{name}")
        add_tree(zf, ROOT / "tgarchive", "Telegram_Archive_Source/tgarchive",
                 skip=("__pycache__",))
        add_tree(zf, ROOT / "tools", "Telegram_Archive_Source/tools",
                 skip=("__pycache__",))
        add_tree(zf, ROOT / "tests", "Telegram_Archive_Source/tests",
                 skip=("__pycache__",))
    print("源码包:", src_zip, src_zip.stat().st_size)

    sums = RELEASE / "SHA256SUMS.txt"
    lines = [f"{sha256(p)}  {p.name}" for p in (exe_zip, src_zip)]
    sums.write_text("\n".join(lines) + "\n", "utf-8")
    print(sums.read_text("utf-8"))
    print("生成时间:", datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
