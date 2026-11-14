"""手势视图：参考抖音刷视频的交互，上下滑动浏览，横向滑动整理。

浏览（阶段一的手感，保持不变）：
- 向上拖 / 滚轮下滚 / ↓ J 空格 = 下一张；向下拖 / 滚轮上滚 / ↑ K = 上一张
- 拖动时相邻照片从边缘滑入，松手按阈值或甩动速度决定切换还是弹回
- 到达首张/末张时拖动有阻尼感

整理（照片是一叠卡片，你始终在操作最上面一张）：
- 快速左滑 = 归档到默认文件夹；快速右滑 = 删除（送进回收站）；
  松手前改变主意的话，从最远点反向拖回一小段再松手即取消
- 按住不动 0.3 秒 = 「拿起」当前照片：卡片略缩小、蒙蓝
  - 向左轻拖 = 屏幕左侧滑出文件夹栏（最多三个槽位），默认选中第一个；
    卡片 1:1 跟手上下移动，滑过每个文件夹时「咔哒」吸附（音效 + 轻微弹跳），松手归档到选中的文件夹；
    向右拖回 = 卡片跟手，先退出归档选择态（回到「拿起」= 取消模式），
    继续右滑才进入删除态——「先取消、再删除」，全程不跳变
  - 向右拖 = 卡片跟手；先处于「松手取消」的中性区，拖过删除阈值才变红确认删除
  - 原地松手 = 取消，照片展开回原位

视觉方向原则（这版的核心）：
- 手势往哪边拖，颜色反馈就出现在哪一边：左 = 蓝（归档），右 = 红（删除）；
- 卡片始终跟着手指走；进入归档选择态时卡片水平方向钳在进入点，
  向右拖回则跟手退出——手指向左拖时卡片绝不向右跑，向右拖回时不跳变；
- 卡片移开后露出的永远是下一张照片，而不是黑块。

本文件只管手势和画面，不碰任何文件操作，确认后通过信号交给主窗口执行。
"""
from __future__ import annotations

import math
import struct
import tempfile
import time
import wave
from pathlib import Path

from PySide6.QtCore import (
    QEasingCurve,
    Property,
    QPointF,
    QPropertyAnimation,
    QRectF,
    QSizeF,
    Qt,
    QTimer,
    QUrl,
    Signal,
)
from PySide6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QImage,
    QLinearGradient,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QWheelEvent,
)
from PySide6.QtMultimedia import QSoundEffect
from PySide6.QtWidgets import QWidget

from .thumbnail_cache import ThumbnailCache

BG_COLOR = QColor(10, 10, 10)  # 全局背景色（与 theme.py 的黑白极简主题一致）

SWITCH_DISTANCE_RATIO = 0.25  # 纵向拖动超过窗口高度的该比例，松手即切换
SWITCH_VELOCITY = 600         # 快速甩动的速度阈值（像素/秒）
ANIMATION_DURATION = 250      # 切换/回弹动画时长（毫秒）
EDGE_RESISTANCE = 0.35        # 边界阻尼系数
PRELOAD_BEHIND = 1            # 预解码当前位置之前的图片数
PRELOAD_AHEAD = 4             # 预解码当前位置之后的图片数
WHEEL_SWITCH_THRESHOLD = 120  # 滚轮累积滚动量达到该值才切换（鼠标滚轮一格约 120）
WHEEL_IDLE_RESET = 0.3        # 滚轮停顿超过该秒数，视为一次全新的滚动手势

LONG_PRESS_MS = 300           # 按住多久算「长按拿起」
AXIS_LOCK_DISTANCE = 12       # 拖动超过该距离（像素）后锁定手势方向
H_SWITCH_RATIO = 0.25         # 快速横滑超过窗口宽度的该比例，松手即归档/删除
ARCHIVE_ENTER_DISTANCE = 40   # 长按后向左拖多少像素进入归档选择态
DELETE_ENTER_RATIO = 0.32     # 长按后向右拖过窗口宽度的该比例才确认删除（先取消、再删除）
RAIL_EXIT_DISTANCE = 50       # 归档选择态里手指明确向右越过进入点该距离，才退出选择态（故意要明显，防误触）
REVERSE_CANCEL_DISTANCE = 80  # 横滑过阈值后反向拖回该距离 = 改变主意，取消操作
CARD_ANIM_MS = 180            # 照片缩成卡片 / 展开回全屏的动画时长
REMOVE_DURATION = 200         # 归档/删除成功后照片飞出屏幕的动画时长
HEART_DURATION = 650          # 双击爱心动画时长

RAIL_MARGIN = 24              # 左侧文件夹栏距屏幕边缘
RAIL_WIDTH = 116              # 单个文件夹槽位的宽度
RAIL_SLOT_HEIGHT = 76         # 单个文件夹槽位的高度
RAIL_SLOT_SPACING = 96        # 槽位之间的垂直间距
RAIL_EDGE_RESISTANCE = 0.2    # 跟手拖出首尾槽位后的阻尼系数（比浏览更硬，卡片几乎「贴」在边界）
RAIL_DOCK_MS = 90             # 进入归档态时卡片吸附到槽位的动画时长（短一点，跟手不滞后）
RAIL_POP_MS = 160             # 切换槽位时选中项「弹一下」的动画时长（模拟触觉咔哒）
PAINT_CACHE_LIMIT = 4         # 最多缓存几张「缩放好的」图片，避免每帧重算（防止卡顿）

RAIL_TICK_MS = 150            # 槽位切换音效时长（iOS 上滑返回桌面的短促「咚」）
RAIL_TICK_VOLUME = 0.28       # 槽位切换音效音量（用户嫌大，调到一半左右）
RAIL_TICK_VERSION = "v2"      # 音效合成版本号；改音色时 bump，避免沿用旧缓存文件

ZONE_MAX_RATIO = 0.28         # 边缘色区（左侧白 / 右侧黑）的最大宽度占窗口比例
ZONE_FULL_DISTANCE = 0.22     # 拖过窗口宽度的该比例后，边缘区完全展开

# 界面基调是黑白极简，只有「滑动方向」这一处用彩色：
# 向左归档 = 蓝，向右删除 = 红。颜色只出现在大面积手势反馈上（边缘色区 + 照片蒙层），
# 文字提示条、归档栏保持黑白，避免整体变花。
ARCHIVE_BLUE = QColor(47, 111, 255)
DELETE_RED = QColor(255, 69, 58)
ARCHIVE_INK = QColor(255, 255, 255)
DELETE_INK = QColor(0, 0, 0)
INK = QColor(10, 10, 10)
LINE = QColor(60, 60, 60)
TEXT_DIM = QColor(150, 150, 150)


def _alpha(color: QColor, alpha: int) -> QColor:
    """保留色相、只改透明度，省得到处写四个参数。"""
    return QColor(color.red(), color.green(), color.blue(), alpha)


class SwipeView(QWidget):
    """全屏展示单张照片，响应上下滑动（浏览）与横向手势（整理）。"""

    indexChanged = Signal(int)
    # 选好文件夹后归档：index, 照片路径, 目标目录, 目标显示名
    archiveRequested = Signal(int, str, str, str)
    # 快速左滑：交给主窗口去找（或自动创建）默认文件夹
    archiveQuickRequested = Signal(int, str)
    deleteRequested = Signal(int, str)                # index, 照片路径
    likeRequested = Signal(int, str)                  # index, 照片路径

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._photos: list[str] = []
        self._index = 0

        # 纵向浏览
        self._offset = 0.0
        self._pending_step = 0
        self._anim: QPropertyAnimation | None = None

        # 横向手势
        self._offset_x = 0.0
        self._anim_x: QPropertyAnimation | None = None
        self._x_anim_kind = ""          # "remove"（飞出）/ "cancel"（弹回）
        self._remove_index = -1

        # 手势状态
        self._dragging = False
        self._axis = ""                 # "" / "h" / "v"
        self._long_pressed = False      # 是否已进入「拿起」状态
        self._mode = ""                 # "" / "archive" / "delete"
        self._press_x = 0.0
        self._press_y = 0.0
        self._press_offset = 0.0
        self._moves: list[tuple[float, float]] = []

        # 归档选择态（左侧文件夹栏）
        self._archive_folders: list[dict] = []
        self._rail_visible = False
        self._rail_index = 0
        self._rail_anchor_y = 0.0
        self._rail_enter_dx = 0.0       # 进入归档态那一刻的水平位置（退出判定的锚点）
        self._rail_exited = False        # 本次长按内是否已退出过归档态（防止退出后立即重新进入）
        self._peak_left = 0.0           # 本次横滑向左的最远点
        self._peak_right = 0.0          # 本次横滑向右的最远点
        self._rail = 0.0                # 文件夹栏滑入进度 0→1
        self._rail_anim: QPropertyAnimation | None = None
        self._card = 0.0                # 照片缩成卡片的进度 0→1
        self._card_anim: QPropertyAnimation | None = None
        self._card_dock_y = 0.0         # 归档选择态里卡片对齐槽位的垂直偏移（跟手模式直接赋值，进入/落位用动画）
        self._rail_base_dock = 0.0      # 跟手模式的基准：进入归档态吸附点的 dock_y，鼠标相对位移叠加其上
        # 常驻一个动画对象，切换槽位时只改起止值，不反复新建（新建/销毁本身也会带来抖动）
        self._dock_y_anim = QPropertyAnimation(self, b"cardDockY", self)
        self._dock_y_anim.setDuration(RAIL_DOCK_MS)
        self._dock_y_anim.setEasingCurve(QEasingCurve.Type.OutCubic)

        self._rail_pop = 0.0            # 切换槽位时选中项「弹一下」的动画进度 1→0
        self._rail_pop_anim: QPropertyAnimation | None = None
        self._rail_sound: QSoundEffect | None = None   # 槽位切换音效（惰性初始化）

        # 缩放好的绘制缓存：key = (照片路径, 窗口宽, 窗口高)
        # 每帧都从原图重新缩放会大量分配内存、拖慢重绘，快速上下滑动时表现为间歇性卡顿
        self._paint_cache: dict[tuple[str, int, int], tuple[QPixmap, QPixmap]] = {}

        # 长按计时：按下不动 0.3 秒后触发
        self._long_timer = QTimer(self)
        self._long_timer.setSingleShot(True)
        self._long_timer.timeout.connect(self._on_long_press)

        self._wheel_accum = 0.0
        self._wheel_last = 0.0

        self._heart = 0.0
        self._heart_anim: QPropertyAnimation | None = None

        self._cache = ThumbnailCache(max_side=1600, parent=self)
        self._cache.imageReady.connect(self._on_image_ready)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

    # ---------- 对外接口 ----------

    def set_photos(self, photos: list[str]) -> None:
        self._photos = list(photos)
        self._index = 0
        self._paint_cache.clear()  # 换目录了，旧的缩放缓存没用了
        self._reset_visuals()
        self._preload()
        self.update()
        if self._photos:
            self.indexChanged.emit(0)

    def set_archive_folders(self, folders: list[dict]) -> None:
        """主窗口在配置变化后同步归档文件夹列表进来（最多三个）。"""
        self._archive_folders = list(folders)[:3]

    @property
    def current_index(self) -> int:
        return self._index

    def current_path(self) -> str | None:
        if 0 <= self._index < len(self._photos):
            return self._photos[self._index]
        return None

    def photo_count(self) -> int:
        return len(self._photos)

    def go_next(self) -> None:
        if self._dragging or not self._photos:
            return
        self._interrupt_animation()
        if self._index < len(self._photos) - 1:
            self._animate_to(-self.height(), step=1)

    def go_prev(self) -> None:
        if self._dragging or not self._photos:
            return
        self._interrupt_animation()
        if self._index > 0:
            self._animate_to(self.height(), step=-1)

    def remove_at(self, index: int, direction: int) -> None:
        """文件操作成功后调用：照片朝操作方向飞出（-1 左 / +1 右），露出下一张。"""
        if not 0 <= index < len(self._photos):
            self._reset_visuals()
            return
        self._interrupt_animation()
        self._remove_index = index
        if self._rail > 0.0:
            self._animate_rail(0.0, duration=REMOVE_DURATION)  # 文件夹栏随飞出一并收起
        anim = QPropertyAnimation(self, b"offsetX", self)
        anim.setDuration(REMOVE_DURATION)
        anim.setStartValue(self._offset_x)
        anim.setEndValue(direction * self.width() * 1.2)
        anim.setEasingCurve(QEasingCurve.Type.InCubic)
        self._x_anim_kind = "remove"
        anim.finished.connect(self._on_x_anim_finished)
        self._anim_x = anim
        anim.start()

    def cancel_horizontal(self) -> None:
        """归档/删除被取消或失败：卡片展开回全屏、文件夹栏收回、照片弹回原位。"""
        self._mode = ""
        self._rail_visible = False
        self._animate_card(0.0)
        self._animate_rail(0.0)
        if self._offset_x != 0.0:
            anim = QPropertyAnimation(self, b"offsetX", self)
            anim.setDuration(ANIMATION_DURATION)
            anim.setStartValue(self._offset_x)
            anim.setEndValue(0.0)
            anim.setEasingCurve(QEasingCurve.Type.OutCubic)
            self._x_anim_kind = "cancel"
            anim.finished.connect(self._on_x_anim_finished)
            self._anim_x = anim
            anim.start()

    def insert_at(self, index: int, path: str, select: bool = True) -> None:
        """撤销后把照片插回列表；select=True 时直接跳过去让用户看到它回来了。"""
        self._interrupt_animation()
        self._reset_visuals()
        index = max(0, min(len(self._photos), index))
        self._photos.insert(index, path)
        if select:
            self._index = index
        self._preload()
        self.update()
        if select:
            self.indexChanged.emit(self._index)

    def play_like_animation(self) -> None:
        """双击喜欢：弹出一颗爱心，放大后淡出。"""
        if self._heart_anim is not None and self._heart_anim.state() == QPropertyAnimation.State.Running:
            self._heart_anim.stop()
        anim = QPropertyAnimation(self, b"heart", self)
        anim.setDuration(HEART_DURATION)
        anim.setStartValue(0.0)
        anim.setEndValue(1.0)
        self._heart_anim = anim
        anim.start()

    # ---------- Qt 属性（供 QPropertyAnimation 驱动） ----------

    def _get_offset(self) -> float:
        return self._offset

    def _set_offset(self, value: float) -> None:
        if value == self._offset:  # 值没变就不重绘，避免无谓的一整帧开销
            return
        self._offset = value
        self.update()

    offset = Property(float, _get_offset, _set_offset)

    def _get_offset_x(self) -> float:
        return self._offset_x

    def _set_offset_x(self, value: float) -> None:
        if value == self._offset_x:
            return
        self._offset_x = value
        self.update()

    offsetX = Property(float, _get_offset_x, _set_offset_x)

    def _get_heart(self) -> float:
        return self._heart

    def _set_heart(self, value: float) -> None:
        self._heart = value
        self.update()

    heart = Property(float, _get_heart, _set_heart)

    def _get_card(self) -> float:
        return self._card

    def _set_card(self, value: float) -> None:
        if value == self._card:
            return
        self._card = value
        self.update()

    card = Property(float, _get_card, _set_card)

    def _get_rail(self) -> float:
        return self._rail

    def _set_rail(self, value: float) -> None:
        if value == self._rail:
            return
        self._rail = value
        self.update()

    rail = Property(float, _get_rail, _set_rail)

    def _get_card_dock_y(self) -> float:
        return self._card_dock_y

    def _set_card_dock_y(self, value: float) -> None:
        if value == self._card_dock_y:
            return
        self._card_dock_y = value
        self.update()

    cardDockY = Property(float, _get_card_dock_y, _set_card_dock_y)

    def _get_rail_pop(self) -> float:
        return self._rail_pop

    def _set_rail_pop(self, value: float) -> None:
        if value == self._rail_pop:
            return
        self._rail_pop = value
        self.update()

    railPop = Property(float, _get_rail_pop, _set_rail_pop)

    # ---------- 鼠标手势 ----------

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() != Qt.MouseButton.LeftButton:
            super().mousePressEvent(event)
            return
        if not self._photos:
            return
        self._interrupt_animation()
        self._reset_visuals()
        self._dragging = True
        self._axis = ""
        self._long_pressed = False
        self._mode = ""
        self._rail_index = 0
        self._rail_exited = False
        self._peak_left = 0.0
        self._peak_right = 0.0
        self._press_x = event.position().x()
        self._press_y = event.position().y()
        self._press_offset = self._offset
        self._moves = [(time.monotonic(), self._press_y)]
        self._long_timer.start(LONG_PRESS_MS)  # 按住不动 0.3 秒就「拿起」

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if not self._dragging:
            return
        pos = event.position()
        dx = pos.x() - self._press_x
        dy = pos.y() - self._press_y

        if self._long_pressed:
            self._handle_picked_move(dx, dy, pos.y())
            return

        # 普通手势：先判断横滑还是竖滑，锁定后不再变
        if self._axis == "":
            if abs(dx) + abs(dy) < AXIS_LOCK_DISTANCE:
                return
            self._axis = "h" if abs(dx) > abs(dy) else "v"
            self._long_timer.stop()  # 已经开始拖动，不再进入长按态
        if self._axis == "h":
            self._mode = "archive" if dx < 0 else "delete"
            self._set_offset_x(dx)
            self._peak_left = min(self._peak_left, dx)
            self._peak_right = max(self._peak_right, dx)
        else:
            total = self._press_offset + dy
            # 到头时加阻尼，拖得动但明显变「涩」
            at_first = self._index == 0 and total > 0
            at_last = self._index == len(self._photos) - 1 and total < 0
            if at_first or at_last:
                total *= EDGE_RESISTANCE
            self._set_offset(total)
            now = time.monotonic()
            self._moves.append((now, pos.y()))
            self._moves = [(t, yy) for t, yy in self._moves if now - t <= 0.1]

    def _handle_picked_move(self, dx: float, dy: float, y: float) -> None:
        """「拿起」状态下的移动：左 → 归档选择，右 → 删除；上下只在归档选择态里跟手选文件夹，其余无效。"""
        self._peak_left = min(self._peak_left, dx)
        self._peak_right = max(self._peak_right, dx)

        if self._rail_visible:
            # 跟手：卡片垂直位置 1:1 跟随鼠标（从进入吸附点出发），不再离散跳格。
            # 之前「鼠标移 46px 就跳一格」而槽位实际相隔 96px，卡片跑得比手快一倍，
            # 加上每跳一格都触发一段结尾减速的动画，快速滑动时反复打断，就成了「卡卡」。
            self._dock_y_anim.stop()  # 进入态的吸附动画若还没结束，立即接管为跟手
            count = len(self._archive_folders)
            if count:
                target = self._rail_base_dock + (y - self._rail_anchor_y)
                first = self._slot_dock_y(0)
                last = self._slot_dock_y(count - 1)
                lo, hi = min(first, last), max(first, last)
                if target < lo:       # 首尾槽位外加阻尼，拖得动但明显变「涩」
                    target = lo + (target - lo) * RAIL_EDGE_RESISTANCE
                elif target > hi:
                    target = hi + (target - hi) * RAIL_EDGE_RESISTANCE
                if target != self._card_dock_y:
                    self._card_dock_y = target
                    self.update()
                # 实时高亮离卡片最近的槽位；变化时给「咔哒」反馈（音效 + 弹跳）
                new_index = self._nearest_rail_index(target)
                if new_index != self._rail_index:
                    self._rail_index = new_index
                    self._on_rail_switch()
            # 水平：锁定在进入点，卡片不随手指左右抖（上下滑动选文件夹时不会误退）
            self._set_offset_x(self._rail_enter_dx)
            # 手指明确向右越过进入点右侧阈值 = 退出归档态，回到「拿起」（取消模式）；继续右滑可进删除态
            if dx - self._rail_enter_dx >= RAIL_EXIT_DISTANCE:
                self._rail_exited = True
                self._exit_rail()
                # 不 return，落到下方继续判断是否进入删除态（先取消、再删除）
            else:
                return

        if self._mode == "delete":
            # 删除态：卡片跟手；左拖回阈值内则退回拿起态
            if dx < self._delete_threshold():
                self._mode = ""
            self._set_offset_x(min(dx, self.width() * 0.6))
            return

        if dx <= -ARCHIVE_ENTER_DISTANCE and not self._rail_exited:
            if self._archive_folders:
                self._enter_rail(y, dx)
            else:
                # 一个文件夹都没配：松手时交给主窗口走「默认文件夹」流程
                self._mode = "archive"
                self._set_offset_x(dx)
            return
        if dx >= self._delete_threshold():
            self._mode = "delete"
            self._set_offset_x(dx)
            return

        # 中间地带：卡片只在水平方向跟手，保持「拿着/取消」的手感。
        # 注意：拿起后上下移动一律无效——长按态只允许 左归档 / 右删除 / 原地松手取消，
        # 绝不能退回纵向浏览（否则模式切换瞬间会跳变、残留蓝色蒙层）。
        self._set_offset_x(dx)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        self._long_timer.stop()
        if not self._dragging:
            return
        self._dragging = False
        dx = event.position().x() - self._press_x

        if self._long_pressed:
            self._handle_picked_release(dx)
            return

        axis, self._axis = self._axis, ""
        if axis == "h":
            self._handle_horizontal_release()
        elif axis == "v":
            self._handle_vertical_release()

    def _handle_horizontal_release(self) -> None:
        """快速横滑松手：过阈值就执行；但从最远点反向拖回一大段 = 改变主意，取消。"""
        threshold = self.width() * H_SWITCH_RATIO
        path = self.current_path()
        pulled_back_left = self._offset_x - self._peak_left    # 向左滑后向右回拉的距离
        pulled_back_right = self._peak_right - self._offset_x  # 向右滑后向左回拉的距离
        if (self._offset_x <= -threshold and path
                and pulled_back_left < REVERSE_CANCEL_DISTANCE):
            self.archiveQuickRequested.emit(self._index, path)
        elif (self._offset_x >= threshold and path
                and pulled_back_right < REVERSE_CANCEL_DISTANCE):
            self.deleteRequested.emit(self._index, path)
        else:
            self.cancel_horizontal()

    def _handle_picked_release(self, dx: float) -> None:
        """「拿起」后松手：归档选择态选文件夹、右拖删除、其余一律取消。"""
        path = self.current_path()
        if not path:
            self.cancel_horizontal()
            return
        if self._rail_visible:
            folder = self._archive_folders[self._rail_index]
            self.archiveRequested.emit(self._index, path, folder["path"], folder["name"])
            return
        if (self._mode == "archive" and dx <= -ARCHIVE_ENTER_DISTANCE
                and dx - self._peak_left < REVERSE_CANCEL_DISTANCE):
            self.archiveQuickRequested.emit(self._index, path)
            return
        if (self._mode == "delete" and dx >= self._delete_threshold()
                and self._peak_right - dx < REVERSE_CANCEL_DISTANCE):
            self.deleteRequested.emit(self._index, path)
            return
        self.cancel_horizontal()  # 原地松手 = 取消

    def _handle_vertical_release(self) -> None:
        velocity = self._velocity()
        threshold = self.height() * SWITCH_DISTANCE_RATIO
        last = len(self._photos) - 1
        if (self._offset < -threshold or velocity < -SWITCH_VELOCITY) and self._index < last:
            self._animate_to(-self.height(), step=1)
        elif (self._offset > threshold or velocity > SWITCH_VELOCITY) and self._index > 0:
            self._animate_to(self.height(), step=-1)
        else:
            self._animate_to(0.0, step=0)

    def _on_long_press(self) -> None:
        """按住 0.3 秒且还没开始拖动：卡片缩小蒙蓝，表示「已拿起」。"""
        if not self._dragging or self._axis:
            return
        self._long_pressed = True
        self._animate_card(1.0)

    def _delete_threshold(self) -> float:
        """「拿起」后右拖确认删除的距离：窗口宽度的 28%（故意大，划清与取消的界限）。"""
        return self.width() * DELETE_ENTER_RATIO

    def _h_progress(self) -> float:
        """横向拖动进度 0→1：驱动边缘色区展开和卡片染色。

        拿起后向右（删除）用大阈值做分母，其余情况（快速横滑）用小距离做分母，
        这样颜色总是「拖到位时刚好满格」，反馈和触发点对齐。
        """
        if self._offset_x > 0 and self._long_pressed:
            limit = self._delete_threshold()
        else:
            limit = self.width() * ZONE_FULL_DISTANCE
        return min(1.0, abs(self._offset_x) / max(1.0, limit))

    def _enter_rail(self, y: float, dx: float) -> None:
        """向左拖过阈值：左侧滑出文件夹栏，默认选中第一个。

        卡片水平位置锁定在进入点（进入归档态后不再左右跟手，视觉稳定，
        上下滑动选文件夹时不会因手指水平抖动而误退），
        垂直方向先平滑吸附到第一个槽位（默认选它），之后进入「跟手」模式。
        """
        self._rail_enter_dx = dx
        self._set_offset_x(dx)
        self._mode = "archive"
        self._rail_visible = True
        self._rail_index = 0
        self._rail_anchor_y = y
        self._rail_base_dock = self._slot_dock_y(0)  # 跟手基准 = 吸附点（第一个槽位）
        self._animate_rail(1.0)
        self._animate_dock_y(self._slot_dock_y(0))
        self._play_rail_sound()  # 进入归档态给一声反馈，明确「已经选好了第一个」

    def _exit_rail(self) -> None:
        """归档选择态里向右拖回：收起文件夹栏、卡片平滑回到居中，回到「拿起」状态。"""
        self._rail_visible = False
        self._mode = ""
        if self._rail_pop_anim is not None:
            self._rail_pop_anim.stop()
        self._rail_pop = 0.0
        self._animate_rail(0.0)
        self._animate_dock_y(0.0)

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:
        if event.button() != Qt.MouseButton.LeftButton:
            super().mouseDoubleClickEvent(event)
            return
        if not self._photos:
            return
        path = self.current_path()
        if path:
            self.play_like_animation()
            self.likeRequested.emit(self._index, path)

    # ---------- 键盘 ----------

    def keyPressEvent(self, event) -> None:
        key = event.key()
        if key in (Qt.Key.Key_Down, Qt.Key.Key_J, Qt.Key.Key_Space):
            self.go_next()
        elif key in (Qt.Key.Key_Up, Qt.Key.Key_K):
            self.go_prev()
        else:
            super().keyPressEvent(event)

    # ---------- 鼠标滚轮 ----------

    def wheelEvent(self, event: QWheelEvent) -> None:
        """滚轮切换：向下滚 = 下一张，向上滚 = 上一张。

        节奏参考抖音网页版：动画播放期间忽略滚动，避免滚一下就连切好几张；
        触控板的连续小步滚动则先累积，达到阈值才触发一次切换。
        """
        if self._dragging or not self._photos:
            return
        if self._anim is not None and self._anim.state() == QPropertyAnimation.State.Running:
            self._wheel_accum = 0.0
            return
        now = time.monotonic()
        if now - self._wheel_last > WHEEL_IDLE_RESET:
            self._wheel_accum = 0.0
        self._wheel_last = now
        self._wheel_accum += event.angleDelta().y()
        if self._wheel_accum <= -WHEEL_SWITCH_THRESHOLD:
            self._wheel_accum = 0.0
            self.go_next()
        elif self._wheel_accum >= WHEEL_SWITCH_THRESHOLD:
            self._wheel_accum = 0.0
            self.go_prev()

    # ---------- 绘制 ----------

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.fillRect(self.rect(), BG_COLOR)
        if not self._photos:
            self._draw_empty(painter)
            painter.end()
            return

        horizontal_active = (
            self._offset_x != 0.0 or self._card > 0.001 or self._rail > 0.001
        )
        if not horizontal_active:
            # 纵向浏览：拖动时相邻照片从边缘滑入（阶段一的原版手感）
            h = self.height()
            self._draw_photo(painter, self._index, self._offset)
            if self._offset > 0:
                self._draw_photo(painter, self._index - 1, self._offset - h)
            elif self._offset < 0:
                self._draw_photo(painter, self._index + 1, self._offset + h)
        else:
            # 横向手势：照片是一叠卡片。下一张垫在下面，当前卡片在最上面跟手移动
            self._draw_photo(painter, self._index + 1, 0.0)
            if self._rail > 0.001:
                # 文件夹栏展开时压暗垫底的照片，让栏和卡片更醒目
                painter.fillRect(self.rect(), QColor(0, 0, 0, int(110 * self._rail)))
            self._draw_current_card(painter)
            if self._rail <= 0.001:
                # 色区画在卡片之上：拖向哪边，哪边的屏幕边缘就亮起颜色
                self._draw_edge_zone(painter)
            if self._rail > 0.001:
                self._draw_rail(painter)

        self._draw_vignette(painter)  # 上下边缘轻微压暗，像电影画幅，也让文字更清晰
        self._draw_hint(painter)  # 提示条永远画在最上层，不被任何内容遮挡
        if self._heart > 0.0:
            self._draw_heart(painter)
        painter.end()

    def _draw_empty(self, painter: QPainter) -> None:
        """没有照片时的空状态：图标 + 主副标题，比一行光秃秃的文字友好。"""
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        cx, cy = self.width() / 2, self.height() / 2

        icon_rect = QRectF(cx - 66, cy - 140, 132, 132)
        self._draw_stack_mark(painter, icon_rect, QColor(120, 120, 120))

        font = QFont(painter.font())
        font.setPointSize(15)
        font.setBold(True)
        painter.setFont(font)
        painter.setPen(QColor(230, 230, 230))
        painter.drawText(
            QRectF(0, cy - 18, self.width(), 36),
            int(Qt.AlignmentFlag.AlignCenter),
            "还没有照片",
        )

        font.setPointSize(10)
        font.setBold(False)
        painter.setFont(font)
        painter.setPen(QColor(128, 128, 128))
        painter.drawText(
            QRectF(0, cy + 24, self.width(), 60),
            int(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop),
            "菜单 文件 → 选择照片目录\n选一个装满照片的文件夹开始整理",
        )

    def _draw_vignette(self, painter: QPainter) -> None:
        """上下边缘的渐变暗角：照片铺满窗口时与菜单栏、状态栏过渡更自然。"""
        painter.save()
        painter.setPen(Qt.PenStyle.NoPen)
        top_h = 84
        top = QLinearGradient(0, 0, 0, top_h)
        top.setColorAt(0.0, QColor(0, 0, 0, 85))
        top.setColorAt(1.0, QColor(0, 0, 0, 0))
        painter.setBrush(QBrush(top))
        painter.drawRect(QRectF(0, 0, self.width(), top_h))

        bottom_h = 110
        bottom = QLinearGradient(0, self.height() - bottom_h, 0, self.height())
        bottom.setColorAt(0.0, QColor(0, 0, 0, 0))
        bottom.setColorAt(1.0, QColor(0, 0, 0, 70))
        painter.setBrush(QBrush(bottom))
        painter.drawRect(QRectF(0, self.height() - bottom_h, self.width(), bottom_h))
        painter.restore()

    def _draw_photo(self, painter: QPainter, index: int, y_offset: float, x_offset: float = 0.0) -> None:
        """按窗口大小适配绘制第 index 张照片（带偏移）。"""
        if not 0 <= index < len(self._photos):
            return
        path = self._photos[index]
        image = self._cache.request(path)
        if image is None:  # 后台还在解码，先画占位
            painter.setPen(QColor(140, 140, 140))
            painter.drawText(
                self.rect().translated(int(x_offset), int(y_offset)),
                Qt.AlignmentFlag.AlignCenter,
                "加载中…",
            )
            return
        pixmap, _ = self._cached_pixmaps(path, image)
        size = pixmap.deviceIndependentSize()
        x = (self.width() - size.width()) / 2 + x_offset
        y = (self.height() - size.height()) / 2 + y_offset
        painter.drawPixmap(int(round(x)), int(round(y)), pixmap)

    def _cached_pixmaps(self, path: str, image: QImage) -> tuple[QPixmap, QPixmap]:
        """返回（全屏尺寸、卡片尺寸）两张已缩放好的图，按窗口尺寸缓存。

        以前每次重绘都要从 1600px 原图重新拷贝 + 平滑缩放，一帧要分配十几 MB；
        在归档栏里快速上下滑动（每次鼠标移动 + 每帧动画都会重绘）就会周期性掉帧，
        表现就是「时有时无的卡顿」。缩放结果只跟照片和窗口尺寸有关，缓存起来即可。
        """
        key = (path, self.width(), self.height())
        cached = self._paint_cache.get(key)
        if cached is not None:
            return cached
        full = QPixmap.fromImage(image).scaled(
            self.size(),
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        dock = full.scaled(
            int(full.width() * 0.92),
            int(full.height() * 0.92),
            Qt.AspectRatioMode.IgnoreAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        cached = (full, dock)
        if len(self._paint_cache) >= PAINT_CACHE_LIMIT:
            self._paint_cache.pop(next(iter(self._paint_cache)))  # 丢掉最早的一张
        self._paint_cache[key] = cached
        return cached

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._paint_cache.clear()  # 尺寸变了，之前缩放的结果全部作废

    def _draw_current_card(self, painter: QPainter) -> None:
        """绘制当前照片卡片：全屏 ↔ 拿起缩小 ↔ 停靠到文件夹栏右侧，平滑过渡。"""
        path = self.current_path()
        if not path:
            return
        image = self._cache.request(path)
        if image is None:
            painter.setPen(QColor(140, 140, 140))
            painter.drawText(
                self.rect().translated(int(self._offset_x), 0),
                Qt.AlignmentFlag.AlignCenter,
                "加载中…",
            )
            return
        pixmap, dock_pixmap = self._cached_pixmaps(path, image)
        full = self._fit_rect(pixmap.deviceIndependentSize(), QRectF(self.rect()))
        dock = self._fit_rect(dock_pixmap.deviceIndependentSize(), QRectF(self.rect()))
        if self._card_dock_y != 0.0:
            dock.translate(0, self._card_dock_y)
            if dock.top() < 12:  # 钳在屏幕内
                dock.moveTop(12)
            if dock.bottom() > self.height() - 12:
                dock.moveBottom(self.height() - 12)
        rect = self._lerp_rect(full, dock, self._card)
        rect.translate(self._offset_x, 0.0)

        if self._card > 0.01:
            # 柔和投影：由外到内叠三层半透明圆角矩形，模拟真实的悬浮阴影
            painter.setPen(Qt.PenStyle.NoPen)
            for spread, alpha in ((22, 34), (14, 42), (7, 52)):
                shadow = rect.adjusted(-spread, -spread + 9, spread, spread + 16)
                painter.setBrush(QColor(0, 0, 0, int(alpha * self._card)))
                painter.drawRoundedRect(shadow, 30, 30)

        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        radius = 18.0 * self._card  # 卡片越小圆角越明显，展开成全屏时回归直角
        clip = QPainterPath()
        clip.addRoundedRect(rect, radius, radius)
        if radius > 0.5:
            painter.setClipPath(clip)
        if self._card >= 0.999:
            # 已经完全停靠：直接贴缓存好的卡片尺寸图，避免每帧把大图重采样一遍
            size = dock_pixmap.deviceIndependentSize()
            painter.drawPixmap(
                int(round(rect.x())), int(round(rect.y())),
                int(round(size.width())), int(round(size.height())),
                dock_pixmap,
            )
        else:
            painter.drawPixmap(rect.toRect(), pixmap)
        painter.restore()

        tint = self._tint_color()
        if tint is not None:
            painter.save()
            if radius > 0.5:
                painter.setClipPath(clip)  # 蒙层也裁成圆角，别露出方角
            painter.fillRect(rect, tint)
            painter.restore()

        if self._card > 0.05:
            # 卡片描边：拿起时淡白实线；进入删除态换成虚线，形状即「待删除」信号
            painter.save()
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            if self._mode == "delete":
                # 删除态用白虚线框：红底上红色描边几乎看不见，形状信号交给白色
                pen = QPen(QColor(255, 255, 255, 220), 2)
                pen.setStyle(Qt.PenStyle.DashLine)
                painter.setPen(pen)
            else:
                painter.setPen(QPen(QColor(255, 255, 255, int(30 * self._card)), 1))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(
                rect.adjusted(0.5, 0.5, -0.5, -0.5), radius, radius
            )
            painter.restore()

    def _draw_edge_zone(self, painter: QPainter) -> None:
        """拖动方向的边缘区：向左拖左缘泛蓝（归档），向右拖右缘泛红（删除）。

        颜色只在手势进行中出现，且贴着屏幕边缘、向中间淡出，
        平时浏览时界面仍然是纯黑白的。
        """
        if self._offset_x == 0.0:
            return
        progress = self._h_progress()
        zone_w = self.width() * ZONE_MAX_RATIO * progress
        painter.save()
        painter.setPen(Qt.PenStyle.NoPen)
        if self._offset_x < 0:
            rect = QRectF(0, 0, zone_w, self.height())
            grad = QLinearGradient(rect.topLeft(), rect.topRight())
            grad.setColorAt(0.0, _alpha(ARCHIVE_BLUE, int(40 + 110 * progress)))
            grad.setColorAt(1.0, _alpha(ARCHIVE_BLUE, 0))
            painter.setBrush(QBrush(grad))
            painter.drawRect(rect)
            # 一条竖直细线，暗示「这里是收纳方向」
            painter.setPen(QPen(QColor(255, 255, 255, int(60 + 90 * progress)), 1))
            painter.drawLine(QPointF(zone_w - 0.5, 40), QPointF(zone_w - 0.5, self.height() - 40))
        else:
            rect = QRectF(self.width() - zone_w, 0, zone_w, self.height())
            grad = QLinearGradient(rect.topLeft(), rect.topRight())
            grad.setColorAt(0.0, _alpha(DELETE_RED, 0))
            grad.setColorAt(1.0, _alpha(DELETE_RED, int(50 + 150 * progress)))
            painter.setBrush(QBrush(grad))
            painter.drawRect(rect)
            # 虚线分隔，删除侧的语气更「警告」
            pen = QPen(QColor(255, 255, 255, int(70 + 110 * progress)), 1)
            pen.setStyle(Qt.PenStyle.DashLine)
            painter.setPen(pen)
            painter.drawLine(
                QPointF(self.width() - zone_w + 0.5, 40),
                QPointF(self.width() - zone_w + 0.5, self.height() - 40),
            )

        # 区宽足够时画一个图标：左边文件夹，右边叉号
        if progress > 0.35:
            icon_alpha = int(120 + 130 * progress)
            center = rect.center()
            if self._offset_x < 0:
                icon_rect = QRectF(center.x() - 17, center.y() - 15, 34, 30)
                self._draw_folder_icon(painter, icon_rect, QColor(255, 255, 255, icon_alpha))
            else:
                pen = QPen(QColor(255, 255, 255, icon_alpha), 8)
                pen.setCapStyle(Qt.PenCapStyle.RoundCap)
                painter.setPen(pen)
                size = 26
                painter.drawLine(QPointF(center.x() - size, center.y() - size),
                                 QPointF(center.x() + size, center.y() + size))
                painter.drawLine(QPointF(center.x() - size, center.y() + size),
                                 QPointF(center.x() + size, center.y() - size))
        painter.restore()

    def _draw_rail(self, painter: QPainter) -> None:
        """左侧文件夹栏：选中的槽位反白（白底黑字），其余虚线细边 + 灰字。"""
        painter.save()
        painter.setOpacity(self._rail)
        slide = -(1.0 - self._rail) * (RAIL_WIDTH + RAIL_MARGIN)
        count = len(self._archive_folders)
        for i, folder in enumerate(self._archive_folders):
            cy = self._slot_center_y(i, count)
            rect = QRectF(RAIL_MARGIN + slide, cy - RAIL_SLOT_HEIGHT / 2,
                          RAIL_WIDTH, RAIL_SLOT_HEIGHT)
            selected = i == self._rail_index
            if selected and self._rail_pop > 0.0:
                # 切换瞬间「弹一下」：以中心为锚点放大 5%，再回弹（配合音效模拟触觉）
                scale = 1.0 + 0.05 * self._rail_pop
                center = rect.center()
                rect = QRectF(center.x() - rect.width() * scale / 2,
                              center.y() - rect.height() * scale / 2,
                              rect.width() * scale, rect.height() * scale)
            # 选中：纯白实底，像一张被抽出来的卡片
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(255, 255, 255) if selected else QColor(0, 0, 0, 90))
            painter.drawRoundedRect(rect, 10, 10)
            # 未选中：虚线细边，和图标语言统一
            if not selected:
                pen = QPen(LINE, 1)
                pen.setStyle(Qt.PenStyle.DashLine)
                painter.setPen(pen)
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawRoundedRect(rect.adjusted(0.5, 0.5, -0.5, -0.5), 10, 10)
                painter.setPen(Qt.PenStyle.NoPen)
            icon_rect = QRectF(rect.left() + 12, rect.top() + 23, 34, 30)
            self._draw_folder_icon(
                painter, icon_rect,
                QColor(10, 10, 10) if selected else QColor(255, 255, 255),
            )
            painter.setPen(QColor(10, 10, 10) if selected else QColor(205, 205, 205))
            font = QFont(painter.font())
            font.setPointSize(9)
            font.setBold(selected)
            painter.setFont(font)
            text_rect = QRectF(icon_rect.right() + 8, rect.top(),
                               rect.width() - 62, rect.height())
            name = painter.fontMetrics().elidedText(
                folder.get("name", ""), Qt.TextElideMode.ElideRight, int(text_rect.width()))
            painter.drawText(text_rect,
                             int(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft), name)
        painter.restore()

    @staticmethod
    def _draw_stack_mark(painter: QPainter, rect: QRectF, color: QColor) -> None:
        """空状态用的「三张卡片」标记，和 app 图标同一套语言（等大三卡 + 细虚线）。"""
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.translate(rect.center())

        card_w, card_h = rect.width() * 0.46, rect.height() * 0.60

        def card(offset_x: float, angle: float, alpha: int) -> None:
            painter.save()
            painter.translate(offset_x, 0)
            painter.rotate(angle)
            pen = QPen(QColor(color.red(), color.green(), color.blue(), alpha), 2.0)
            pen.setDashPattern([5.5, 4.2])
            painter.setPen(pen)
            painter.setBrush(INK)  # 实心底色挡住背后卡片的线，三层叠放才不糊
            painter.drawRoundedRect(
                QRectF(-card_w / 2, -card_h / 2, card_w, card_h), 8, 8
            )
            painter.restore()

        card(-rect.width() * 0.17, -14, 110)
        card(0, -4, 165)
        card(rect.width() * 0.15, 9, 255)
        painter.restore()

    @staticmethod
    def _draw_folder_icon(painter: QPainter, rect: QRectF, color: QColor) -> None:
        """画一个极简文件夹图标：底部圆角矩形 + 左上角标签。"""
        painter.save()
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(color)
        body = QRectF(rect.left(), rect.top() + rect.height() * 0.22,
                      rect.width(), rect.height() * 0.78)
        painter.drawRoundedRect(body, 4, 4)
        tab = QRectF(rect.left() + 3, rect.top(), rect.width() * 0.45, rect.height() * 0.36)
        painter.drawRoundedRect(tab, 3, 3)
        painter.restore()

    def _draw_hint(self, painter: QPainter) -> None:
        """顶部一行小字，告诉用户松手会发生什么（参考微信语音的提示方式）。

        黑白极简：深色实心胶囊 + 细描边。归档用实线，删除用虚线——
        形状本身就能区分两种操作，不依赖颜色。
        """
        text, dashed = "", False
        if self._rail_visible and self._archive_folders:
            name = self._archive_folders[self._rail_index].get("name", "")
            text = f"松手归档到「{name}」 · 向右拖回取消"
        elif self._mode == "delete":
            text, dashed = "松手删除", True
        elif self._mode == "archive":
            text = "松手归档"
        elif (self._long_pressed and self._offset_x > self._delete_threshold() * 0.5):
            # 向右拖过删除阈值的一半：提前预告「再拖一点就会删除」，划清与取消的界限
            text, dashed = "继续向右拖 = 删除 · 现在松手 = 取消", True
        elif self._long_pressed:
            text = "← 归档　·　删除 →　·　松手取消"
        if not text:
            return
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        font = QFont(painter.font())
        font.setPointSize(10)
        painter.setFont(font)
        width = painter.fontMetrics().horizontalAdvance(text) + 44
        chip = QRectF((self.width() - width) / 2, 20, width, 38)
        # 一层极淡的投影，让胶囊从照片上浮起来，但不抢戏
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(0, 0, 0, 60))
        painter.drawRoundedRect(chip.translated(0, 4), 19, 19)
        painter.setBrush(QColor(8, 8, 8, 235))
        painter.drawRoundedRect(chip, 19, 19)
        pen = QPen(QColor(255, 255, 255, 110 if not dashed else 90), 1)
        if dashed:
            pen.setStyle(Qt.PenStyle.DashLine)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRoundedRect(chip.adjusted(0.5, 0.5, -0.5, -0.5), 19, 19)
        painter.setPen(QColor(240, 240, 240))
        painter.drawText(chip, int(Qt.AlignmentFlag.AlignCenter), text)
        painter.restore()

    def _draw_heart(self, painter: QPainter) -> None:
        """双击喜欢：居中的白色爱心，先快速放大，再慢慢淡出（黑白主题不引入红色）。"""
        progress = self._heart
        alpha = 1.0 if progress < 0.55 else max(0.0, 1.0 - (progress - 0.55) / 0.45)
        scale = min(1.0, progress * 3.5) * 1.6
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.translate(self.width() / 2, self.height() / 2)
        painter.scale(scale, scale)
        painter.translate(-50, -45)
        painter.setBrush(QColor(255, 255, 255, int(240 * alpha)))
        painter.setPen(QPen(QColor(0, 0, 0, int(90 * alpha)), 2))
        painter.drawPath(self._heart_path())
        painter.restore()

    @staticmethod
    def _heart_path() -> QPainterPath:
        """100×90 盒子里的爱心形状（两条贝塞尔曲线拼出）。"""
        path = QPainterPath()
        path.moveTo(50, 88)
        path.cubicTo(10, 60, 0, 40, 0, 26)
        path.cubicTo(0, 8, 12, 0, 26, 0)
        path.cubicTo(36, 0, 46, 6, 50, 16)
        path.cubicTo(54, 6, 64, 0, 74, 0)
        path.cubicTo(88, 0, 100, 8, 100, 26)
        path.cubicTo(100, 40, 90, 60, 50, 88)
        path.closeSubpath()
        return path

    # ---------- 几何计算 ----------

    @staticmethod
    def _fit_rect(size: QSizeF, area: QRectF) -> QRectF:
        """把给定尺寸按比例放进 area，居中。"""
        if size.height() <= 0 or area.height() <= 0 or area.width() <= 0:
            return area
        ratio = size.width() / size.height()
        width, height = area.width(), area.height()
        if width / height > ratio:
            width = height * ratio
        else:
            height = width / ratio
        x = area.x() + (area.width() - width) / 2
        y = area.y() + (area.height() - height) / 2
        return QRectF(x, y, width, height)

    @staticmethod
    def _lerp_rect(a: QRectF, b: QRectF, t: float) -> QRectF:
        """两张矩形之间线性插值，t=0 是 a，t=1 是 b。"""
        return QRectF(
            a.x() + (b.x() - a.x()) * t,
            a.y() + (b.y() - a.y()) * t,
            a.width() + (b.width() - a.width()) * t,
            a.height() + (b.height() - a.height()) * t,
        )

    def _slot_center_y(self, index: int, count: int) -> float:
        """第 index 个文件夹槽位的垂直中心（整体居中排列）。"""
        total = (count - 1) * RAIL_SLOT_SPACING
        first = self.height() / 2 - total / 2
        return first + index * RAIL_SLOT_SPACING

    def _slot_dock_y(self, index: int) -> float:
        """卡片对齐到第 index 个槽位所需的垂直偏移（相对屏幕中心）。"""
        return self._slot_center_y(index, len(self._archive_folders)) - self.height() / 2

    def _tint_color(self) -> QColor | None:
        """卡片上的蒙层：向左归档蒙蓝，向右删除蒙红，深度随手势进度。

        长按拿起后（状态 2）归档侧仍然蒙白纱、归档栏保持黑白——
        彩色只服务于「方向」，不参与「选择了哪个文件夹」的信息表达。
        """
        progress = self._h_progress()
        if self._mode == "delete" or self._offset_x > 0:
            return _alpha(DELETE_RED, int(38 + 82 * progress))
        if self._long_pressed or self._mode == "archive":
            alpha = 60 if self._rail_visible else int(30 + 40 * progress)
            return QColor(255, 255, 255, alpha)
        if self._offset_x < 0:
            return _alpha(ARCHIVE_BLUE, int(26 + 54 * progress))
        return None

    # ---------- 内部 ----------

    def _velocity(self) -> float:
        """根据最近 0.1 秒的轨迹估算甩动速度（像素/秒）。"""
        if len(self._moves) < 2:
            return 0.0
        (t0, y0), (t1, y1) = self._moves[0], self._moves[-1]
        dt = t1 - t0
        return (y1 - y0) / dt if dt > 0 else 0.0

    def _animate_to(self, target: float, step: int) -> None:
        """把纵向 offset 动画到目标值；step 记录动画结束后索引该怎么变。"""
        anim = QPropertyAnimation(self, b"offset", self)
        anim.setDuration(ANIMATION_DURATION)
        anim.setStartValue(self._offset)
        anim.setEndValue(target)
        anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._pending_step = step
        anim.finished.connect(self._on_animation_finished)
        self._anim = anim
        anim.start()

    def _animate_card(self, target: float) -> None:
        if self._card_anim is not None:
            self._card_anim.stop()
        anim = QPropertyAnimation(self, b"card", self)
        anim.setDuration(CARD_ANIM_MS)
        anim.setStartValue(self._card)
        anim.setEndValue(target)
        anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._card_anim = anim
        anim.start()

    def _animate_rail(self, target: float, duration: int = CARD_ANIM_MS) -> None:
        if self._rail_anim is not None:
            self._rail_anim.stop()
        anim = QPropertyAnimation(self, b"rail", self)
        anim.setDuration(duration)
        anim.setStartValue(self._rail)
        anim.setEndValue(target)
        anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._rail_anim = anim
        anim.start()

    def _animate_dock_y(self, target: float) -> None:
        """把卡片垂直偏移平滑动画到 target（进入归档态吸附 / 退出归档态回中）。"""
        anim = self._dock_y_anim
        anim.stop()
        anim.setStartValue(self._card_dock_y)
        anim.setEndValue(target)
        anim.start()

    def _nearest_rail_index(self, dock_y: float) -> int:
        """离给定卡片垂直偏移最近的文件夹槽位（跟手时实时高亮最近的那个）。"""
        best, best_dist = 0, float("inf")
        for i in range(len(self._archive_folders)):
            d = abs(self._slot_dock_y(i) - dock_y)
            if d < best_dist:
                best, best_dist = i, d
        return best

    def _on_rail_switch(self) -> None:
        """切换选中的文件夹槽位：播一声「哒」，选中项轻微弹一下（模拟触觉咔哒）。"""
        self._play_rail_sound()
        if self._rail_pop_anim is not None:
            self._rail_pop_anim.stop()
        anim = QPropertyAnimation(self, b"railPop", self)
        anim.setDuration(RAIL_POP_MS)
        anim.setStartValue(1.0)
        anim.setEndValue(0.0)
        anim.setEasingCurve(QEasingCurve.Type.OutBack)  # 回弹，模拟「弹一下」
        self._rail_pop_anim = anim
        anim.start()

    def _play_rail_sound(self) -> None:
        """播放槽位切换的短促音效（首次播放时合成一个 wav 到临时目录）。"""
        if self._rail_sound is None:
            effect = QSoundEffect(self)
            effect.setSource(QUrl.fromLocalFile(str(self._rail_tick_wav())))
            effect.setVolume(RAIL_TICK_VOLUME)
            self._rail_sound = effect
        self._rail_sound.play()

    def _rail_tick_wav(self) -> Path:
        """合成一声短促低沉的「咚」（对标 iOS 底部上滑返回桌面的确认音），返回 wav 路径。

        纯低频厚重冲击：~2.5ms 内干脆起音，随后纯指数衰减、收尾干净无混响尾音，
        约 150ms 落定。不依赖外部音频文件，首次运行生成到系统临时目录；文件名带
        版本号，改音色时 bump `RAIL_TICK_VERSION` 即可让旧缓存自动失效。
        """
        target = Path(tempfile.gettempdir()) / f"slipstack_rail_tick_{RAIL_TICK_VERSION}.wav"
        if target.exists():
            return target
        rate = 44100
        n = int(rate * RAIL_TICK_MS / 1000)
        frames = bytearray()
        for i in range(n):
            t = i / rate
            attack = min(1.0, t / 0.0025)      # 起音干脆（约 2.5ms 冲到峰值）
            decay = math.exp(-t * 32.0)        # 纯指数衰减，150ms 内落定、无尾音
            env = attack * decay
            # 低频厚重「咚」：主体 130Hz + 95Hz 次低频增厚 + 少量 195/260Hz 泛音；
            # 全部落在低频段，无高频尖锐杂音，风格沉稳克制。
            sample = (0.55 * math.sin(2 * math.pi * 130.0 * t)
                      + 0.30 * math.sin(2 * math.pi * 95.0 * t)
                      + 0.10 * math.sin(2 * math.pi * 195.0 * t)
                      + 0.05 * math.sin(2 * math.pi * 260.0 * t))
            s = max(-1.0, min(1.0, env * sample))
            frames += struct.pack("<h", int(s * 32767))
        with wave.open(str(target), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(rate)
            w.writeframes(bytes(frames))
        return target

    def _on_animation_finished(self) -> None:
        self._apply_pending_step()
        self._preload()

    def _on_x_anim_finished(self) -> None:
        if self._x_anim_kind == "remove":
            self._finish_remove()
        self._x_anim_kind = ""

    def _finish_remove(self) -> None:
        """飞出动画结束：真正把照片移出列表。垫底的下一张已在全屏位置，无缝衔接。"""
        index, self._remove_index = self._remove_index, -1
        if 0 <= index < len(self._photos):
            self._photos.pop(index)
        self._reset_visuals()
        self._index = min(index, len(self._photos) - 1) if self._photos else 0
        self._preload()
        self.update()
        self.indexChanged.emit(self._index)  # 列表空了也发，主窗口据此提示「没有更多」

    def _reset_visuals(self) -> None:
        """把横滑、卡片、文件夹栏全部归零（新照片/新操作开始前调用）。"""
        self._offset_x = 0.0
        self._card = 0.0
        self._rail = 0.0
        self._card_dock_y = 0.0
        self._rail_base_dock = 0.0
        self._rail_pop = 0.0
        self._rail_visible = False
        self._mode = ""
        self._long_pressed = False
        if self._dock_y_anim is not None:
            self._dock_y_anim.stop()
        if self._rail_pop_anim is not None:
            self._rail_pop_anim.stop()

    def _interrupt_animation(self) -> None:
        """动画进行中被打断（手指按下/按键/新操作）：立即把这次动画落定。"""
        if self._anim is not None and self._anim.state() == QPropertyAnimation.State.Running:
            self._anim.stop()
            self._apply_pending_step()
        if self._card_anim is not None:
            self._card_anim.stop()
        if self._rail_anim is not None:
            self._rail_anim.stop()
        if self._dock_y_anim is not None:
            self._dock_y_anim.stop()
        if self._anim_x is not None and self._anim_x.state() == QPropertyAnimation.State.Running:
            kind = self._x_anim_kind
            self._anim_x.stop()  # stop() 不发 finished 信号，所以手动收尾
            self._x_anim_kind = ""
            if kind == "remove":
                self._finish_remove()

    def _apply_pending_step(self) -> None:
        """纵向动画落定：更新索引并归零偏移，画面无缝接到新照片。"""
        if self._pending_step:
            self._index = max(0, min(len(self._photos) - 1, self._index + self._pending_step))
            self._pending_step = 0
            self.indexChanged.emit(self._index)
        self._set_offset(0.0)

    def _preload(self) -> None:
        """预解码当前位置前后的图片，保证滑动时图片已经在内存里。"""
        start = max(0, self._index - PRELOAD_BEHIND)
        end = min(len(self._photos), self._index + PRELOAD_AHEAD + 1)
        for i in range(start, end):
            self._cache.request(self._photos[i])

    def _on_image_ready(self, path: str, _image) -> None:
        if not self._photos:
            return
        nearby = range(max(0, self._index - 1), min(len(self._photos), self._index + 2))
        if any(self._photos[i] == path for i in nearby):
            self.update()
