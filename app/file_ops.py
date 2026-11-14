"""文件操作层：归档移动 / 删除（回收站）/ 撤销还原。

与界面完全解耦——本文件不 import 任何 Qt 模块，方便单独测试。

设计原则：
- 绝不永久删除：「删除」一律走 send2trash 送进系统回收站，禁止 os.remove；
- 一切皆可撤销：移动类操作记录「原路径 → 新路径」，删除操作记录原路径，
  revert() 时按平台把文件从回收站找回来（Linux / macOS / Windows 分别处理）。

界面层（MainWindow）拿到每次操作返回的 FileOperation，压入自己的撤销栈；
用户按 Ctrl+Z 时调用 revert() 还原文件，再把照片插回列表。
"""
from __future__ import annotations

import os
import shutil
import struct
import subprocess
import sys
import time
import urllib.parse
from dataclasses import dataclass, field
from pathlib import Path

from send2trash import send2trash


class FileOpError(Exception):
    """文件操作失败。界面层捕获后用状态栏提示用户，不让程序崩溃。"""


@dataclass
class FileOperation:
    """一次文件操作的完整记录，撤销时靠它还原。"""

    kind: str              # "archive"（归档）/ "like"（喜欢并移动）/ "delete"（删除）
    src: str               # 原路径（撤销时还原到这里）
    dst: str = ""          # 新路径（仅移动类操作有；delete 时为空）
    folder_name: str = ""  # 目标文件夹显示名（界面提示用）
    timestamp: float = field(default_factory=time.time)


# ---------- 归档 / 喜欢（都是「移动文件」，只是语义不同） ----------

def move_file(src: str, dst_dir: str, *, kind: str = "archive", folder_name: str = "") -> FileOperation:
    """把 src 移动到 dst_dir，返回操作记录。

    目标文件夹里已有同名文件时自动改名：xxx.jpg → xxx (1).jpg，绝不覆盖。
    """
    src_p = Path(src)
    dst_dir_p = Path(dst_dir)
    if not src_p.exists():
        raise FileOpError(f"文件不存在：{src_p.name}")
    try:
        dst_dir_p.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise FileOpError(f"无法创建目标文件夹：{exc}") from exc
    dst = _dedupe(dst_dir_p / src_p.name)
    try:
        shutil.move(str(src_p), str(dst))
    except OSError as exc:
        raise FileOpError(f"移动失败：{exc}") from exc
    return FileOperation(kind=kind, src=str(src_p), dst=str(dst), folder_name=folder_name)


def _dedupe(path: Path) -> Path:
    """如果 path 已存在，返回一个不冲突的新路径（名字后面加序号）。"""
    if not path.exists():
        return path
    for i in range(1, 1000):
        candidate = path.with_name(f"{path.stem} ({i}){path.suffix}")
        if not candidate.exists():
            return candidate
    raise FileOpError("目标文件夹里同名文件太多，请先整理")


# ---------- 删除（送系统回收站，不是永久删除） ----------

def trash_file(src: str) -> FileOperation:
    """把 src 送进系统回收站，返回操作记录。"""
    path = Path(src)
    if not path.exists():
        raise FileOpError(f"文件不存在：{path.name}")
    try:
        send2trash(str(path))
    except Exception as exc:  # send2trash 可能抛 TrashPermissionError / OSError 等
        raise FileOpError(f"无法移入回收站：{exc}") from exc
    return FileOperation(kind="delete", src=str(path))


# ---------- 撤销 ----------

def revert(op: FileOperation) -> None:
    """撤销一次操作。失败抛 FileOpError，由界面层提示用户。"""
    if op.kind in ("archive", "like"):
        _revert_move(op)
    elif op.kind == "delete":
        _restore_from_trash(op.src)
    else:
        raise FileOpError(f"未知的操作类型：{op.kind}")


def _revert_move(op: FileOperation) -> None:
    """移动类操作的撤销 = 从新路径搬回原路径。"""
    dst, src = Path(op.dst), Path(op.src)
    if not dst.exists():
        raise FileOpError(f"文件已不在「{dst.parent}」（可能被手动移动过），无法自动撤销")
    if src.exists():
        raise FileOpError("原位置已存在同名文件，请先移走它再撤销")
    src.parent.mkdir(parents=True, exist_ok=True)
    try:
        shutil.move(str(dst), str(src))
    except OSError as exc:
        raise FileOpError(f"还原失败：{exc}") from exc


def _restore_from_trash(src: str) -> None:
    """删除的撤销 = 按平台从系统回收站找回文件。找不到则抛错提示手动还原。"""
    if sys.platform.startswith("linux"):
        ok = _restore_linux(src)
    elif sys.platform == "darwin":
        ok = _restore_macos(src)
    elif sys.platform == "win32":
        ok = _restore_windows(src)
    else:
        ok = False
    if not ok:
        raise FileOpError("无法自动从回收站还原，请打开系统回收站手动还原该文件")


def _restore_linux(src: str) -> bool:
    """按 freedesktop 规范解析 ~/.local/share/Trash/info 里的 .trashinfo 找回原文件。

    规范要点：files/ 里存放文件本体，info/ 里同名 .trashinfo 记录
    「Path=原始路径（URL 编码）」和「DeletionDate=删除时间」。
    文件不在 home 所在分区时，回收站也可能在挂载点的 .Trash-$UID 目录。
    """
    uid = os.getuid() if hasattr(os, "getuid") else 0
    data_home = os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local" / "share")
    anchor = Path(src).anchor  # 文件所在文件系统的根（一般是 "/"）
    candidates = [
        (Path(data_home) / "Trash"),
        Path(anchor) / f".Trash-{uid}",
        Path(anchor) / ".Trash" / str(uid),
    ]
    for trash_root in candidates:
        info_dir, files_dir = trash_root / "info", trash_root / "files"
        if not info_dir.is_dir():
            continue
        # 同一文件可能删过多次（回收站里有多个条目），还原最近一次删除的
        best: tuple[str, Path] | None = None  # (删除时间, trashinfo 路径)
        for info in info_dir.glob("*.trashinfo"):
            try:
                text = info.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            original, deleted = "", ""
            for line in text.splitlines():
                if line.startswith("Path="):
                    original = urllib.parse.unquote(line[len("Path="):])
                elif line.startswith("DeletionDate="):
                    deleted = line[len("DeletionDate="):]
            if original == src and (best is None or deleted > best[0]):
                best = (deleted, info)
        if best is None:
            continue
        info = best[1]
        trashed = files_dir / info.name[: -len(".trashinfo")]
        if not trashed.exists():
            return False
        Path(src).parent.mkdir(parents=True, exist_ok=True)
        try:
            shutil.move(str(trashed), src)
            info.unlink()  # 还原后清掉回收站记录
        except OSError:
            return False
        return True
    return False


def _restore_macos(src: str) -> bool:
    """macOS 回收站就是 ~/.Trash，按文件名找（找不到说明被改过名，放弃）。"""
    candidate = Path.home() / ".Trash" / Path(src).name
    if not candidate.exists():
        return False
    Path(src).parent.mkdir(parents=True, exist_ok=True)
    try:
        shutil.move(str(candidate), src)
    except OSError:
        return False
    return True


def _restore_windows(src: str) -> bool:
    """解析 Windows 回收站（$Recycle.Bin）里的 $I 元数据文件找回原文件。

    Vista 之后每个被删文件在回收站里是一对文件：
    - $Ixxxxxx.ext：元数据（原始路径、删除时间、文件大小）
    - $Rxxxxxx.ext：文件本体
    $I 第 2 版格式（固定 28 字节头 + UTF-16LE 路径）多年来保持稳定，
    但仍是未公开格式，所以整个流程按「尽力而为」处理，失败就提示手动还原。
    """
    try:
        out = subprocess.check_output(
            ["whoami", "/user", "/fo", "csv", "/nh"],
            text=True, stderr=subprocess.DEVNULL,
        )
        sid = out.strip().strip('"').split('","')[1]  # 输出形如 "用户名","S-1-5-21-..."
    except Exception:
        return False
    drive = Path(src).drive  # 如 "D:"；回收站按盘符分开存放
    if not drive:
        return False
    bin_dir = Path(drive + "\\") / "$Recycle.Bin" / sid
    if not bin_dir.is_dir():
        return False
    # 同名文件可能删过多次，按删除时间取最近的一条
    best: tuple[int, Path, Path] | None = None  # (删除时间, $I 路径, $R 路径)
    for info in bin_dir.glob("$I*"):
        try:
            parsed = _parse_recycle_info(info.read_bytes())
        except OSError:
            continue
        if parsed is None:
            continue
        deleted_at, original = parsed
        if original.lower() != src.lower():
            continue
        recycle = info.with_name("$R" + info.name[2:])
        if not recycle.exists():
            continue
        if best is None or deleted_at > best[0]:
            best = (deleted_at, info, recycle)
    if best is None:
        return False
    _deleted_at, info, recycle = best
    Path(src).parent.mkdir(parents=True, exist_ok=True)
    try:
        shutil.move(str(recycle), src)
        info.unlink()
    except OSError:
        return False
    return True


def _parse_recycle_info(data: bytes) -> tuple[int, str] | None:
    """解析 $I 文件（version 2）：返回 (删除时间 FILETIME, 原始路径)。

    结构：8 字节版本号(=2) + 8 字节文件大小 + 8 字节删除时间(FILETIME)
          + 4 字节路径长度(字符数，含结尾 NUL) + UTF-16LE 路径。
    """
    if len(data) < 28:
        return None
    version = struct.unpack_from("<Q", data, 0)[0]
    if version != 2:
        return None
    deleted_at = struct.unpack_from("<Q", data, 16)[0]
    char_count = struct.unpack_from("<I", data, 24)[0]
    raw = data[28 : 28 + char_count * 2]
    try:
        original = raw.decode("utf-16-le").rstrip("\x00")
    except UnicodeDecodeError:
        return None
    return deleted_at, original
