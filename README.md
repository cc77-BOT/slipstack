# Slipstack

参考抖音刷视频交互的桌面端沉浸式照片清理工具（开源，MIT）。

*A TikTok-style swipe photo organizer for the desktop — swipe to browse, drag to archive, swipe right to delete. Built with PySide6.*

名字来自 **slip**（滑走一张）+ **stack**（一叠照片）：一叠照片，滑一张、少一张。

> 灵感来自 iOS 的 SlideBox：让整理照片变成一件快速、流畅、几乎上瘾的事。

![Slipstack 操作演示](docs/screenshots/swipe-demo.gif)

*演示：长按 0.3 秒拿起 → 往左拖到「旅行」上松手归档 → 下一张往右拖删除（进回收站）→ Ctrl+Z 撤销还原。*

![Slipstack 主界面](docs/screenshots/main.png)

*上下滑动切照片；长按 0.3 秒拿起后左拖选归档文件夹、右拖删除。*

![设置页](docs/screenshots/settings.png)

## 下载

不想折腾 Python 环境，直接用免安装版：

**[Slipstack 1.2.2 · Windows 64 位（免安装）](https://github.com/cc77-BOT/slipstack/releases/latest)**

解压后双击 `Slipstack.exe` 就能跑，首次启动会让你选一个照片目录。删除操作进系统回收站，可撤销。

想从源码跑或自己打包，看下面的[运行](#运行)和[打包](#打包windows)两节。

## 路线图

- [x] 阶段一：上下滑动浏览照片
- [x] 阶段二：左滑归档 / 右滑删除 / 双击喜欢 / 撤销
- [x] 阶段三：设置页（归档文件夹管理、最爱文件夹、双击行为）（当前状态）

## 功能

- 上下滑动切换照片，带惯性、边界阻尼与吸附动画
- 鼠标滚轮切换（参考抖音网页版：滚一下换一张，动画期间忽略多余滚动）
- 键盘 ↑ / ↓ / J / K / 空格 也可以切换
- **快速左滑**：直接归档到默认文件夹（首次启动自动在应用文件夹下建好「归档1 / 归档2 / 归档3」，默认目标是归档1）
- **长按 0.3 秒**：照片缩成圆角卡片并蒙上一层白纱，表示「拿起了」
  - 向左拖：左侧滑出三个文件夹槽位，上下移动鼠标时卡片 1:1 跟手，滑过槽位「咔哒」吸附（音效 + 轻弹），松手归档到选中的文件夹
  - 向右拖：照片蒙红、卡片变白虚线框、右侧出现叉号，松手删除
  - 原地松手：取消，什么都不做
  - 在归档选择态里向右拖回：退出选择态，松手即取消
- **快速右滑 / 长按后右拖删除**：送进系统回收站，不是永久删除
- **双击喜欢**：爱心动画 + 标记（可在设置页切换成「询问是否移入默认文件夹」模式）
- **Ctrl+Z 撤销**：归档、删除、喜欢都能撤，删除的文件会从回收站自动捞回
- **设置页**（菜单 设置 → 偏好设置）：管理三个归档文件夹（改名、换路径、设默认）、切换双击行为、一键打开配置文件夹
- 归档文件夹最多 3 个：三个槽位一屏摆下，卡片跟手上下滑动、经过槽位时吸附高亮，松手自动落位到最近的文件夹
- 后台线程解码 + 内存/磁盘双级缓存，大图也不卡
- 支持 jpg / png / webp / gif / bmp / tiff / heic，自动按 EXIF 方向旋转
- 纯浏览不产生任何文件改动，放心划
- 黑白极简界面：纯黑底 + 白色细线。只有「滑动方向」用彩色——向左归档泛蓝、向右删除泛红，其余（归档栏、提示条、设置页）全部黑白
- 自带应用图标：外虚线方框 + 三张等大照片卡斜向叠放 + 向右的弧形箭头；源文件是 `assets/icon.svg`，改完跑 `python tools/build_icons.py` 重新导出（小尺寸自动换成实线/简化版，保证任务栏清晰）

> ⚠️ 阶段二起，归档/删除会真实移动磁盘上的文件（删除是进回收站、可撤销，不会永久删除）。建议先建一个放着测试图片的文件夹练手，熟悉手感后再整理真照片。

## 运行

```bash
python -m venv .venv
source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python main.py
```

Windows 上更省事：双击根目录的 **`run.bat`**，直接从源码启动（不用打包，改完代码再双击一次就能看到效果）。

首次启动会要求选择一个照片目录。

> 改代码时请改项目根目录下的源码，**不要**去改 `dist\Slipstack` 里的文件——那是打包产物，改了不生效，重新打包还会被覆盖。

## 打包（Windows）

最简单的方式：双击项目根目录的 **`build.bat`**，它会自动建虚拟环境、装依赖并打出可执行文件，最后生成在 `dist\Slipstack\Slipstack.exe`。把整个 `dist\Slipstack` 文件夹复制到任意位置双击即可运行（首次运行会要求装 Python 3.10+ 并勾选「Add python.exe to PATH」）。

手动打包也可以：

```bash
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt pyinstaller
pyinstaller --noconfirm --clean --windowed --name Slipstack --icon assets/icon.ico --collect-all pillow_heif main.py
```

> `--collect-all pillow_heif` 会把 HEIC 解码所需的原生库一起打包，缺了它 HEIC 照片会打不开。

## 目录结构

```
main.py                  程序入口
assets/
  icon.svg               主图标源文件（≥128px 用这个，全虚线）
  icon-solid.svg         中小尺寸用（无虚线，线宽加粗）
  icon-tiny.svg          16 / 24px 用（去掉外框，只留卡片和箭头）
  icon.png / icon.ico    导出的各尺寸图标
tools/
  build_icons.py         从上面三个 SVG 重新导出全套 PNG + ico
app/
  config.py              配置读写（JSON，随平台存放）
  thumbnail_cache.py     后台解码 + 内存/磁盘双级缓存
  swipe_view.py          手势视图（核心交互：上下浏览、左右整理、双击喜欢）
  file_ops.py            文件操作层：归档/删除/撤销还原（不依赖 Qt）
  settings_dialog.py     设置页：归档文件夹管理、双击行为、打开配置目录
  theme.py               黑白极简主题：调色板 + 样式表（Qt 版 CSS）
  main_window.py         主窗口：选目录、扫描照片、编排文件操作与撤销
```

## License

MIT
