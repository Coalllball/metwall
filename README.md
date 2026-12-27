[**中文**](README.md) | [English](README.en.md)

# Met Wallpaper — 大都会艺术博物馆壁纸

从 Met Museum 公开 API 随机拉取高清艺术品，自动排版合成壁纸（含作品背景信息），并设置为桌面壁纸。

![九种排版风格](docs/screenshots/styles.jpg)

## 安装

**不需要 Python 环境** —— 从 [Releases](../../releases) 下载现成安装包：

| 平台 | 文件 | 首次运行 |
|---|---|---|
| Windows 10/11 | `MetWallpaper.exe` | 双击 → 浏览器自动打开管理面板 |
| macOS | `MetWallpaper-*-macos.dmg` | 打开 DMG，把 app 拖进 Applications。未签名版本首次打开需右键 → 打开，或执行 `xattr -dr com.apple.quarantine "/Applications/Met Wallpaper.app"` |

**从源码安装**（Python 3.9+）：

```
pip install -e ".[web]"     # [web] 装上 dashboard 需要的 FastAPI + uvicorn
```

依赖：Pillow + requests（`serve` 另需 FastAPI/uvicorn）。CI 在 Windows / macOS / Linux 三平台验证。

## 用法

```
wallpaper next [--style auto|random|gallery|minimal|...] [--pool all|favorites]
               [--avoid-recent N] [--no-apply]
wallpaper browse [--count 5] [--style ...]     # 交互浏览：Enter预览/数字应用/f收藏
wallpaper set <objectID> [--style ...]         # 指定作品
wallpaper search <关键词>                       # 搜索后 set
wallpaper favorite [--add ID] [--remove ID]    # 收藏管理
wallpaper history [--limit 10]                 # 最近应用的壁纸
wallpaper monitors                             # 列出所有显示器 + 多屏诊断
wallpaper schedule --install --every 4         # 每4小时自动换
wallpaper schedule --remove | --status
wallpaper serve [--host 127.0.0.1] [--port 8000]  # 启动 web dashboard
wallpaper config [代理地址]                     # 查看/设置/清除配置（如代理）
```

- `--no-apply`：只生成不设置壁纸（预览用）
- `--pool favorites`：从收藏池里取，而非随机拉取
- `--avoid-recent N`：跳过最近 N 条历史里的作品（防重复）
- 数据目录（缓存/日志/成品/收藏/历史）：`%LOCALAPPDATA%\metwall`（Win）/ `~/.local/share/metwall`（Linux）/ `~/Library/Application Support/metwall`（macOS）
- 定时任务日志：`<数据目录>/cache/schedule.log`

### 自动排版

面板和 CLI 的 `next`、`set`、`browse`、`schedule` 默认使用 `auto`，按画作与屏幕的比例选风格。用 `--style random` 随机选择，或用 `--style poster` 等指定风格。

- 画作与屏幕方向一致，铺满后能保留至少 85% 的画面时，选 `gallery`。
- 横屏上，竖幅或方幅选 `column`。略窄的横幅适合展签图片区时，选 `label`。
- 超宽画作或竖屏上的横幅选 `pedestal`，完整保留画面。

Windows CLI 检测到多台显示器时，自动模式为每块屏幕分别选风格并出图。面板、macOS 和 Linux 按主屏出图。
自动应用使用主屏版本，历史记录保存实际使用的风格。

## Web dashboard

运行 `wallpaper serve`，在浏览器打开 [本地面板](http://127.0.0.1:8000)。先在「馆藏精选」点「预览壁纸」，就能试排版。

![管理面板](docs/screenshots/dashboard.jpg)

- **发现**支持瀑布流和网格。可按横幅、竖幅或方幅筛选已加载的作品。浏览器会记住布局和深浅色偏好。
- **搜索**可按标题、艺术家或本地作品编号查找。按 `/` 聚焦搜索框，按 `Enter` 提交，按 `Esc` 清空。结果先显示本地命中，再补充 Met 在线馆藏。点详情中的艺术家姓名可继续搜索。
- **作品详情**提供馆藏资料、中英文简介和 Met 原页。同名同作者的作品合并为一组，在详情中按 `←` / `→` 或左右滑动切换。按 `Esc` 关闭详情。
- **壁纸预览**默认按主屏比例自动排版。可手动切换九种风格、随机选一种，或切回「原作」对照。预览使用缩略图，只有点击「设为壁纸」才会更改运行面板服务的电脑桌面。
- **我的收藏**汇总点过爱心的作品。**历史记录**显示最近应用的时间和风格，点开可按当时的风格再次预览。返回「发现」时会恢复本次浏览的位置和画幅筛选。

### 缓存与离线浏览

面板启动时，会从随包提供的 `seed/` 复制本地尚未缓存的作品资料和缩略图。已有馆藏可立即浏览、搜索和预览，后台会从 Met 补充新作。没有新作品时，「换一批」会重新排列当前作品。

查看「原作」或设置壁纸时会按需下载高清图。高清图与缩略图分开缓存，首次获取高清图需要联网。开发者可运行 `wallpaper seed --count 24` 向源码中的 `seed/` 补充素材。

完整接口见服务启动后的 [API 文档](http://127.0.0.1:8000/docs)。`GET /api/preview/{id}?style=gallery` 返回 JPEG 预览，不会写入历史。

### 局域网共享

```
wallpaper serve --host 0.0.0.0
```

启动时会打印局域网地址。能访问面板的人也能更改这台电脑的壁纸和收藏，请只在可信网络中共享。

### 作品简介的代理配置

Wikipedia 域直连常被墙（Met 官网正文兜底则无需代理）。开了 Clash 等代理后：

```
wallpaper config http://127.0.0.1:7897   # 设置代理（启用 Wikipedia 简介）
wallpaper config                          # 查看
wallpaper config ""                       # 清除
```

## 风格一览

![主图](docs/screenshots/hero.jpg)

| 风格 | 形态 |
|---|---|
| `gallery` | 全幅铺底 + 左下角信息卡（标题/艺术家/部门/年代·材质）+ 品牌角标 |
| `minimal` | 整幅图为主，底部斜体细字 + 部门 |
| `label` | 展览说明牌：左图右字，米白纸色，竖排信息 |
| `editorial` | 杂志封面：上图下深色面板，大标题居中 + 刊头 |
| `mono` | 黑白摄影：去色 + 细线框 + 底部一行 |
| `poster` | 复古海报：米白底 + 粗边框 + 大号衬线标题 |
| `archive` | 档案卡：等宽字体标签/值对齐，馆藏编号 |
| `pedestal` | 基座：作品完整不裁剪、居中置于深色基座，上标题下信息（竖幅友好） |
| `column` | 侧栏：作品完整靠左，右侧深色信息栏（宽屏友好） |

新增风格 = 在 `render.py` 用 `@register("名字")` 注册一个函数：

```python
@register("my-style")
def render_my_style(img, info, size):
    """img: PIL.Image — info: Met 元数据 dict — size: (w, h)，返回 PIL.Image。"""
```

离线预览全部风格（用仓库自带 seed 素材，不联网、不动你的壁纸）：

```
python tools/preview.py --size 2560x1440            # 输出到 preview/
python tools/preview.py --style pedestal --size 1080x1920
```

## 平台支持状态

| 平台 | 出图 | 设为壁纸 | 定时轮换 |
|---|---|---|---|
| Windows 10/11 | ✅ CI 实测 | SPI 应用主屏版本，本轮使用模拟测试 | schtasks 本轮使用模拟测试 |
| macOS | ✅ CI 实测 | 已在 macOS 15 Intel 和 macOS 26 Apple 芯片上设置并回读主屏壁纸路径 | LaunchAgent 已做模拟测试 |
| Linux | ✅ CI 实测 | X11 已在 Xvfb 上用 feh 设置并比对截图，GNOME 和 KDE 已做模拟测试 | crontab 已做模拟测试 |

Linux 支持 GNOME 深浅色背景、KDE Plasma 和部分 X11 窗口管理器（feh）。未知的 Wayland
桌面可生成图片。macOS 优先使用 AppKit，回退到 System Events 时可能需要授予自动化权限。
验证范围和当前结果见[项目进度](PROGRESS.md)。

## 字体

渲染器自带字体，不用系统字体。原因：Georgia 与 Courier New 是**微软授权字体，不可随包分发**；Linux 完全
没有这两个字体；macOS 把它们放在 `/System/Library/Fonts/Supplemental`——而 Pillow 不搜索该目录。三条路
都走不通，非 Windows 平台上合成会直接抛 `OSError: cannot open resource`。

| 内置 | 替代 | 授权 |
|---|---|---|
| [Gelasio](https://fonts.google.com/specimen/Gelasio) | Georgia | SIL OFL 1.1 |
| [Cousine](https://fonts.google.com/specimen/Cousine) | Courier New | SIL OFL 1.1 |

两者都与原字体**公制兼容**——字符宽度、换行点、行高完全一致，因此排版零变化。跑
`python tools/fetch_fonts.py` 可重新下载并打印逐串宽度对比，任何一项有偏差它会直接报错退出。

## 开发

[项目计划与验收清单](PROGRESS.md)记录各版本任务。在源码目录运行 `python tools/progress.py` 打开只读看板。
看板每 3 秒读取本地清单，只监听本机随机端口。按 Ctrl+C 停止。

```
pip install -e ".[web,dev]"
python -m pytest tests/ -v      # 离线测试渲染、面板 API、缓存和收藏历史
python tools/doctor.py          # 环境 + 平台能力体检
python tools/doctor.py --apply  # 并真实尝试设置一次壁纸
python tools/preview.py         # 全部风格出图到 preview/
bash platforms/tools/build.sh   # 编译 multiwallpaper.exe（每屏独立壁纸，Windows）
```

CI 在三平台安装 wheel 并检查静态文件、种子包和测试。Ubuntu 通过 Xvfb 在横屏和竖屏上设置并回读像素，macOS 在独立任务中设置并核对壁纸路径。

## 架构

```
wallpaper.py   CLI 入口（next/browse/set/search/favorite/history/monitors/schedule/serve/config/seed）
met.py         Met API 客户端 + 本地缓存（小图/大图分文件）
render.py      排版引擎：风格注册表（@register 加新风格）
store.py       收藏/历史存储（纯数据层，web 后端可直接复用）
notes.py       作品简介：Wikipedia 摘要 + Met 官网正文兜底（支持代理）
library.py     本地图片库（SQLite）：seen/unseen 与最近曝光时间
server/        Web dashboard（FastAPI 单体）
  app.py         API + 图片按需下载路由 + 静态页挂载
  static/        前端（原生 JS，零依赖）
platforms/     平台适配层：壁纸设置 + 屏幕尺寸 + 定时调度 + 数据目录
  base.py       抽象接口 + user_data_dir()
  windows.py    SPI 设壁纸 + schtasks（已实测）
  macos.py      osascript + LaunchAgent（未确认）
  linux.py      gsettings/plasma-apply/feh + crontab（未确认）
  tools/        multiwallpaper.cs —— 每屏独立壁纸（IDesktopWallpaper COM）
assets/fonts/  内置开源字体（见上文「字体」）
seed/          预取作品，保证首次打开面板就有图
tools/         fetch_fonts.py · preview.py · doctor.py
packaging/     PyInstaller 入口（单文件 exe / .app）
```

## 定时任务存储位置

| 平台 | 位置 |
|---|---|
| Windows | `C:\Windows\System32\Tasks\MetWallpaper`（schtasks 管理） |
| Linux | 用户 crontab（`crontab -l`） |
| macOS | `~/Library/LaunchAgents/com.oldspirit.metwallpaper.plist` |

## 已知坑

- `schtasks /TR` 的 `cmd /c` 包装必须**最外层再包一对引号**（`cmd /c ""path" args > "log""`），且重定向日志目录必须预先存在，否则任务 Last Result=1
- 包名不能叫 `platform`（与 stdlib 冲突），用 `platforms/`
- Met 的 title/medium 等字段存在内嵌换行（`\r\n`）；Pillow 的 `textlength()` 对多行文本抛
  `ValueError: can't measure length of multiline text`，会让整张壁纸渲染失败。渲染入口统一清洗字段
  （`render.sanitize_info`）
- PyInstaller 打包必须加 `--paths .`，否则找不到顶层模块，冻结后的 exe 报
  `ModuleNotFoundError: No module named 'wallpaper'`

## 素材来源

作品来自 [The Met Open Access](https://www.metmuseum.org/about-the-met/policies-and-documents/open-access)（CC0）。

## 许可

代码 [MIT](LICENSE)。内置字体为 SIL OFL 1.1，见 `assets/fonts/*-OFL.txt`。
