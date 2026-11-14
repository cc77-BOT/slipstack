"""设置对话框：管理归档文件夹、切换双击行为、打开配置目录。

设计原则：
- 只做「读写配置 + 立即生效」这一件事，文件操作仍然由主窗口统一编排；
- 归档文件夹固定三个槽位（与手势界面的三个槽位一一对应），空槽位直接忽略；
- 「默认」用单选按钮互斥：最爱文件夹永远只有一个，快速左滑就归到它。
"""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QButtonGroup,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QRadioButton,
    QVBoxLayout,
    QWidget,
)

from .config import MAX_ARCHIVE_FOLDERS, Config


class SettingsDialog(QDialog):
    """设置页。点「保存」才写配置，点「取消」什么都不改。"""

    def __init__(self, config: Config, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._config = config
        self.setWindowTitle("设置")
        self.resize(720, 420)

        self._name_edits: list[QLineEdit] = []
        self._path_edits: list[QLineEdit] = []
        self._fav_radios: list[QRadioButton] = []
        self._open_btns: list[QPushButton] = []

        root = QVBoxLayout(self)
        root.setContentsMargins(18, 10, 18, 16)  # 留白是极简风格的一部分
        root.setSpacing(10)
        root.addWidget(self._build_folders_box())
        root.addWidget(self._build_like_box())
        root.addStretch(1)
        root.addLayout(self._build_bottom_bar())

    # ---------- 归档文件夹 ----------

    def _build_folders_box(self) -> QGroupBox:
        box = QGroupBox("归档文件夹（最多 3 个）", self)
        grid = QGridLayout(box)
        grid.setHorizontalSpacing(8)
        grid.setVerticalSpacing(10)

        grid.addWidget(QLabel("名称"), 0, 1)
        grid.addWidget(QLabel("路径"), 0, 2)
        grid.addWidget(QLabel("默认"), 0, 5)

        fav_group = QButtonGroup(self)  # 放到同一个组里，「默认」才是单选互斥
        current = self._config.archive_folders()
        for i in range(MAX_ARCHIVE_FOLDERS):
            folder = current[i] if i < len(current) else {}

            name_edit = QLineEdit(folder.get("name", ""))
            name_edit.setPlaceholderText("名称")
            path_edit = QLineEdit(folder.get("path", ""))
            path_edit.setPlaceholderText("点右侧「选择…」挑一个文件夹")

            pick_btn = QPushButton("选择…")
            pick_btn.clicked.connect(lambda _=False, i=i: self._pick_dir(i))
            open_btn = QPushButton("打开")
            open_btn.clicked.connect(lambda _=False, i=i: self._open_dir(i))
            fav_radio = QRadioButton()
            fav_radio.setToolTip("设为默认：快速左滑直接归档到这里")
            fav_radio.setChecked(bool(folder.get("favorite")))
            fav_group.addButton(fav_radio)

            path_edit.textChanged.connect(lambda _text, i=i: self._sync_row(i))

            grid.addWidget(QLabel(f"{i + 1}."), i + 1, 0)
            grid.addWidget(name_edit, i + 1, 1)
            grid.addWidget(path_edit, i + 1, 2)
            grid.addWidget(pick_btn, i + 1, 3)
            grid.addWidget(open_btn, i + 1, 4)
            grid.addWidget(fav_radio, i + 1, 5, alignment=Qt.AlignmentFlag.AlignHCenter)

            self._name_edits.append(name_edit)
            self._path_edits.append(path_edit)
            self._fav_radios.append(fav_radio)
            self._open_btns.append(open_btn)

        for i in range(MAX_ARCHIVE_FOLDERS):
            self._sync_row(i)

        hint = QLabel("快速左滑会直接归档到「默认」文件夹；长按后左拖可在三个文件夹中选择。")
        hint.setStyleSheet("color: #888;")
        hint.setWordWrap(True)
        grid.addWidget(hint, MAX_ARCHIVE_FOLDERS + 1, 0, 1, 6)
        return box

    def _sync_row(self, i: int) -> None:
        """路径为空的行：禁用「默认」和「打开」，避免误设一个不存在的目标。"""
        has_path = bool(self._path_edits[i].text().strip())
        self._fav_radios[i].setEnabled(has_path)
        self._open_btns[i].setEnabled(has_path)
        if not has_path and self._fav_radios[i].isChecked():
            self._fav_radios[i].setChecked(False)

    def _pick_dir(self, i: int) -> None:
        start = self._path_edits[i].text().strip() or str(Path.home())
        chosen = QFileDialog.getExistingDirectory(self, "选择归档文件夹", start)
        if not chosen:
            return
        self._path_edits[i].setText(chosen)
        if not self._name_edits[i].text().strip():
            self._name_edits[i].setText(Path(chosen).name)

    def _open_dir(self, i: int) -> None:
        path = self._path_edits[i].text().strip()
        if not path or not Path(path).is_dir():
            QMessageBox.warning(self, "无法打开", "这个文件夹还不存在，请先选择一个已有的文件夹。")
            return
        QDesktopServices.openUrl(QUrl.fromLocalFile(path))

    # ---------- 双击行为 ----------

    def _build_like_box(self) -> QGroupBox:
        box = QGroupBox("双击照片的行为", self)
        layout = QVBoxLayout(box)
        self._radio_like = QRadioButton("仅标记喜欢（不移动文件）")
        self._radio_ask = QRadioButton("标记喜欢，并询问是否移入「默认」归档文件夹")
        group = QButtonGroup(self)
        group.addButton(self._radio_like)
        group.addButton(self._radio_ask)
        if self._config.get("double_click_mode") == "ask_folder":
            self._radio_ask.setChecked(True)
        else:
            self._radio_like.setChecked(True)
        layout.addWidget(self._radio_like)
        layout.addWidget(self._radio_ask)
        return box

    # ---------- 底部 ----------

    def _build_bottom_bar(self) -> QHBoxLayout:
        bar = QHBoxLayout()
        btn_config = QPushButton("打开配置文件夹")
        btn_config.setToolTip("打开存放 config.json 的文件夹（可备份或重置配置）")
        btn_config.clicked.connect(self._open_config_dir)
        bar.addWidget(btn_config)
        bar.addStretch(1)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText("保存")
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("取消")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        bar.addWidget(buttons)
        return bar

    def _open_config_dir(self) -> None:
        directory = self._config.config_dir
        try:
            directory.mkdir(parents=True, exist_ok=True)
        except OSError:
            pass
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(directory)))

    # ---------- 保存 ----------

    def accept(self) -> None:
        """校验三行输入，写回配置，然后关闭对话框。"""
        folders: list[dict] = []
        fav_index = -1
        for i in range(MAX_ARCHIVE_FOLDERS):
            raw = self._path_edits[i].text().strip()
            if not raw:
                continue
            path = Path(raw)
            if not path.is_dir():
                answer = QMessageBox.question(
                    self,
                    "文件夹不存在",
                    f"「{raw}」还没创建，要现在新建吗？",
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                )
                if answer != QMessageBox.StandardButton.Yes:
                    return  # 留在设置页，让用户改
                try:
                    path.mkdir(parents=True, exist_ok=True)
                except OSError as exc:
                    QMessageBox.warning(self, "创建失败", f"无法创建文件夹：{exc}")
                    return
            name = self._name_edits[i].text().strip() or path.name
            folders.append({"name": name, "path": str(path), "favorite": False})
            if self._fav_radios[i].isChecked():
                fav_index = len(folders) - 1

        if folders:
            if fav_index < 0:
                fav_index = 0  # 用户没指定默认，就把第一个当默认，保证快速左滑有去处
            for j, folder in enumerate(folders):
                folder["favorite"] = j == fav_index

        self._config.set("archive_folders", folders)
        self._config.set(
            "double_click_mode", "ask_folder" if self._radio_ask.isChecked() else "like"
        )
        super().accept()
