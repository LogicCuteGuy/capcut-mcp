# How it works

CapCut PC has no public API. This server combines two routes that need no private access, and both are
verified on CapCut 9.9 for Windows.

## 1. Live control: posting messages to CapCut's window

`capcut_click`, `capcut_drag`, `capcut_type`, `capcut_scroll` and `capcut_key` post Win32 messages
(`WM_LBUTTONDOWN`, `WM_MOUSEMOVE`, `WM_CHAR`, ...) straight to CapCut's window handle. The real cursor,
keyboard and focus are never used, so CapCut can stay behind other windows while it is driven and the
user can keep working.

`app_screenshot` captures with `PrintWindow(hwnd, PW_RENDERFULLCONTENT)`, which also works when CapCut is
covered by other windows. CapCut's menus and dialogs need extra handling:

- **Separate windows.** Every menu and dialog is its own layered top-level window, and dialogs such as
  Export are not titled "CapCut". So windows are found by CapCut's process id.
- **Black background.** A layered popup's see-through area captures as pure black, because alpha is always
  255. Pure black is treated as transparent when the popups are drawn over the main window.
- **Odd placement.** Context menus open at the *real* cursor position, which can be on another monitor,
  and sometimes sit behind the main window in z-order. The screenshot covers every CapCut window wherever
  it is, and a click goes to whichever popup is drawn under that point in the last screenshot.

What doesn't work in the background, and why:

| Thing | Reason | Use instead |
|---|---|---|
| Keyboard shortcuts (Ctrl+B, ...) | Qt fires shortcuts only when its window is really active. Posting `WM_ACTIVATE` and setting the thread's key state were both tried. | Toolbar buttons and right-click menu items |
| Dragging assets from the left panel to the timeline | Qt uses OLE drag-and-drop, which follows the real mouse | Add by file, or apply clip looks from the right-hand panel |
| Hover-only "+" buttons on assets | Hover follows the real cursor | Same as above |

## 2. Editing by file: CapCut drafts

A CapCut project is a folder holding `draft_content.json`, which uses microsecond times. The server
edits it with [pycapcut](https://github.com/GuanYixuan/pyCapCut) and with direct JSON operations:

- **New content.** `draft_add_media`, `draft_add_text` and `draft_add_global` use pycapcut, including
  about 5,000 built-in CapCut asset ids found through `asset_search`. Animations with Chinese names come
  from Jianying, CapCut's Chinese version, and show as "Animation loss" in CapCut. Filters, transitions,
  effects and fonts work.
- **Existing clips.** `seg_edit`, `seg_split` and `seg_delete` edit the JSON directly, because pycapcut
  cannot change tracks that are already in a project. Split copies each referenced material (speed,
  canvas, ...) with new ids.
- **Any field.** `json_get` / `json_set`, and `draft_python` for the full pycapcut API.

Rules:
- CapCut overwrites a project it has open, so writes are refused while CapCut runs. Close it with
  `app_close` first. `force=True` overrides the refusal for projects that are certainly not open.
- Every write keeps a backup in `<project>/mcp_backups/` (the last 10).
- CapCut 9.x keeps the main timeline twice: `draft_content.json` and
  `Timelines/<main_timeline_id>/draft_content.json`. Both are written.
- The drafts folder comes from `currentCustomDraftPath` in
  `%LOCALAPPDATA%\CapCut\User Data\Config\globalSetting`, from the env var `CAPCUT_DRAFTS`, or from
  CapCut's default folder.

## What this server deliberately doesn't use

CapCut 9.9 ships an internal editor CLI for its own Omni Agent, which works over a named pipe. That pipe
requires a token that CapCut issues only to its agent. This server doesn't extract, copy or forward that
token.
