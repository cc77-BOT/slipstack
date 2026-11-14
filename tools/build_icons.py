"""从 assets/icon.svg 生成全部 PNG 尺寸和 icon.ico。

用法（项目根目录）：
    python tools/build_icons.py

规则：
- 128px 及以上用 icon.svg（全虚线，能看到细节）；
- 64 / 48 / 32px 用 icon-solid.svg（去掉虚线，线宽加粗）；
- 24 / 16px 用 icon-tiny.svg（再去掉外框，只留「一叠卡 + 向右箭头」）。
"""
from pathlib import Path

from PIL import Image
from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QGuiApplication, QImage, QPainter
from PySide6.QtSvg import QSvgRenderer

ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "assets"

DASHED_SIZES = (512, 256, 128)
SOLID_SIZES = (64, 48, 32)
TINY_SIZES = (24, 16)

app = QGuiApplication([])


def render(svg: Path, size: int, out: Path) -> None:
    renderer = QSvgRenderer(str(svg))
    image = QImage(size, size, QImage.Format.Format_ARGB32)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    renderer.render(painter, QRectF(0, 0, size, size))
    painter.end()
    image.save(str(out))


def main() -> None:
    for size in DASHED_SIZES:
        render(ASSETS / "icon.svg", size, ASSETS / f"icon-{size}.png")
    for size in SOLID_SIZES:
        render(ASSETS / "icon-solid.svg", size, ASSETS / f"icon-{size}.png")
    for size in TINY_SIZES:
        render(ASSETS / "icon-tiny.svg", size, ASSETS / f"icon-{size}.png")
    render(ASSETS / "icon.svg", 512, ASSETS / "icon.png")

    ico_base = Image.open(ASSETS / "icon-256.png").convert("RGBA")
    ico_base.save(
        ASSETS / "icon.ico",
        sizes=[(s, s) for s in (256, 128, 64, 48, 32, 24, 16)],
    )
    print("图标已生成：", ", ".join(f"{s}px" for s in DASHED_SIZES + SOLID_SIZES + TINY_SIZES),
          "+ icon.ico")


if __name__ == "__main__":
    main()
