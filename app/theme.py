"""全局黑白极简主题：Qt 调色板（QPalette）+ 样式表（QSS）双层配合。

设计取向：
- 纯黑白灰，没有彩色：只有「黑 / 白 / 灰阶」，靠明度和线宽区分层次；
- 细线、小圆角、大留白，去掉渐变、光晕、彩色描边；
- 调色板负责容器底色（窗口、菜单栏、状态栏），Fusion 风格绘制，跨平台稳定；
- 样式表负责细节（按钮、输入框、单选、分组框、菜单），相当于 Qt 版的 CSS。

想改整体明暗，只调下面这几个色值就行。
"""

from PySide6.QtGui import QColor, QPalette

# ---------- 色板（只有黑 / 白 / 灰） ----------

INK = QColor(10, 10, 10)            # 主背景：近黑
SURFACE = QColor(17, 17, 17)        # 卡片 / 面板
SURFACE_HI = QColor(24, 24, 24)     # 悬停态
LINE = QColor(38, 38, 38)           # 分割线 / 边框
LINE_HI = QColor(70, 70, 70)        # 强调边框
TEXT_MAIN = QColor(237, 237, 237)   # 主要文字
TEXT_DIM = QColor(138, 138, 138)    # 次要文字
TEXT_DISABLED = QColor(74, 74, 74)
WHITE = QColor(255, 255, 255)


def build_dark_palette() -> QPalette:
    """构造黑白极简调色板，交给 Fusion 风格统一绘制容器控件。"""
    palette = QPalette()
    palette.setColor(QPalette.ColorRole.Window, INK)
    palette.setColor(QPalette.ColorRole.WindowText, TEXT_MAIN)
    palette.setColor(QPalette.ColorRole.Base, SURFACE)
    palette.setColor(QPalette.ColorRole.AlternateBase, QColor(13, 13, 13))
    palette.setColor(QPalette.ColorRole.Text, TEXT_MAIN)
    palette.setColor(QPalette.ColorRole.Button, SURFACE)
    palette.setColor(QPalette.ColorRole.ButtonText, TEXT_MAIN)
    palette.setColor(QPalette.ColorRole.BrightText, WHITE)
    palette.setColor(QPalette.ColorRole.Highlight, WHITE)
    palette.setColor(QPalette.ColorRole.HighlightedText, INK)
    palette.setColor(QPalette.ColorRole.ToolTipBase, SURFACE)
    palette.setColor(QPalette.ColorRole.ToolTipText, TEXT_MAIN)
    palette.setColor(QPalette.ColorRole.PlaceholderText, QColor(96, 96, 96))

    for role in (
        QPalette.ColorRole.Text,
        QPalette.ColorRole.ButtonText,
        QPalette.ColorRole.WindowText,
    ):
        palette.setColor(QPalette.ColorGroup.Disabled, role, TEXT_DISABLED)
    return palette


# ---------- 样式表 ----------

APP_QSS = """
QWidget {
    font-family: "Inter", "Microsoft YaHei UI", "PingFang SC", "Segoe UI",
                 "Noto Sans CJK SC", sans-serif;
    font-size: 13px;
}

QLabel {
    background: transparent;
}

/* ---------- 弹出菜单 ---------- */
QMenu {
    background-color: #0d0d0d;
    color: #ededed;
    border: 1px solid #262626;
    border-radius: 8px;
    padding: 6px;
}
QMenu::item {
    padding: 7px 26px 7px 14px;
    border-radius: 5px;
}
QMenu::item:selected {
    background-color: #ffffff;
    color: #0a0a0a;
}
QMenu::separator {
    height: 1px;
    background: #242424;
    margin: 5px 8px;
}

/* ---------- 设置页分组：细线框，不填充 ---------- */
QGroupBox {
    background-color: transparent;
    border: 1px solid #262626;
    border-radius: 10px;
    margin-top: 18px;
    padding: 18px 16px 14px 16px;
    color: #ededed;
}
QGroupBox::title {
    subcontrol-origin: margin;
    subcontrol-position: top left;
    left: 14px;
    padding: 0 8px;
    color: #ffffff;
    font-weight: 600;
    letter-spacing: 0.5px;
}

/* ---------- 输入框：一条细边，聚焦时变白 ---------- */
QLineEdit {
    background-color: #0d0d0d;
    border: 1px solid #2a2a2a;
    border-radius: 7px;
    padding: 7px 10px;
    color: #ededed;
    selection-background-color: #ffffff;
    selection-color: #0a0a0a;
}
QLineEdit:hover {
    border-color: #3d3d3d;
}
QLineEdit:focus {
    border-color: #ffffff;
}
QLineEdit:disabled {
    color: #4a4a4a;
    border-color: #1e1e1e;
}

/* ---------- 按钮：描边幽灵按钮；主按钮反白 ---------- */
QPushButton {
    background-color: transparent;
    border: 1px solid #333333;
    border-radius: 7px;
    padding: 7px 16px;
    color: #ededed;
}
QPushButton:hover {
    border-color: #ffffff;
    background-color: #141414;
}
QPushButton:pressed {
    background-color: #ffffff;
    color: #0a0a0a;
    border-color: #ffffff;
}
QPushButton:disabled {
    color: #4a4a4a;
    border-color: #1f1f1f;
}
QPushButton:default {
    background-color: #ffffff;
    border-color: #ffffff;
    color: #0a0a0a;
}
QPushButton:default:hover {
    background-color: #e6e6e6;
    border-color: #e6e6e6;
    color: #0a0a0a;
}
QPushButton:default:pressed {
    background-color: #cfcfcf;
    border-color: #cfcfcf;
}

/* ---------- 单选按钮：白圈 + 空心 ---------- */
QRadioButton {
    color: #ededed;
    spacing: 9px;
    padding: 3px 0;
}
QRadioButton::indicator {
    width: 18px;
    height: 18px;
    border-radius: 9px;
    border: 1px solid #4a4a4a;
    background-color: transparent;
}
QRadioButton::indicator:hover {
    border-color: #ffffff;
}
QRadioButton::indicator:checked {
    border: 1px solid #ffffff;
    background-color: #ffffff;
}
QRadioButton:disabled {
    color: #4a4a4a;
}

/* ---------- 气泡提示 ---------- */
QToolTip {
    background-color: #0d0d0d;
    color: #ededed;
    border: 1px solid #333333;
    border-radius: 5px;
    padding: 6px 8px;
}

/* ---------- 滚动条：极细 ---------- */
QScrollBar:vertical {
    background: transparent;
    width: 8px;
    margin: 2px;
}
QScrollBar::handle:vertical {
    background: #333333;
    border-radius: 4px;
    min-height: 28px;
}
QScrollBar::handle:vertical:hover {
    background: #555555;
}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
    height: 0;
}
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {
    background: transparent;
}
"""
