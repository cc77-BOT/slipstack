"""程序入口：创建 QApplication 并打开主窗口。"""
import sys
from pathlib import Path

import pillow_heif
from PySide6.QtCore import QSize
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication

from app.config import APP_NAME, Config
from app.main_window import MainWindow
from app.theme import APP_QSS, build_dark_palette

ASSETS = Path(__file__).resolve().parent / "assets"
ICON_SIZES = (512, 256, 128, 64, 48, 32, 24, 16)


def _load_icon() -> QIcon:
    """把每个尺寸单独加进 QIcon，让 Qt 按当前场景挑合适的那张。

    大尺寸是虚线版，32px 及以下是实线版（见 tools/build_icons.py），
    如果只塞一张 512，交给系统缩放会让任务栏里的小图标糊掉。
    """
    icon = QIcon()
    for size in ICON_SIZES:
        path = ASSETS / f"icon-{size}.png"
        if path.exists():
            icon.addFile(str(path), QSize(size, size))
    if icon.isNull():
        fallback = ASSETS / "icon.png"
        if fallback.exists():
            icon = QIcon(str(fallback))
    return icon


def _enable_dark_titlebar(window) -> None:
    """Windows 10/11：把系统标题栏也刷成深色，和界面统一（失败就静默跳过）。"""
    if sys.platform != "win32":
        return
    try:
        import ctypes

        hwnd = int(window.winId())
        enabled = ctypes.c_int(1)
        for attribute in (20, 19):  # Win11 用 20，早期 Win10 用 19
            result = ctypes.windll.dwmapi.DwmSetWindowAttribute(
                hwnd, attribute, ctypes.byref(enabled), ctypes.sizeof(enabled)
            )
            if result == 0:
                break
    except Exception:
        pass  # 老系统 / 非标准窗口不支持下也无所谓，界面其余部分是深色的


def main() -> int:
    # 让 Pillow 支持 HEIC/HEIF 格式，必须在打开任何图片之前调用
    pillow_heif.register_heif_opener()

    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setStyle("Fusion")  # 统一各平台控件外观，深色调色板和样式表才能稳定生效
    app.setPalette(build_dark_palette())
    app.setStyleSheet(APP_QSS)
    icon = _load_icon()
    if not icon.isNull():
        app.setWindowIcon(icon)  # 任务栏 / 标题栏 / 窗口切换器统一图标

    config = Config()
    window = MainWindow(config)
    window.show()
    _enable_dark_titlebar(window)
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
