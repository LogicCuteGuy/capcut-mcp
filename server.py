"""CapCut MCP: control CapCut by program. Projects are edited as files (pycapcut + raw JSON)
while CapCut is closed, then CapCut is started so it loads them. No mouse or keyboard input.

CapCut's live editor pipe (vecreator-lyra-cli-v1-capcut) only serves CapCut's own Omni Agent
(token-gated), and its Qt/QML UI exposes no automation tree, so this is the program-level route.
"""
import ctypes, ctypes.wintypes as W, io, json, os, re, shutil, subprocess, time, uuid
from pathlib import Path

import pycapcut as cc
from PIL import Image as PILImage
from mcp.server.fastmcp import FastMCP, Image

mcp = FastMCP("capcut", instructions=(
    "Two ways to control CapCut. Live, while it is open, in the background: app_screenshot (no focus "
    "change), read coordinates off the image, then capcut_click / capcut_drag / capcut_type / capcut_key / "
    "capcut_scroll, then app_screenshot again to check. These post messages to CapCut's window only and "
    "never touch the real mouse, keyboard or focus. Menus/dialogs appear in the screenshot and can be clicked. "
    "Hotkeys do not work in the background: use toolbar buttons or right-click menus. Asset drags from the "
    "left panel do not work: apply clip looks from the right panel, or add assets by file. By file: app_close -> draft_* edits -> draft_save -> app_launch, then "
    "app_screenshot to see CapCut (captured without taking focus). Draft writes refuse while CapCut runs "
    "because CapCut overwrites drafts it has open. Times are seconds. Use draft_info to read a project, "
    "json_get/json_set for any field, draft_python for the full pycapcut API (filters, effects, "
    "transitions, animations, keyframes, masks)."))

user32, gdi32 = ctypes.windll.user32, ctypes.windll.gdi32
user32.SetProcessDPIAware()
for f, a, r in [(user32.GetWindowDC, [W.HWND], W.HDC), (gdi32.CreateCompatibleDC, [W.HDC], W.HDC),
                (gdi32.CreateCompatibleBitmap, [W.HDC, ctypes.c_int, ctypes.c_int], W.HBITMAP),
                (gdi32.SelectObject, [W.HDC, W.HGDIOBJ], W.HGDIOBJ),
                (user32.PrintWindow, [W.HWND, W.HDC, W.UINT], W.BOOL),
                (gdi32.GetDIBits, [W.HDC, W.HBITMAP, W.UINT, W.UINT, ctypes.c_void_p, ctypes.c_void_p, W.UINT], ctypes.c_int),
                (gdi32.DeleteObject, [W.HGDIOBJ], W.BOOL), (gdi32.DeleteDC, [W.HDC], W.BOOL),
                (user32.ReleaseDC, [W.HWND, W.HDC], ctypes.c_int), (user32.PostMessageW, [W.HWND, W.UINT, W.WPARAM, W.LPARAM], W.BOOL)]:
    f.argtypes, f.restype = a, r
LOCAL = Path(os.environ["LOCALAPPDATA"]) / "CapCut"
FFMPEG = shutil.which("ffmpeg") or r"C:\ffmpeg\bin\ffmpeg.exe"
FFPROBE = shutil.which("ffprobe") or r"C:\ffmpeg\bin\ffprobe.exe"
US = 1_000_000  # CapCut times are microseconds

# ---------------------------------------------------------------- window capture (read-only)


def _windows():
    """Visible top-level windows of CapCut (largest first). Dialogs such as Export have other titles, so
    every window of a process that owns a "CapCut" window counts."""
    allw, pids = [], set()

    @ctypes.WINFUNCTYPE(ctypes.c_bool, W.HWND, W.LPARAM)
    def cb(h, _):
        if user32.IsWindowVisible(h):
            b = ctypes.create_unicode_buffer(256)
            user32.GetWindowTextW(h, b, 256)
            pid = W.DWORD()
            user32.GetWindowThreadProcessId(h, ctypes.byref(pid))
            r = W.RECT()
            user32.GetWindowRect(h, ctypes.byref(r))
            allw.append((h, pid.value, b.value, (r.left, r.top, r.right, r.bottom)))
            if b.value == "CapCut":
                pids.add(pid.value)
        return True

    user32.EnumWindows(cb, 0)  # enumerates top-most first
    mine = [(h, r) for h, pid, _, r in allw if pid in pids and r[2] - r[0] > 0 and r[3] - r[1] > 0]
    _zorder[:] = mine
    return sorted((((r[2] - r[0]) * (r[3] - r[1])), h, r) for h, r in mine)[::-1]


_zorder: list = []  # CapCut windows, top-most first (main window + popups/menus/dialogs)


def _running():
    out = subprocess.run(["tasklist", "/FI", "IMAGENAME eq CapCut.exe", "/NH"], capture_output=True, text=True).stdout
    return "CapCut.exe" in out


class _BMI(ctypes.Structure):
    _fields_ = [("size", ctypes.c_uint32), ("w", ctypes.c_int32), ("h", ctypes.c_int32), ("planes", ctypes.c_uint16),
                ("bits", ctypes.c_uint16), ("comp", ctypes.c_uint32), ("img", ctypes.c_uint32), ("xp", ctypes.c_int32),
                ("yp", ctypes.c_int32), ("used", ctypes.c_uint32), ("imp", ctypes.c_uint32)]


def _grab(h, width, height):
    hdc = user32.GetWindowDC(h)
    mdc = gdi32.CreateCompatibleDC(hdc)
    bmp = gdi32.CreateCompatibleBitmap(hdc, width, height)
    try:
        gdi32.SelectObject(mdc, bmp)
        user32.PrintWindow(h, mdc, 2)  # PW_RENDERFULLCONTENT: also captures GPU-drawn content
        buf = ctypes.create_string_buffer(width * height * 4)
        gdi32.GetDIBits(mdc, bmp, 0, height, buf, ctypes.byref(_BMI(40, width, -height, 1, 32, 0, 0, 0, 0, 0, 0)), 0)
    finally:
        gdi32.DeleteObject(bmp)
        gdi32.DeleteDC(mdc)
        user32.ReleaseDC(h, hdc)
    return PILImage.frombuffer("RGBA", (width, height), buf, "raw", "BGRA", 0, 1).convert("RGB")


@mcp.tool()
def app_screenshot(max_width: int = 1400) -> Image:
    """Picture of CapCut, captured from its own windows: works when CapCut is behind other windows and never
    moves focus, the mouse or the keyboard. Open menus, dialogs and popups are drawn on top, as on screen."""
    w = _windows()
    if not w:
        raise RuntimeError("CapCut window not found - app_launch first")
    _, main, (l, t, r, b) = w[0]
    layers = [(l, t, _grab(main, r - l, b - t), None)]
    popups = []
    for h, (pl, pt, pr, pb) in reversed(_zorder):  # bottom-most popup first
        if h == main or pr - pl < 8 or pb - pt < 8:
            continue
        pop = _grab(h, pr - pl, pb - pt)
        # ponytail: popups are layered windows whose see-through area captures as pure black (alpha is
        # always 255), so pure black counts as transparent; true-black popup pixels are lost.
        mask = pop.convert("L").point(lambda v: 255 if v else 0)
        box = mask.getbbox()
        if box:  # menus open where the real cursor is, possibly on another monitor: keep only the drawn part
            layers.append((pl + box[0], pt + box[1], pop.crop(box), mask.crop(box)))
            popups.append((h, (pl + box[0], pt + box[1], pl + box[2], pt + box[3])))
    x0, y0 = min(L[0] for L in layers), min(L[1] for L in layers)
    x1 = max(L[0] + L[2].width for L in layers)
    y1 = max(L[1] + L[2].height for L in layers)
    im = PILImage.new("RGB", (x1 - x0, y1 - y0), (40, 40, 40))
    for lx, ly, img, mask in layers:
        im.paste(img, (lx - x0, ly - y0), mask)
    full = im.width
    im.thumbnail((max_width, max_width))
    _view.update(left=x0, top=y0, scale=full / im.width, popups=popups[::-1])  # capcut_* tools take coordinates of this image
    out = io.BytesIO()
    im.save(out, "PNG")
    return Image(data=out.getvalue(), format="png")


# ---------------------------------------------------------------- background input into CapCut's window
# Messages are posted to CapCut's window only: the real mouse, keyboard and focus are never touched,
# so CapCut can stay behind other windows while it is driven.

_view = {"left": 0, "top": 0, "scale": 1.0}  # last app_screenshot image -> screen
WM_MOUSEMOVE, WM_LBUTTONDOWN, WM_LBUTTONUP, WM_RBUTTONDOWN, WM_RBUTTONUP = 0x200, 0x201, 0x202, 0x204, 0x205
WM_MOUSEWHEEL, WM_KEYDOWN, WM_KEYUP, WM_CHAR = 0x20A, 0x100, 0x101, 0x102
MK_LBUTTON, MK_SHIFT, MK_CONTROL = 0x1, 0x4, 0x8


def _target(x, y):
    """Image coordinates of the last app_screenshot -> (hwnd, client lParam, screen x, screen y)."""
    w = _windows()
    if not w:
        raise RuntimeError("CapCut window not found - app_launch first")
    main = w[0][1]
    sx, sy = int(_view["left"] + x * _view["scale"]), int(_view["top"] + y * _view["scale"])
    # an open menu/dialog is its own window (CapCut may even put it behind the main one): its drawn area,
    # as seen in the last screenshot, wins over the main window
    h = next((hw for hw, (pl, pt, pr, pb) in _view.get("popups", []) if pl <= sx < pr and pt <= sy < pb), main)
    org = W.POINT(0, 0)
    user32.ClientToScreen(h, ctypes.byref(org))
    cx, cy = sx - org.x, sy - org.y
    return h, ((cy & 0xFFFF) << 16) | (cx & 0xFFFF), sx, sy


def _post(h, msg, wp, lp, wait=0.03):
    user32.PostMessageW(h, msg, wp, lp)
    time.sleep(wait)


_VK = {"ctrl": 0x11, "shift": 0x10, "alt": 0x12, "enter": 0x0D, "esc": 0x1B, "tab": 0x09, "space": 0x20,
       "backspace": 0x08, "delete": 0x2E, "left": 0x25, "up": 0x26, "right": 0x27, "down": 0x28, "home": 0x24,
       "end": 0x23, "pageup": 0x21, "pagedown": 0x22, "plus": 0xBB, "minus": 0xBD, "[": 0xDB, "]": 0xDD,
       **{f"f{i}": 0x6F + i for i in range(1, 13)}}


def _vk(k):
    k = k.lower()
    if k in _VK:
        return _VK[k]
    if len(k) == 1 and k.isalnum():
        return ord(k.upper())
    raise ValueError(f"unknown key {k!r}")


def _lp_key(vk, up=False):
    scan = user32.MapVirtualKeyW(vk, 0)
    return 1 | (scan << 16) | ((0xC0000000) if up else 0)


@mcp.tool()
def capcut_click(x: int, y: int, button: str = "left", double: bool = False, modifier: str = "") -> str:
    """Click inside CapCut at (x, y) of the last app_screenshot image, in the background (no real mouse,
    no focus change). button: left | right. modifier: "" | "ctrl" | "shift" (multi-select)."""
    h, lp, _, _ = _target(x, y)
    mk = {"": 0, "ctrl": MK_CONTROL, "shift": MK_SHIFT}[modifier]
    down, up = (WM_RBUTTONDOWN, WM_RBUTTONUP) if button == "right" else (WM_LBUTTONDOWN, WM_LBUTTONUP)
    _post(h, WM_MOUSEMOVE, mk, lp)
    for _ in range(2 if double else 1):
        _post(h, down, mk | (MK_LBUTTON if button == "left" else 0x2), lp, 0.05)
        _post(h, up, mk, lp, 0.05)
    return "clicked"


@mcp.tool()
def capcut_drag(x1: int, y1: int, x2: int, y2: int, steps: int = 15) -> str:
    """Drag inside CapCut in the background (playhead, clip edges, clips along a track, sliders).
    Image coordinates of the last app_screenshot."""
    h, lp, _, _ = _target(x1, y1)
    _post(h, WM_MOUSEMOVE, 0, lp)
    _post(h, WM_LBUTTONDOWN, MK_LBUTTON, lp, 0.08)
    for i in range(1, steps + 1):
        _, lpi, _, _ = _target(x1 + (x2 - x1) * i / steps, y1 + (y2 - y1) * i / steps)
        _post(h, WM_MOUSEMOVE, MK_LBUTTON, lpi, 0.02)
    _post(h, WM_LBUTTONUP, 0, _target(x2, y2)[1], 0.1)
    return "dragged"


@mcp.tool()
def capcut_scroll(x: int, y: int, clicks: int = -3, modifier: str = "") -> str:
    """Mouse wheel inside CapCut at (x, y), in the background. clicks < 0 scrolls down.
    modifier "ctrl" zooms the timeline, "shift" scrolls it sideways."""
    h, _, sx, sy = _target(x, y)
    mk = {"": 0, "ctrl": MK_CONTROL, "shift": MK_SHIFT}[modifier]
    for _ in range(abs(clicks)):  # WM_MOUSEWHEEL carries screen coordinates
        _post(h, WM_MOUSEWHEEL, mk | (((120 if clicks > 0 else -120) & 0xFFFF) << 16),
              ((sy & 0xFFFF) << 16) | (sx & 0xFFFF), 0.05)
    return "scrolled"


@mcp.tool()
def capcut_type(text: str, enter: bool = False) -> str:
    """Type text (any language) into the CapCut field that has keyboard focus inside CapCut (click it
    first with capcut_click), in the background."""
    h = _windows()[0][1]
    for ch in text:
        _post(h, WM_CHAR, ord(ch), 1, 0.01)
    if enter:
        capcut_key("enter")
    return f"typed {len(text)} chars"


@mcp.tool()
def capcut_key(combo: str, times: int = 1) -> str:
    """Press a key or chord inside CapCut in the background, e.g. "space", "delete", "ctrl+b", "ctrl+z",
    "left", "esc". times repeats it."""
    h = _windows()[0][1]
    keys = [_vk(k) for k in combo.replace(" ", "").split("+")]
    mods = [k for k in keys if k in (0x10, 0x11, 0x12)]
    # CapCut reads modifier state with GetKeyState, which posted messages don't change. Attach to CapCut's
    # input thread and set the modifier bits in that thread's key state only (not the global keyboard).
    tid, me = user32.GetWindowThreadProcessId(h, None), ctypes.windll.kernel32.GetCurrentThreadId()
    attached = bool(mods) and user32.AttachThreadInput(me, tid, True)
    state, saved = (ctypes.c_ubyte * 256)(), (ctypes.c_ubyte * 256)()
    try:
        for _ in range(times):
            if attached:
                user32.GetKeyboardState(saved)
                ctypes.memmove(state, saved, 256)
                for m in mods:
                    state[m] |= 0x80
                user32.SetKeyboardState(state)
            for k in keys:
                _post(h, WM_KEYDOWN, k, _lp_key(k), 0.02)
            if len(keys) == 1 and keys[0] in (0x0D, 0x20):
                _post(h, WM_CHAR, keys[0], 1, 0.02)
            time.sleep(0.15)  # let CapCut handle the key while the modifier bits are set
            for k in reversed(keys):
                _post(h, WM_KEYUP, k, _lp_key(k, True), 0.02)
            if attached:
                time.sleep(0.1)
                user32.SetKeyboardState(saved)
    finally:
        if attached:
            user32.AttachThreadInput(me, tid, False)
    return f"pressed {combo} x{times}"


# ---------------------------------------------------------------- app lifecycle

def _exe():
    p = LOCAL / "Apps" / "CapCut.exe"
    if not p.exists():
        raise RuntimeError(f"CapCut not found at {p}")
    return p


@mcp.tool()
def app_status() -> dict:
    """Is CapCut running, where is its window, where are the drafts, and which draft changed last."""
    w = _windows()
    root = _drafts_root()
    drafts = sorted((d for d in root.iterdir() if (d / "draft_content.json").exists()),
                    key=lambda d: d.stat().st_mtime, reverse=True) if root.exists() else []
    return {"running": _running(), "window": w[0][2] if w else None, "drafts_root": str(root),
            "last_modified_draft": drafts[0].name if drafts else None,
            "versions": sorted(p.name for p in (LOCAL / "Apps").iterdir() if p.is_dir())}


@mcp.tool()
def app_launch(timeout: float = 60) -> dict:
    """Start CapCut and wait for its window. It shows the home screen with the project list."""
    if not _windows():
        subprocess.Popen([str(_exe())], cwd=str(_exe().parent))
        end = time.time() + timeout
        while time.time() < end and not _windows():
            time.sleep(1)
        time.sleep(3)  # let the UI finish drawing
    return app_status()


@mcp.tool()
def app_close(timeout: float = 20) -> str:
    """Quit CapCut. First asks the window to close, which makes CapCut save the open project and go back
    to its home screen; then ends the process (CapCut stays in the tray otherwise)."""
    for _, h, _ in _windows():
        user32.PostMessageW(h, 0x0010, 0, 0)  # WM_CLOSE: editor saves and returns to home
    end = time.time() + timeout
    while time.time() < end and _running() and len(_windows()) > 1:
        time.sleep(1)
    time.sleep(3)  # let the save finish
    if _running():
        subprocess.run(["taskkill", "/IM", "CapCut.exe", "/F", "/T"], capture_output=True)
        time.sleep(2)
    return "closed" if not _running() else "could not close CapCut"


@mcp.tool()
def app_export_wait(path: str, timeout: float = 1800) -> dict:
    """Wait until an export file exists and its size stops changing. Start the export first: capcut_click
    the Export button, check the dialog with app_screenshot (it shows the "Export to" path), click Export.
    Returns size and ffprobe info."""
    p, end, last = Path(path), time.time() + timeout, -1
    while time.time() < end:
        if p.exists():
            size = p.stat().st_size
            if size == last and size > 0:
                return {"path": str(p), "bytes": size, **media_probe(str(p))}
            last = size
        time.sleep(3)
    return {"path": str(p), "error": "timeout", "exists": p.exists()}


# ---------------------------------------------------------------- drafts (JSON, CapCut closed)

_sessions: dict[str, cc.ScriptFile] = {}


def _drafts_root() -> Path:
    if os.environ.get("CAPCUT_DRAFTS"):
        return Path(os.environ["CAPCUT_DRAFTS"])
    cfg = LOCAL / "User Data" / "Config" / "globalSetting"
    if cfg.exists():
        m = re.search(r"currentCustomDraftPath=(.+)", cfg.read_text("utf-8", "ignore"))
        if m and m.group(1).strip():
            return Path(m.group(1).strip().replace("\\\\", "\\"))
    return LOCAL / "User Data" / "Projects" / "com.lveditor.draft"


def _dir(name) -> Path:
    d = _drafts_root() / name
    if not (d / "draft_content.json").exists():
        raise FileNotFoundError(f"no draft {name!r} in {_drafts_root()}")
    return d


def _content_files(d: Path) -> list[Path]:
    """Root draft_content.json plus the main timeline copy CapCut 9.x keeps under Timelines/."""
    files = [d / "draft_content.json"]
    pj = d / "Timelines" / "project.json"
    if pj.exists():
        main = json.loads(pj.read_text("utf-8")).get("main_timeline_id")
        t = d / "Timelines" / str(main) / "draft_content.json"
        if main and t.exists():
            files.append(t)
    return files


def _read(name) -> dict:
    newest = max(_content_files(_dir(name)), key=lambda f: f.stat().st_mtime)
    return json.loads(newest.read_text("utf-8"))


def _guard(force):
    if _running() and not force:
        raise RuntimeError("CapCut is running and overwrites drafts it has open - app_close first "
                           "(or force=True if the draft is certainly not open)")


def _backup(d: Path):
    bdir = d / "mcp_backups"
    bdir.mkdir(exist_ok=True)
    shutil.copy2(d / "draft_content.json", bdir / f"draft_content.{time.strftime('%Y%m%d-%H%M%S')}-{time.time_ns() // 1_000_000 % 1000:03d}.json")
    for old in sorted(bdir.glob("draft_content.*.json"))[:-10]:
        old.unlink()


def _write(name, data: dict, force=False):
    _guard(force)
    d = _dir(name)
    _backup(d)
    text = json.dumps(data, ensure_ascii=False)
    for f in _content_files(d):
        f.write_text(text, "utf-8")
    meta = d / "draft_meta_info.json"
    if meta.exists():
        m = json.loads(meta.read_text("utf-8"))
        m["tm_duration"] = data.get("duration", m.get("tm_duration"))
        meta.write_text(json.dumps(m, ensure_ascii=False), "utf-8")


@mcp.tool()
def draft_list() -> list[dict]:
    """Projects in the CapCut drafts folder, newest first."""
    root = _drafts_root()
    out = []
    for d in root.iterdir():
        f = d / "draft_content.json"
        if f.exists():
            out.append({"name": d.name, "modified": time.strftime("%Y-%m-%d %H:%M", time.localtime(f.stat().st_mtime))})
    return sorted(out, key=lambda x: x["modified"], reverse=True)


@mcp.tool()
def draft_info(name: str, track: int | None = None) -> dict:
    """Summary of a draft: canvas, fps, duration, tracks and their segments (seconds).
    track=N lists every segment of that track; otherwise at most 20 per track."""
    c = _read(name)
    by_id = {m["id"]: m for lst in c.get("materials", {}).values() if isinstance(lst, list)
             for m in lst if isinstance(m, dict) and "id" in m}
    tracks = []
    for i, t in enumerate(c.get("tracks", [])):
        if track is not None and i != track:
            continue
        segs = []
        for s in t.get("segments", [])[: None if track is not None else 20]:
            m = by_id.get(s.get("material_id"), {})
            label = m.get("material_name") or m.get("name") or ""
            if m.get("content"):
                try:
                    label = json.loads(m["content"]).get("text", label)
                except (ValueError, AttributeError):
                    pass
            tr = s.get("target_timerange", {})
            segs.append({"id": s["id"], "material": label[:60], "start": tr.get("start", 0) / US,
                         "duration": tr.get("duration", 0) / US})
        tracks.append({"index": i, "type": t.get("type"), "name": t.get("name", ""),
                       "segments": len(t.get("segments", [])), "items": segs})
    return {"name": name, "duration": c.get("duration", 0) / US, "fps": c.get("fps"),
            "canvas": [c.get("canvas_config", {}).get("width"), c.get("canvas_config", {}).get("height")],
            "markers": [{"title": m.get("title"), "start": m["time_range"]["start"] / US}
                        for m in (c.get("time_marks") or {}).get("mark_items", [])],
            "open_session": name in _sessions, "tracks": tracks}


@mcp.tool()
def draft_create(name: str, width: int = 1920, height: int = 1080, fps: int = 30) -> str:
    """Create a new empty project and open an edit session on it (add with draft_add_*, then draft_save)."""
    if (_drafts_root() / name).exists():
        raise FileExistsError(f"draft {name!r} already exists")
    _sessions[name] = cc.DraftFolder(str(_drafts_root())).create_draft(name, width, height, fps)
    return f"created {name}; session open"


def _session(name) -> cc.ScriptFile:
    if name not in _sessions:
        _sessions[name] = cc.DraftFolder(str(_drafts_root())).load_template(name)
    return _sessions[name]


def _put(s: cc.ScriptFile, seg, kind: cc.TrackType, track: str | None):
    """Add seg to `track`; with no track given, use the first mcp_<kind> track it fits on (new layer if none)."""
    taken = {t.name for t in getattr(s, "imported_tracks", [])}  # tracks already in a loaded project
    names = [track] if track else [n for n in [f"mcp_{kind.name}"] + [f"mcp_{kind.name}_{i}" for i in range(2, 50)]
                                   if n not in taken]
    for name in names:
        if name not in s.tracks:  # stack new tracks above existing ones of the same type
            s.add_track(kind, name, relative_index=sum(t.track_type == kind for t in s.tracks.values()))
        try:
            s.add_segment(seg, name)
            return name
        except cc.exceptions.SegmentOverlap:
            if track:
                raise
    raise RuntimeError("no free track")


def _hex(c):
    c = c.lstrip("#")
    return tuple(int(c[i:i + 2], 16) / 255 for i in (0, 2, 4))


ASSETS = {"filter": [cc.FilterType], "effect": [cc.VideoSceneEffectType, cc.VideoCharacterEffectType],
          "transition": [cc.TransitionType], "intro": [cc.IntroType], "outro": [cc.OutroType],
          "combo": [cc.GroupAnimationType], "text_intro": [cc.TextIntro], "text_outro": [cc.TextOutro],
          "text_loop": [cc.TextLoopAnim], "font": [cc.FontType], "mask": [cc.MaskType], "mix": [cc.MixModeType],
          "audio_effect": [cc.AudioSceneEffectType], "voice": [cc.ToneEffectType]}


def _norm(x):
    return re.sub(r"[\s_]+", "", str(x)).lower()


def _title(m):
    return getattr(m.value, "name", None) or m.name


@mcp.tool()
def asset_search(kind: str, query: str = "", limit: int = 40) -> list[dict]:
    """Search CapCut's built-in assets (real CapCut resource ids, ~5000). kind: filter | effect | transition |
    intro | outro | combo (clip animations) | text_intro | text_outro | text_loop | font | mask | mix (blend
    mode) | audio_effect | voice. Names are English or Chinese; empty query lists the first `limit`.
    Use the returned name in looks=["<kind>:<name>"] of draft_add_media / draft_add_text, or draft_add_global."""
    q = _norm(query)
    out = [{"name": m.name, "title": _title(m), "vip": getattr(m.value, "is_vip", False)}
           for E in ASSETS[kind] for m in E if q in _norm(m.name) or q in _norm(_title(m))]
    return out[:limit]


def _asset(kind, name):
    members = [m for E in ASSETS[kind] for m in E]
    n = _norm(name)
    hit = [m for m in members if n in (_norm(m.name), _norm(_title(m)))] or \
          [m for m in members if n in _norm(m.name) or n in _norm(_title(m))]
    if not hit:
        raise ValueError(f"no {kind} named {name!r} - try asset_search")
    return hit[0]


def _apply_looks(seg, looks, keyframes, fade_in, fade_out):
    """Looks must be attached before the segment is added (pycapcut registers materials on add)."""
    for look in looks or []:
        kind, _, rest = look.partition(":")
        name, _, param = rest.partition("@")
        a = _asset(kind, name)
        p = float(param) if param else None
        dur = f"{p}s" if p else None
        if kind == "filter":
            seg.add_filter(a, p if p is not None else 100.0)
        elif kind in ("effect", "audio_effect", "voice"):
            seg.add_effect(a)
        elif kind == "transition":
            seg.add_transition(a, duration=dur)
        elif kind in ("intro", "outro", "combo", "text_intro", "text_outro", "text_loop"):
            seg.add_animation(a, dur)
        elif kind == "mask":
            seg.add_mask(a, size=p if p is not None else 0.5)
        elif kind == "mix":
            seg.set_mix_mode(a)
        else:
            raise ValueError(f"look kind {kind!r} not usable on a clip")
    for k in keyframes or []:
        seg.add_keyframe(cc.KeyframeProperty[k["property"]], f"{k['time']}s", float(k["value"]))
    if fade_in or fade_out:
        seg.add_fade(f"{fade_in}s", f"{fade_out}s")


@mcp.tool()
def draft_add_media(name: str, path: str, start: float, duration: float | None = None,
                    source_start: float = 0, speed: float = 1.0, volume: float = 1.0,
                    x: float = 0, y: float = 0, scale: float = 1.0, alpha: float = 1.0,
                    track: str | None = None, looks: list[str] | None = None,
                    keyframes: list[dict] | None = None, fade_in: float = 0, fade_out: float = 0) -> str:
    """Add a video, image or audio file to the session (seconds). Existing tracks of a loaded draft
    can't take new clips, so new clips go on new tracks (default mcp_video / mcp_audio).
    x, y are canvas-relative (-1..1). duration defaults to the rest of the file. fade_* are volume fades.
    looks: assets from asset_search as "kind:name[@param]" - param is intensity for filter (0-100),
    seconds for transition/intro/outro/combo/text_*, size for mask. e.g. ["filter:BW 2@80",
    "transition:White Flash@0.5", "intro:<name>@1"]. A transition joins this clip to the next one.
    keyframes: [{"property": "alpha|scale_x|scale_y|uniform_scale|position_x|position_y|rotation|
    brightness|contrast|saturation|volume", "time": seconds from clip start, "value": number}]."""
    s = _session(name)
    is_audio = Path(path).suffix.lower() in {".mp3", ".wav", ".m4a", ".aac", ".flac", ".ogg"}
    mat = (cc.AudioMaterial if is_audio else cc.VideoMaterial)(path)
    photo = not is_audio and mat.material_type == "photo"
    if duration is None:
        duration = 5.0 if photo else (mat.duration / US - source_start) / speed
    src = cc.trange(f"{source_start}s", f"{duration * speed}s")
    tgt = cc.trange(f"{start}s", f"{duration}s")
    if is_audio:
        seg = cc.AudioSegment(mat, tgt, source_timerange=src, speed=speed, volume=volume)
        _apply_looks(seg, looks, keyframes, fade_in, fade_out)
        track = _put(s, seg, cc.TrackType.audio, track)
    else:
        if photo:
            src, speed = None, None
        seg = cc.VideoSegment(mat, tgt, source_timerange=src, speed=speed,
                              volume=volume, clip_settings=cc.ClipSettings(
                                  transform_x=x, transform_y=y, scale_x=scale, scale_y=scale, alpha=alpha))
        _apply_looks(seg, looks, keyframes, fade_in, fade_out)
        track = _put(s, seg, cc.TrackType.video, track)
    return f"added {Path(path).name} at {start}s for {duration:.2f}s on {track} (segment {seg.segment_id})"


@mcp.tool()
def draft_add_text(name: str, text: str, start: float, duration: float, size: float = 8.0,
                   color: str = "#FFFFFF", bold: bool = False, align: int = 1,
                   x: float = 0, y: float = -0.8, track: str | None = None, font: str | None = None,
                   looks: list[str] | None = None, keyframes: list[dict] | None = None) -> str:
    """Add a text segment to the session (seconds). align 0 left / 1 center / 2 right; y=-0.8 is a lower
    third. font: name from asset_search("font"). looks: text_intro / text_outro / text_loop animations."""
    s = _session(name)
    seg = cc.TextSegment(text, cc.trange(f"{start}s", f"{duration}s"), font=_asset("font", font) if font else None,
                         style=cc.TextStyle(size=size, color=_hex(color), bold=bold, align=align, auto_wrapping=True),
                         clip_settings=cc.ClipSettings(transform_x=x, transform_y=y))
    _apply_looks(seg, looks, keyframes, 0, 0)
    track = _put(s, seg, cc.TrackType.text, track)
    return f"added text segment {seg.segment_id} on {track}"


@mcp.tool()
def draft_add_global(name: str, kind: str, asset: str, start: float, duration: float,
                     intensity: float = 100.0) -> str:
    """Add a filter or effect on its own track, over everything below it from start for duration (seconds).
    kind: filter | effect; asset: name from asset_search."""
    s = _session(name)
    a, tr = _asset(kind, asset), cc.trange(f"{start}s", f"{duration}s")
    kt = cc.TrackType.filter if kind == "filter" else cc.TrackType.effect
    taken = {t.name for t in getattr(s, "imported_tracks", [])} | set(s.tracks)
    track = next(f"mcp_{kind}_{i}" for i in range(1, 100) if f"mcp_{kind}_{i}" not in taken)
    s.add_track(kt, track)
    if kind == "filter":
        s.add_filter(a, tr, track, intensity)
    else:
        s.add_effect(a, tr, track)
    return f"{kind} {_title(a)} on {track}"


@mcp.tool()
def draft_python(name: str, code: str) -> str:
    """Escape hatch: run Python against the open session with the full pycapcut API.
    In scope: cc (pycapcut), script (ScriptFile), trange, SEC. Set `result` to return a value.
    Example: script.add_filter(cc.FilterType.from_name("..."), cc.trange("0s","5s"))"""
    env = {"cc": cc, "script": _session(name), "trange": cc.trange, "SEC": cc.SEC, "result": None}
    exec(code, env)
    return repr(env["result"])


@mcp.tool()
def draft_save(name: str, force: bool = False) -> str:
    """Write the session to disk (backup kept in mcp_backups/, Timelines copy synced). Needs CapCut closed."""
    _guard(force)
    s = _sessions[name]
    d = _drafts_root() / name
    if (d / "draft_content.json").exists():
        _backup(d)
    s.save()
    files = _content_files(d)
    for f in files[1:]:
        shutil.copy2(files[0], f)
    meta = d / "draft_meta_info.json"
    if meta.exists():  # project list shows this duration
        m = json.loads(meta.read_text("utf-8"))
        m["tm_duration"] = s.duration
        meta.write_text(json.dumps(m, ensure_ascii=False), "utf-8")
    return f"saved {name} ({len(files)} file(s)); app_launch to see it"


@mcp.tool()
def draft_close_session(name: str) -> str:
    """Drop unsaved session edits."""
    _sessions.pop(name, None)
    return "closed"


def _walk(data, path):
    cur = data
    for p in [p for p in path.split(".") if p]:
        cur = cur[int(p)] if isinstance(cur, list) else cur[p]
    return cur


@mcp.tool()
def json_get(name: str, path: str = "", max_chars: int = 20000) -> str:
    """Read any part of draft_content.json by dotted path, e.g. "tracks.0.segments.2", "materials.texts".
    Use for fields no other tool exposes."""
    return json.dumps(_walk(_read(name), path), ensure_ascii=False)[:max_chars]


@mcp.tool()
def json_set(name: str, path: str, value_json: str, force: bool = False) -> str:
    """Set any field in draft_content.json (value is JSON text), e.g. path "tracks.0.segments.2.volume",
    value_json "0.5". Writes the file directly (backup kept); drops any open session for this draft."""
    data = _read(name)
    parent, _, key = path.rpartition(".")
    tgt = _walk(data, parent)
    tgt[int(key) if isinstance(tgt, list) else key] = json.loads(value_json)
    _write(name, data, force)
    _sessions.pop(name, None)
    return "ok"


@mcp.tool()
def draft_add_marker(name: str, time_s: float, title: str = "", duration_s: float = 0,
                     color: str = "#00c1cd", force: bool = False) -> str:
    """Add a timeline marker."""
    data = _read(name)
    tm = data.get("time_marks") or {"id": str(uuid.uuid4()).upper(), "mark_items": []}
    tm["mark_items"].append({"id": str(uuid.uuid4()).upper(), "color": color, "title": title,
                             "time_range": {"start": int(time_s * US), "duration": int(duration_s * US)}})
    data["time_marks"] = tm
    _write(name, data, force)
    _sessions.pop(name, None)
    return f"marker at {time_s}s"


@mcp.tool()
def draft_missing_media(name: str) -> list[str]:
    """Media paths referenced by the draft that don't exist on disk."""
    d, c = _dir(name), _read(name)
    out = []
    for kind in ("videos", "audios"):
        for m in c.get("materials", {}).get(kind, []):
            p = m.get("path", "")
            if not p:
                continue
            p = re.sub(r"^##_draftpath_placeholder_[^#]+_##", lambda _: str(d), p)
            if not Path(p).exists():
                out.append(p)
    return out


@mcp.tool()
def draft_relink(name: str, old_prefix: str, new_prefix: str, force: bool = False) -> str:
    """Replace a path prefix in every media path (moved media folder)."""
    data, n = _read(name), 0
    for kind in ("videos", "audios"):
        for m in data.get("materials", {}).get(kind, []):
            if m.get("path", "").startswith(old_prefix):
                m["path"] = new_prefix + m["path"][len(old_prefix):]
                n += 1
    _write(name, data, force)
    _sessions.pop(name, None)
    return f"relinked {n} media"


# ---------------------------------------------------------------- edit existing clips (raw JSON, any project)


def _seg(c, sid):
    sid = sid.lower().replace("seg:", "")
    hits = [(ti, si, sg) for ti, t in enumerate(c["tracks"]) for si, sg in enumerate(t.get("segments", []))
            if sg["id"].lower().replace("-", "").startswith(sid.replace("-", ""))]
    if len(hits) != 1:
        raise ValueError(f"segment {sid!r}: {'not found' if not hits else 'ambiguous, give more characters'}")
    return hits[0]


def _end(sg):
    return sg["target_timerange"]["start"] + sg["target_timerange"]["duration"]


def _check_track(t):
    segs = sorted(t["segments"], key=lambda g: g["target_timerange"]["start"])
    for a, b in zip(segs, segs[1:]):
        if _end(a) > b["target_timerange"]["start"]:
            raise ValueError(f"overlap on track {t.get('name') or t['type']}: {a['id'][:8]} and {b['id'][:8]}")
    t["segments"] = segs


def _finish(name, c, force):
    c["duration"] = max([_end(g) for t in c["tracks"] for g in t.get("segments", [])] or [0])
    _write(name, c, force)
    _sessions.pop(name, None)


def _mats_by_id(c):
    return {m["id"]: lst for lst in c["materials"].values() if isinstance(lst, list)
            for m in lst if isinstance(m, dict) and "id" in m}


@mcp.tool()
def seg_edit(name: str, segment: str, start: float | None = None, duration: float | None = None,
             source_start: float | None = None, track: int | None = None, volume: float | None = None,
             speed: float | None = None, x: float | None = None, y: float | None = None,
             scale: float | None = None, alpha: float | None = None, rotation: float | None = None,
             visible: bool | None = None, force: bool = False) -> dict:
    """Change any existing clip in any project (ids from draft_info; a unique prefix is enough).
    Seconds. start moves it, duration trims its tail, source_start slips which part of the media plays,
    track moves it to another track index of the same type, speed keeps the same media span (so the
    timeline length changes) unless duration is also given. x, y canvas-relative -1..1."""
    c = _read(name)
    ti, si, g = _seg(c, segment)
    tt, st = g["target_timerange"], g.get("source_timerange")
    if speed is not None:
        g["speed"] = speed
        for ref in g.get("extra_material_refs", []):
            for m in c["materials"].get("speeds", []):
                if m["id"] == ref:
                    m["speed"] = speed
        if st and duration is None:
            tt["duration"] = int(st["duration"] / speed)
    if start is not None:
        tt["start"] = int(start * US)
    if duration is not None:
        tt["duration"] = int(duration * US)
    if st:
        if source_start is not None:
            st["start"] = int(source_start * US)
        st["duration"] = int(tt["duration"] * g.get("speed", 1.0))
    if volume is not None:
        g["volume"] = volume
    clip = g.get("clip") or {}
    if x is not None:
        clip["transform"]["x"] = x
    if y is not None:
        clip["transform"]["y"] = y
    if scale is not None:
        clip["scale"] = {"x": scale, "y": scale}
        if "uniform_scale" in g:
            g["uniform_scale"]["value"] = scale
    if alpha is not None:
        clip["alpha"] = alpha
    if rotation is not None:
        clip["rotation"] = rotation
    if visible is not None:
        g["visible"] = visible
    if track is not None and track != ti:
        dst = c["tracks"][track]
        if dst["type"] != c["tracks"][ti]["type"]:
            raise ValueError(f"track {track} is {dst['type']}, clip is {c['tracks'][ti]['type']}")
        c["tracks"][ti]["segments"].pop(si)
        dst["segments"].append(g)
        ti = track
    _check_track(c["tracks"][ti])
    _finish(name, c, force)
    return {"id": g["id"], "track": ti, "start": tt["start"] / US, "duration": tt["duration"] / US}


@mcp.tool()
def seg_split(name: str, segment: str, at: float, force: bool = False) -> dict:
    """Cut a clip in two at timeline time `at` (seconds). Returns both ids. Keyframes stay on the first part."""
    c = _read(name)
    ti, si, g = _seg(c, segment)
    tt = g["target_timerange"]
    cut = int(at * US) - tt["start"]
    if not 0 < cut < tt["duration"]:
        raise ValueError(f"{at}s is not inside the clip ({tt['start'] / US}s - {_end(g) / US}s)")
    b = json.loads(json.dumps(g))
    b["id"] = str(uuid.uuid4()).upper()
    lists = _mats_by_id(c)
    refs = []
    for ref in b.get("extra_material_refs", []):  # each part gets its own speed/canvas/... records
        lst = lists.get(ref)
        if lst is None:
            refs.append(ref)
            continue
        m = json.loads(json.dumps(next(x for x in lst if x["id"] == ref)))
        m["id"] = str(uuid.uuid4()).upper()
        lst.append(m)
        refs.append(m["id"])
    b["extra_material_refs"], b["keyframe_refs"], b["common_keyframes"] = refs, [], []
    speed = g.get("speed", 1.0)
    b["target_timerange"] = {"start": tt["start"] + cut, "duration": tt["duration"] - cut}
    tt["duration"] = cut
    if g.get("source_timerange"):
        ss = g["source_timerange"]
        b["source_timerange"] = {"start": ss["start"] + int(cut * speed), "duration": ss["duration"] - int(cut * speed)}
        ss["duration"] = int(cut * speed)
    c["tracks"][ti]["segments"].insert(si + 1, b)
    _finish(name, c, force)
    return {"first": g["id"], "second": b["id"]}


@mcp.tool()
def seg_delete(name: str, segments: list[str], ripple: bool = False, force: bool = False) -> str:
    """Delete clips. ripple=True closes the gap by pulling later clips on the same track left."""
    c = _read(name)
    for sid in segments:
        ti, si, g = _seg(c, sid)
        segs = c["tracks"][ti]["segments"]
        segs.pop(si)
        if ripple:
            for o in segs:
                if o["target_timerange"]["start"] >= _end(g):
                    o["target_timerange"]["start"] -= g["target_timerange"]["duration"]
    _finish(name, c, force)
    return f"deleted {len(segments)}"


# ---------------------------------------------------------------- media (ffmpeg)

@mcp.tool()
def media_probe(path: str) -> dict:
    """Duration, size, codecs, resolution and fps of a media file."""
    j = json.loads(subprocess.run([FFPROBE, "-v", "error", "-show_format", "-show_streams", "-of", "json", path],
                                  capture_output=True, text=True, check=True).stdout)
    v = next((s for s in j["streams"] if s["codec_type"] == "video"), {})
    a = next((s for s in j["streams"] if s["codec_type"] == "audio"), {})
    return {"duration": float(j["format"].get("duration", 0)), "bytes": int(j["format"].get("size", 0)),
            "video": v and {"codec": v.get("codec_name"), "size": [v.get("width"), v.get("height")],
                            "fps": v.get("avg_frame_rate")},
            "audio": a and {"codec": a.get("codec_name"), "rate": a.get("sample_rate")}}


def _ff(args):
    return subprocess.run([FFMPEG, "-hide_banner", "-nostats", *args, "-f", "null", "-"],
                          capture_output=True, text=True).stderr


@mcp.tool()
def media_scenes(path: str, threshold: float = 0.3) -> list[float]:
    """Scene-cut times (seconds) in a video."""
    err = _ff(["-i", path, "-vf", f"select='gt(scene,{threshold})',showinfo", "-an"])
    return [round(float(t), 3) for t in re.findall(r"pts_time:([\d.]+)", err)]


@mcp.tool()
def media_silence(path: str, noise_db: float = -35, min_s: float = 0.5) -> list[list[float]]:
    """Silent stretches [start, end] in seconds."""
    err = _ff(["-i", path, "-af", f"silencedetect=n={noise_db}dB:d={min_s}", "-vn"])
    starts = [float(x) for x in re.findall(r"silence_start: ([\d.]+)", err)]
    ends = [float(x) for x in re.findall(r"silence_end: ([\d.]+)", err)]
    return [[s, e] for s, e in zip(starts, ends + [None] * len(starts))]


@mcp.tool()
def media_frame(path: str, time_s: float = 0, width: int = 960) -> Image:
    """One frame of a media file, to see source footage without CapCut."""
    out = subprocess.run([FFMPEG, "-v", "error", "-ss", str(time_s), "-i", path, "-frames:v", "1",
                          "-vf", f"scale={width}:-2", "-f", "image2pipe", "-vcodec", "png", "-"],
                         capture_output=True, check=True).stdout
    return Image(data=out, format="png")


def main():
    mcp.run()


if __name__ == "__main__":
    main()
