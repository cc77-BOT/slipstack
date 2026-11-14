"""配置管理：统一读写用户的 JSON 配置文件。

配置存放在平台约定目录（Linux: ~/.config、macOS: ~/Library/Application Support、
Windows: %APPDATA%），由 platformdirs 负责定位。
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

from platformdirs import user_config_dir

APP_NAME = "Slipstack"
APP_AUTHOR = "Slipstack"

# 改名前的旧应用名：首次启动新版时自动把旧配置搬过来，用户不用重新设置
LEGACY_APP_NAME = "PhotoSwipe"

MAX_ARCHIVE_FOLDERS = 3  # 归档文件夹上限：三个槽位刚好一屏摆下，多了反而难选

DEFAULT_CONFIG: dict[str, Any] = {
    "source_dirs": [],       # 要扫描的照片目录列表
    "archive_folders": [],   # 归档目标 [{"name": ..., "path": ..., "favorite": bool}]
    "double_click_mode": "like",  # "like" 仅标记喜欢；"ask_folder" 询问是否移入喜欢文件夹
    "liked_paths": [],       # 双击「喜欢」标记过的照片路径
    "folders_initialized": False,  # 三个默认归档文件夹是否已初始化（只自动建一次）
}


def app_dir() -> Path:
    """应用所在目录：源码运行 = main.py 所在目录；打包成 exe 后 = exe 所在目录。"""
    if getattr(sys, "frozen", False):  # PyInstaller 打包后
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent  # config.py 在 app/ 里


def default_archive_dir() -> Path:
    """默认归档目录：应用文件夹下的「默认归档」（快速左滑的兜底目标）。"""
    return app_dir() / "默认归档"


class Config:
    """加载 / 保存用户配置。所有配置读写都经过这一个类，便于统一管理。"""

    def __init__(self) -> None:
        self._path = Path(user_config_dir(APP_NAME, APP_AUTHOR)) / "config.json"
        self._data: dict[str, Any] = dict(DEFAULT_CONFIG)
        self._migrate_legacy_config()
        self.load()

    def _migrate_legacy_config(self) -> None:
        """从旧应用名（PhotoSwipe）的配置目录搬一次配置。

        只在「新配置还不存在」时执行，所以升级一次之后就不会再动它；
        搬运失败也不影响启动，最多是回到默认配置。
        """
        if self._path.exists():
            return
        legacy = Path(user_config_dir(LEGACY_APP_NAME, LEGACY_APP_NAME)) / "config.json"
        if not legacy.exists():
            return
        try:
            content = legacy.read_text(encoding="utf-8")
            self._path.parent.mkdir(parents=True, exist_ok=True)
            self._path.write_text(content, encoding="utf-8")
        except OSError:
            pass

    def load(self) -> None:
        if self._path.exists():
            try:
                self._data.update(json.loads(self._path.read_text(encoding="utf-8")))
            except (json.JSONDecodeError, OSError):
                # 配置文件损坏时回退默认配置，保证程序一定能启动
                pass

    def save(self) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._path.write_text(
            json.dumps(self._data, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    def get(self, key: str, default: Any = None) -> Any:
        return self._data.get(key, default)

    def set(self, key: str, value: Any) -> None:
        self._data[key] = value
        self.save()

    @property
    def config_dir(self) -> Path:
        """配置文件所在目录（设置页「打开配置文件夹」用）。"""
        return self._path.parent

    # ---------- 归档文件夹 ----------

    def archive_folders(self) -> list[dict]:
        """归档文件夹列表，元素形如 {"name": ..., "path": ..., "favorite": bool}。

        最多只返回 MAX_ARCHIVE_FOLDERS 个，超出的配置直接忽略（界面只有三个槽位）。
        """
        return (self.get("archive_folders") or [])[:MAX_ARCHIVE_FOLDERS]

    def favorite_folder(self) -> dict | None:
        """默认（最爱）归档文件夹。设了它，快速左滑会直接归档不再询问。"""
        for folder in self.archive_folders():
            if folder.get("favorite"):
                return folder
        return None

    def ensure_default_folder(self) -> dict:
        """保证存在一个默认归档文件夹，没有就自动创建一个并返回。

        快速左滑的兜底：有 favorite 用 favorite；没有 favorite 但有文件夹就用第一个；
        一个都没有才创建应用文件夹下的「默认归档」。
        """
        favorite = self.favorite_folder()
        if favorite:
            return favorite
        folders = self.archive_folders()
        if folders:
            folders[0]["favorite"] = True
            self.set("archive_folders", folders)
            return folders[0]
        path = default_archive_dir()
        try:
            path.mkdir(parents=True, exist_ok=True)
        except OSError:
            pass  # 建不出来也先返回路径，真正移动文件时会报错给用户
        folder = {"name": path.name, "path": str(path), "favorite": True}
        self.set("archive_folders", [folder])
        return folder

    def init_default_folders(self) -> None:
        """首次启动时在应用目录下建好三个默认归档文件夹：归档1 / 归档2 / 归档3。

        - 只在第一次启动时建（folders_initialized 标记），用户在设置页删掉了也不会复活；
        - 已有的文件夹条目保留，缺的用「归档N」补齐到三个；
        - 若没有任何 favorite，把第一个设为 favorite，作为快速左滑的目标。
        """
        if self.get("folders_initialized"):
            return
        folders = self.archive_folders()
        for i in (1, 2, 3):
            if len(folders) >= MAX_ARCHIVE_FOLDERS:
                break
            name = f"归档{i}"
            if any(f.get("name") == name for f in folders):
                continue
            path = app_dir() / name
            try:
                path.mkdir(parents=True, exist_ok=True)
            except OSError:
                pass  # 建不出来也先写配置，真正移动文件时会报错给用户
            folders.append({"name": name, "path": str(path), "favorite": False})
        if folders and not any(f.get("favorite") for f in folders):
            folders[0]["favorite"] = True
        self.set("archive_folders", folders)
        self.set("folders_initialized", True)

    def add_archive_folder(self, path: str, name: str = "", favorite: bool = False) -> None:
        """新增（或更新）一个归档文件夹。

        favorite=True 时会清掉其他文件夹的 favorite 标记——最爱永远只有一个。
        """
        folders = [f for f in self.archive_folders() if f.get("path") != path]
        if favorite:
            for f in folders:
                f["favorite"] = False
        folders.append({"name": name or Path(path).name, "path": path, "favorite": favorite})
        self.set("archive_folders", folders[:MAX_ARCHIVE_FOLDERS])

    # ---------- 喜欢标记 ----------

    def is_liked(self, path: str) -> bool:
        return path in (self.get("liked_paths") or [])

    def mark_liked(self, path: str) -> None:
        liked = self.get("liked_paths") or []
        if path not in liked:
            liked.append(path)
            self.set("liked_paths", liked)

    def unmark_liked(self, path: str) -> None:
        liked = self.get("liked_paths") or []
        if path in liked:
            liked.remove(path)
            self.set("liked_paths", liked)
