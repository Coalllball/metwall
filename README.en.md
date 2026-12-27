# Met Wallpaper — Art from the Met on your desktop

[中文](README.md) | **English**

Pulls random high-resolution artworks from The Met's public API, composes them into a wallpaper with the artwork's
background information laid out on the canvas, and applies it as your desktop wallpaper.

![Nine layout styles](docs/screenshots/styles.jpg)

## Install

**No Python required** — grab a prebuilt package from [Releases](../../releases):

| Platform | File | First run |
|---|---|---|
| Windows 10/11 | `MetWallpaper.exe` | Double-click → the dashboard opens in your browser |
| macOS | `MetWallpaper-*-macos.dmg` | Open the DMG, drag the app into Applications. Unsigned build: right-click → Open, or run `xattr -dr com.apple.quarantine "/Applications/Met Wallpaper.app"` |

**From source** (Python 3.9+):

```
pip install -e ".[web]"     # [web] adds FastAPI + uvicorn for the dashboard
```

Dependencies: Pillow + requests (plus FastAPI/uvicorn for `serve`). Verified on Windows, macOS and Linux in CI.

## Usage

```
wallpaper next [--style auto|random|gallery|minimal|...] [--pool all|favorites]
               [--avoid-recent N] [--no-apply]
wallpaper browse [--count 5] [--style ...]     # interactive: Enter preview / number apply / f favorite
wallpaper set <objectID> [--style ...]         # a specific artwork
wallpaper search <query>                       # search, then set
wallpaper favorite [--add ID] [--remove ID]    # manage favorites
wallpaper history [--limit 10]                 # recently applied wallpapers
wallpaper monitors                             # list displays + multi-monitor diagnostics
wallpaper schedule --install --every 4         # auto-rotate every 4 hours
wallpaper schedule --remove | --status
wallpaper serve [--host 127.0.0.1] [--port 8000]  # launch the web dashboard
wallpaper config [proxy_url]                   # view / set / clear config (e.g. proxy)
```

- `--no-apply`: compose only, don't touch the current wallpaper (for previewing)
- `--pool favorites`: draw from your favorites instead of a random pull
- `--avoid-recent N`: skip the artworks applied in the last N history entries (no repeats)
- Data directory (cache / logs / output / favorites / history): `%LOCALAPPDATA%\metwall` (Windows) ·
  `~/.local/share/metwall` (Linux) · `~/Library/Application Support/metwall` (macOS)
- Scheduled-task log: `<data dir>/cache/schedule.log`

### Automatic layout

The dashboard and the CLI commands `next`, `set`, `browse` and `schedule` default to `auto`. It compares the artwork
and display proportions. Use `--style random` for a random pick or choose a specific style such as `--style poster`.

- `gallery` fills the screen when the orientations match and at least 85% of the artwork stays visible.
- On a landscape display, `column` fits portrait or square works. A narrower landscape work can use `label` if it fits the image area.
- `pedestal` keeps the entire image visible for very wide works or landscape works on a portrait display.

On Windows, the CLI selects and renders a layout for each detected display in automatic mode.
The dashboard, macOS and Linux render for the primary display. Automatic application uses the primary
display's version and saves its style in history.

## Web dashboard

Run `wallpaper serve` and open the [local dashboard](http://127.0.0.1:8000). To try a layout, click
**预览壁纸** (Preview wallpaper) on a featured artwork.

![Dashboard](docs/screenshots/dashboard.jpg)

- **Discover** offers masonry and grid views. Filter the loaded works by landscape, portrait or square format.
  Your browser remembers the layout and light or dark theme.
- **Search** by title, artist or local object ID. Press `/` to focus the search box, `Enter` to submit and `Esc` to clear it.
  Local matches appear first, followed by results from The Met. Click an artist's name in the details to search for more.
- **Artwork details** include collection data, notes in Chinese and English when available, and a link to The Met.
  Works with the same title and artist are grouped together. Press `←` / `→` or swipe to browse the group and `Esc` to close.
- **Wallpaper preview** automatically fits a thumbnail to the primary display's aspect ratio. Choose any of the nine
  styles, try a random pick or compare with the original. Only **设为壁纸** (Set wallpaper)
  changes the desktop of the computer running the dashboard.
- **Favorites** collects the works you mark with a heart. **History** shows the time and style of recent wallpapers.
  Open an entry to preview that style again. Returning to Discover restores your position and orientation filter.

### Cache and offline browsing

On startup, the dashboard copies missing artwork records and thumbnails from `seed/` to the data directory.
Browse, search and preview the local collection while new works download in the background.
When there are no new works, the shuffle button rearranges the current selection.

Viewing the original or applying a wallpaper downloads the full image on demand. Full images and thumbnails
are cached separately. The first full image download needs an internet connection. Developers can add works
to the source tree's `seed/` directory with `wallpaper seed --count 24`.

See the [API docs](http://127.0.0.1:8000/docs) while the server is running.
`GET /api/preview/{id}?style=gallery` returns a JPEG preview and leaves history unchanged.

### LAN sharing

```
wallpaper serve --host 0.0.0.0
```

The server prints the LAN address on startup. Anyone with access can change this computer's wallpaper
and favorites, so share only on trusted networks.

### Proxy configuration for artwork notes

Wikipedia domains are often unreachable from mainland China on a direct connection (the Met page-text fallback needs no
proxy). With a proxy such as Clash running:

```
wallpaper config http://127.0.0.1:7897   # set proxy (enables Wikipedia notes)
wallpaper config                         # show current config
wallpaper config ""                      # clear
```

## Styles

![Hero](docs/screenshots/hero.jpg)

| Style | Appearance |
|---|---|
| `gallery` | Full-bleed image + info card in the lower-left (title / artist / department / date · medium) + brand corner mark |
| `minimal` | Image-dominant; a slim italic line and the department along the bottom |
| `label` | Exhibition label: image left, text right, cream paper tone, stacked information |
| `editorial` | Magazine cover: image on top, dark panel below, large centered title + masthead |
| `mono` | Black-and-white photography: desaturated + thin frame + a single footer line |
| `poster` | Vintage poster: cream background + heavy border + large serif title |
| `archive` | Archive card: monospace label/value alignment, accession number |
| `pedestal` | Plinth: uncropped artwork centered on a dark base, title above, artist · date · department below (portrait-friendly) |
| `column` | Sidebar: uncropped artwork at left, dark information column at right (widescreen-friendly) |

Add your own by registering a function in `render.py`:

```python
@register("my-style")
def render_my_style(img, info, size):
    """img: PIL.Image — info: Met metadata dict — size: (w, h). Returns a PIL.Image."""
```

Preview every style offline without touching your wallpaper (uses the bundled `seed/` artwork, no network):

```
python tools/preview.py --size 2560x1440            # → preview/
python tools/preview.py --style pedestal --size 1080x1920
```

## Platform support

| Platform | Compose | Set wallpaper | Scheduled rotation |
|---|---|---|---|
| Windows 10/11 | ✅ verified in CI | SPI applies the primary display's version, mock tests in this round | Mock tests for schtasks in this round |
| macOS | ✅ verified in CI | Verified the primary display's wallpaper path after applying it on macOS 15 (Intel) and 26 (Apple silicon) | Mock tests for LaunchAgent |
| Linux | ✅ verified in CI | Verified via feh and screenshot comparison on X11 (Xvfb), mock tests for GNOME and KDE | Mock tests for crontab |

Linux supports light and dark GNOME backgrounds, KDE Plasma, and selected X11 window managers via feh.
Other Wayland desktops can still render images. macOS uses AppKit first. The System Events fallback may require Automation permission.
See the [project checklist](PROGRESS.md) for verification status.

## Fonts

The renderer ships its own fonts instead of relying on system ones. Georgia and Courier New are **Microsoft-licensed
and cannot be redistributed**, Linux does not have them at all, and macOS keeps them in
`/System/Library/Fonts/Supplemental` — a directory Pillow does not search. Either way composing failed outright with
`OSError: cannot open resource` on every non-Windows platform.

| Bundled | Replaces | Licence |
|---|---|---|
| [Gelasio](https://fonts.google.com/specimen/Gelasio) | Georgia | SIL OFL 1.1 |
| [Cousine](https://fonts.google.com/specimen/Cousine) | Courier New | SIL OFL 1.1 |

Both are **metric-compatible** with the originals — identical character widths, line breaks and line heights, so the
layout does not change. `python tools/fetch_fonts.py` re-downloads them and prints the per-string width comparison,
refusing to finish if any metric drifts.

## Development

The [project checklist](PROGRESS.md) tracks tasks by version. Run `python tools/progress.py` from the
repository to view progress in your browser. It reads the local checklist every three seconds and
listens on a random loopback port. Press Ctrl+C to stop.

```
pip install -e ".[web,dev]"
python -m pytest tests/ -v      # offline tests for rendering, dashboard APIs, cache and storage
python tools/doctor.py          # environment + platform capability report
python tools/doctor.py --apply  # also really tries to set a wallpaper
python tools/preview.py         # render every style to preview/
bash platforms/tools/build.sh   # compile multiwallpaper.exe (per-monitor wallpapers, Windows)
```

On Windows, macOS and Linux, CI installs the wheel, checks the dashboard files and seed pack, then runs the tests.
Ubuntu checks wallpaper pixels on landscape and portrait Xvfb displays. A separate macOS job checks the wallpaper path after applying it.

## Architecture

```
wallpaper.py   CLI entry point (next/browse/set/search/favorite/history/monitors/schedule/serve/config/seed)
met.py         Met API client + local cache (separate files for thumbnails and full images)
render.py      Layout engine: style registry (add a style with @register)
store.py       Favorites / history storage (pure data layer, reusable by the web backend as-is)
notes.py       Artwork notes: Wikipedia summaries + Met page-text fallback (proxy-aware)
library.py     Local image library (SQLite): seen/unseen and last-exposure tracking
server/        Web dashboard (single-process FastAPI app)
  app.py         API + on-demand image download routes + static page mounting
  static/        Frontend (vanilla JS, zero dependencies)
platforms/     Platform adapter layer: wallpaper setting + screen size + scheduling + data dir
  base.py        Abstract interfaces + user_data_dir()
  windows.py     Wallpaper via SPI + schtasks (verified)
  macos.py       osascript + LaunchAgent (unverified)
  linux.py       gsettings/plasma-apply/feh + crontab (unverified)
  tools/         multiwallpaper.cs — per-monitor wallpapers via the IDesktopWallpaper COM interface
assets/fonts/  Bundled open-licensed fonts (see Fonts above)
seed/          Pre-fetched artwork so the dashboard has images on first launch
tools/         fetch_fonts.py · preview.py · doctor.py
packaging/     PyInstaller entry point (single exe / .app)
```

## Scheduled task locations

| Platform | Location |
|---|---|
| Windows | `C:\Windows\System32\Tasks\MetWallpaper` (managed by schtasks) |
| Linux | User crontab (`crontab -l`) |
| macOS | `~/Library/LaunchAgents/com.oldspirit.metwallpaper.plist` |

## Known pitfalls

- `schtasks /TR` requires the `cmd /c` wrapper to be **wrapped in one more pair of outer quotes**
  (`cmd /c ""path" args > "log""`), and the log directory for the redirect must already exist — otherwise the task
  reports Last Result = 1
- The package must not be named `platform` (conflicts with the stdlib) — hence `platforms/`
- PyInstaller needs `--paths .`, otherwise it cannot see the top-level modules and the frozen exe dies with
  `ModuleNotFoundError: No module named 'wallpaper'`

## Credits

Artwork from [The Met Open Access](https://www.metmuseum.org/about-the-met/policies-and-documents/open-access) (CC0).

## License

[MIT](LICENSE) for the code. Bundled fonts are SIL OFL 1.1 — see `assets/fonts/*-OFL.txt`.
