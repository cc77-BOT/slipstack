"""主窗口：选择照片目录、扫描图片、承载手势视图，并编排归档/删除/喜欢/撤销。

职责划分：
- SwipeView 只管手势和画面，做完手势发信号；
- 本类拿到信号后调用 file_ops 执行真实的文件操作，
  成功后让视图播飞出动画并更新列表，失败则让视图把照片弹回原位；
- 每次操作压入撤销栈，Ctrl+Z（macOS 上是 Cmd+Z）时弹栈还原。
"""
from __future__ import annotations

import os
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QKeySequence
from PySide6.QtWidgets import QDialog, QFileDialog, QMainWindow, QMessageBox

from . import file_ops
from .config import APP_NAME, Config
from .settings_dialog import SettingsDialog
from .swipe_view import SwipeView

SUPPORTED_EXTS = {
    ".jpg", ".jpeg", ".png", ".webp", ".gif",
    ".bmp", ".tif", ".tiff", ".heic", ".heif",
}


def scan_photos(directory: str) -> list[str]:
    """递归扫描目录下所有支持的图片，按路径排序（忽略大小写）。"""
    result: list[str] = []
    for root, _dirs, files in os.walk(directory):  # os.walk 会跳过无权限的子目录
        for name in files:
            if Path(name).suffix.lower() in SUPPORTED_EXTS:
                result.append(os.path.join(root, name))
    return sorted(result, key=str.lower)


class MainWindow(QMainWindow):
    def __init__(self, config: Config) -> None:
        super().__init__()
        self._config = config
        self._photos: list[str] = []
        self._undo_stack: list[dict] = []  # 撤销栈：{"kind": ..., "op": FileOperation, ...}
        self.setWindowTitle(APP_NAME)
        self.resize(960, 720)

        self.view = SwipeView(self)
        self.setCentralWidget(self.view)
        self.view.indexChanged.connect(self._on_index_changed)
        self.view.archiveRequested.connect(self._on_archive)
        self.view.archiveQuickRequested.connect(self._on_archive_quick)
        self.view.deleteRequested.connect(self._on_delete)
        self.view.likeRequested.connect(self._on_like)
        # 首次启动自动建好「归档1 / 归档2 / 归档3」（只建一次）
        self._config.init_default_folders()
        self.view.set_archive_folders(self._config.archive_folders())

        self._build_menu()
        self.statusBar().showMessage(
            "上下滑 / 滚轮切换 · 长按后左拖选文件夹、右拖删除 · 快速左滑归默认 · 双击喜欢 · Ctrl+Z 撤销"
        )
        self._load_photos()

    # ---------- 菜单 ----------

    def _build_menu(self) -> None:
        menu_file = self.menuBar().addMenu("文件(&F)")
        action_open = menu_file.addAction("选择照片目录…")
        action_open.triggered.connect(self._choose_dir)
        menu_file.addSeparator()
        menu_file.addAction("退出", self.close)

        menu_edit = self.menuBar().addMenu("编辑(&E)")
        action_undo = menu_edit.addAction("撤销", self._undo)
        action_undo.setShortcut(QKeySequence.StandardKey.Undo)  # Win/Linux: Ctrl+Z，macOS: Cmd+Z

        menu_settings = self.menuBar().addMenu("设置(&S)")
        menu_settings.addAction("偏好设置…", self._open_settings)

    # ---------- 照片加载 ----------

    def _load_photos(self) -> None:
        dirs = self._config.get("source_dirs") or []
        if not dirs:
            self._choose_dir()
            return
        photos: list[str] = []
        for d in dirs:
            photos.extend(scan_photos(d))
        if not photos:
            QMessageBox.information(self, "没有找到照片", "所选目录里没有可显示的图片，请重新选择目录。")
            self._choose_dir()
            return
        self._photos = photos
        self.view.set_photos(photos)

    def _choose_dir(self) -> None:
        directory = QFileDialog.getExistingDirectory(self, "选择照片目录")
        if not directory:
            if not self._photos:
                self.statusBar().showMessage("尚未选择目录：菜单 文件 → 选择照片目录")
            return
        self._config.set("source_dirs", [directory])
        self._undo_stack.clear()  # 换了目录，旧目录的操作记录不再有意义
        self._load_photos()

    def _on_index_changed(self, index: int) -> None:
        total = len(self._photos)
        if not total:
            self.statusBar().showMessage("没有更多照片了 · 菜单 文件 → 选择照片目录")
            return
        name = Path(self._photos[index]).name
        self.statusBar().showMessage(f"{index + 1} / {total} · {name}")

    # ---------- 设置 ----------

    def _open_settings(self) -> None:
        """打开设置页；保存后立刻把新的归档文件夹同步给手势视图。"""
        dialog = SettingsDialog(self._config, self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.view.set_archive_folders(self._config.archive_folders())
            self._toast("设置已保存")

    # ---------- 左滑归档 ----------

    def _on_archive(self, index: int, path: str, dst_dir: str, folder_name: str) -> None:
        """长按后选好了文件夹，直接执行。"""
        self._do_archive(index, path, dst_dir, folder_name)

    def _on_archive_quick(self, index: int, path: str) -> None:
        """快速左滑：归档到默认文件夹；一个都没设就自动建一个。"""
        favorite = self._config.favorite_folder()
        created = False
        if favorite is None:
            favorite = self._config.ensure_default_folder()
            created = True
            self.view.set_archive_folders(self._config.archive_folders())
        self._do_archive(
            index, path, favorite["path"], favorite["name"],
            note="已自动创建默认文件夹并归档" if created else "",
        )

    def _do_archive(self, index: int, path: str, dst_dir: str, folder_name: str, note: str = "") -> None:
        """执行归档：先搬文件，成功再让照片飞出；失败则弹回原位。"""
        if not self._check_current(index, path):
            self.view.cancel_horizontal()
            return
        try:
            op = file_ops.move_file(path, dst_dir, kind="archive", folder_name=folder_name)
        except file_ops.FileOpError as exc:
            self._toast(f"归档失败：{exc}")
            self.view.cancel_horizontal()
            return
        self._photos.pop(index)
        self._undo_stack.append({"kind": "archive", "op": op, "list_index": index})
        self.view.remove_at(index, -1)
        prefix = f"{note}：" if note else "已归档到"
        self._toast(f"{prefix}「{folder_name}」 · Ctrl+Z 撤销")

    # ---------- 右滑删除 ----------

    def _on_delete(self, index: int, path: str) -> None:
        if not self._check_current(index, path):
            self.view.cancel_horizontal()
            return
        try:
            op = file_ops.trash_file(path)
        except file_ops.FileOpError as exc:
            self._toast(f"删除失败：{exc}")
            self.view.cancel_horizontal()
            return
        self._photos.pop(index)
        self._undo_stack.append({"kind": "delete", "op": op, "list_index": index})
        self.view.remove_at(index, +1)
        self._toast(f"已移入回收站 · Ctrl+Z 撤销")

    # ---------- 双击喜欢 ----------

    def _on_like(self, index: int, path: str) -> None:
        """按 double_click_mode 分两种行为：

        - "like"：只打标记（记入配置的 liked_paths），不移动文件；
        - "ask_folder"：打标记的同时询问是否移入默认文件夹。
        """
        favorite = self._config.favorite_folder()
        if self._config.get("double_click_mode") == "ask_folder" and favorite:
            self._config.mark_liked(path)
            box = QMessageBox(self)
            box.setWindowTitle("喜欢")
            box.setText(f"已标记喜欢。要把这张照片移入「{favorite['name']}」文件夹吗？")
            button_move = box.addButton("移入文件夹", QMessageBox.ButtonRole.AcceptRole)
            box.addButton("仅保留标记", QMessageBox.ButtonRole.RejectRole)
            box.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
            # 非模态弹出，不阻塞滑动浏览；按钮点完后在 _like_dialog_done 里收尾
            box.finished.connect(
                lambda _result, b=box, bm=button_move, i=index, p=path, f=favorite:
                self._like_dialog_done(b, bm, i, p, f)
            )
            box.open()
            return
        self._config.mark_liked(path)
        self._undo_stack.append({"kind": "like_mark", "path": path})
        self._toast("已标记喜欢 · Ctrl+Z 撤销")

    def _like_dialog_done(self, box: QMessageBox, button_move, index: int, path: str, favorite: dict) -> None:
        # 对话框关闭后把焦点还给照片视图，否则 Ctrl+Z 等快捷键会失灵
        self.activateWindow()
        self.view.setFocus()
        if box.clickedButton() is button_move and self._check_current(index, path):
            self._like_move(index, path, favorite)
        else:
            self._undo_stack.append({"kind": "like_mark", "path": path})
            self._toast("已标记喜欢 · Ctrl+Z 撤销")

    def _like_move(self, index: int, path: str, favorite: dict) -> None:
        try:
            op = file_ops.move_file(path, favorite["path"], kind="like", folder_name=favorite["name"])
        except file_ops.FileOpError as exc:
            # 移动失败，但至少喜欢标记已经打上，退化成「仅标记」
            self._undo_stack.append({"kind": "like_mark", "path": path})
            self._toast(f"移动失败，已仅标记喜欢：{exc}")
            return
        self._photos.pop(index)
        self._undo_stack.append({"kind": "like_move", "op": op, "list_index": index})
        self.view.remove_at(index, -1)
        self._toast(f"已喜欢并移入「{favorite['name']}」 · Ctrl+Z 撤销")

    # ---------- 撤销 ----------

    def _undo(self) -> None:
        if not self._undo_stack:
            self._toast("没有可撤销的操作")
            return
        action = self._undo_stack.pop()
        kind = action["kind"]
        if kind == "like_mark":
            self._config.unmark_liked(action["path"])
            self._toast("已撤销喜欢标记")
            return
        op: file_ops.FileOperation = action["op"]
        try:
            file_ops.revert(op)
        except file_ops.FileOpError as exc:
            self._undo_stack.append(action)  # 还原失败，把操作塞回去，用户稍后还能再试
            self._toast(f"撤销失败：{exc}")
            return
        if kind == "like_move":
            self._config.unmark_liked(op.src)
        # 文件回来了，把它插回原来的位置并跳过去，让用户亲眼看到它回来了
        index = min(action["list_index"], len(self._photos))
        self._photos.insert(index, op.src)
        self.view.insert_at(index, op.src, select=True)
        self._toast(f"已撤销 · {Path(op.src).name} 已还原")

    # ---------- 小工具 ----------

    def _check_current(self, index: int, path: str) -> bool:
        """确认要操作的照片仍是视图当前显示的那张（动画时序错乱时的保险）。"""
        return (
            index == self.view.current_index
            and 0 <= index < len(self._photos)
            and self._photos[index] == path
        )

    def _toast(self, message: str) -> None:
        """轻量提示：状态栏显示几秒后自动消失。"""
        self.statusBar().showMessage(message, 5000)
