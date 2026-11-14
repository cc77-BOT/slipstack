"""缩略图加载与缓存：后台线程解码图片，避免滑动时卡顿。

双级缓存：
1. 内存缓存（OrderedDict 实现简易 LRU），命中直接返回 QImage；
2. 磁盘缓存（用户缓存目录），下次启动无需重新解码原图。

注意：GUI 线程里创建 QPixmap 才安全，所以后台线程只产出 QImage，
QPixmap 的转换发生在界面绘制时。
"""
from __future__ import annotations

import hashlib
import sys
from collections import OrderedDict
from pathlib import Path

from PIL import Image, ImageOps
from PIL.ImageQt import ImageQt
from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal
from PySide6.QtGui import QImage
from platformdirs import user_cache_dir

from .config import APP_NAME

# 内存中最多保留的图片数量，超出后丢弃最久未使用的
MEMORY_CACHE_LIMIT = 60


class _WorkerSignals(QObject):
    """QRunnable 本身不能定义信号，用一个单独的 QObject 转发解码结果。"""

    finished = Signal(str, QImage)  # 图片路径, 解码并缩放后的图片


class _LoadTask(QRunnable):
    """在后台线程里解码单张图片。"""

    def __init__(self, path: str, max_side: int, cache_dir: Path) -> None:
        super().__init__()
        self._path = path
        self._max_side = max_side
        self._cache_dir = cache_dir
        self.signals = _WorkerSignals()

    def _disk_cache_path(self) -> Path:
        """用「路径 + 修改时间 + 尺寸」生成缓存文件名，文件变了缓存自动失效。"""
        try:
            mtime = Path(self._path).stat().st_mtime_ns
        except OSError:
            mtime = 0
        key = f"{self._path}|{mtime}|{self._max_side}"
        digest = hashlib.md5(key.encode("utf-8")).hexdigest()
        return self._cache_dir / f"{digest}.jpg"

    def run(self) -> None:
        try:
            cache_file = self._disk_cache_path()
            if cache_file.exists():
                image = QImage(str(cache_file))
            else:
                with Image.open(self._path) as img:
                    img = ImageOps.exif_transpose(img)  # 按 EXIF 信息修正方向
                    img.thumbnail((self._max_side, self._max_side))
                    # .copy() 切断 QImage 与 Pillow 内存缓冲的共享，避免后续崩溃
                    image = ImageQt(img.convert("RGB")).copy()
                # 写磁盘缓存，下次启动直接读取；写失败也无所谓
                try:
                    self._cache_dir.mkdir(parents=True, exist_ok=True)
                    image.save(str(cache_file), "JPEG", 90)
                except OSError:
                    pass
            if not image.isNull():
                self.signals.finished.emit(self._path, image)
        except Exception as exc:  # 单个文件解码失败不应影响整体浏览
            print(f"[thumbnail] 解码失败 {self._path}: {exc}", file=sys.stderr)


class ThumbnailCache(QObject):
    """图片请求接口：内存命中直接返回，否则后台解码完成后发 imageReady 信号。"""

    imageReady = Signal(str, QImage)

    def __init__(self, max_side: int = 1600, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._max_side = max_side
        self._cache_dir = Path(user_cache_dir(APP_NAME)) / "thumbnails"
        self._memory: OrderedDict[str, QImage] = OrderedDict()
        self._pending: set[str] = set()  # 正在解码中的路径，避免重复提交任务
        self._pool = QThreadPool(self)
        self._pool.setMaxThreadCount(2)

    def request(self, path: str) -> QImage | None:
        """请求一张图。

        命中内存缓存：立即返回 QImage；
        未命中：返回 None，后台开始解码，完成后通过 imageReady 信号通知。
        """
        if path in self._memory:
            self._memory.move_to_end(path)  # 标记为最近使用
            return self._memory[path]
        if path not in self._pending:
            self._pending.add(path)
            task = _LoadTask(path, self._max_side, self._cache_dir)
            task.signals.finished.connect(self._on_loaded)
            self._pool.start(task)
        return None

    def _on_loaded(self, path: str, image: QImage) -> None:
        self._pending.discard(path)
        self._memory[path] = image
        self._memory.move_to_end(path)
        while len(self._memory) > MEMORY_CACHE_LIMIT:
            self._memory.popitem(last=False)  # 淘汰最久未使用的
        self.imageReady.emit(path, image)
