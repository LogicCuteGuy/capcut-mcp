# capcut-mcp

An [MCP](https://modelcontextprotocol.io) server that lets an AI assistant such as Claude control
**CapCut PC** on Windows:

- **Live, in the background.** It sees the CapCut window and clicks, types and drags inside it without
  touching your real mouse, keyboard or focus. CapCut can stay behind other windows while you keep
  working.
- **By file.** It builds and edits CapCut projects directly, using about 5,000 built-in CapCut assets:
  filters, effects, transitions, animations and fonts.

> Unofficial. Not affiliated with or endorsed by CapCut or ByteDance. Tested on CapCut PC 9.9 for Windows.

## What it can do

| | |
|---|---|
| See CapCut | Screenshot of CapCut's windows (including menus and dialogs), even when it is behind other windows |
| Edit live | Click buttons, clips and tabs; type in search boxes; drag the playhead and clip edges; use right-click menus; apply clip animations |
| Export | Start an export from the Export dialog and wait for the finished MP4 |
| Build projects | New project, add video/image/audio, text with fonts, filters, effects, transitions, animations, keyframes, fades, markers |
| Edit existing projects | Move, trim, split, delete clips; change speed, volume, position, scale, opacity; relink missing media; any JSON field |
| Media helpers | Probe files, find scene cuts and silences, grab a frame (ffmpeg) |

The full list is in [docs/TOOLS.md](docs/TOOLS.md). [docs/HOW-IT-WORKS.md](docs/HOW-IT-WORKS.md)
explains how it works and its limits.

## Requirements

- Windows 10/11 and CapCut PC 9.x
- Python 3.10+
- [ffmpeg](https://ffmpeg.org) on `PATH` (only for the `media_*` tools and the self-check)

## Install

### With uv (recommended)

[uv](https://docs.astral.sh/uv/) installs and runs it in its own environment, with no clone and no
`pip install`:

```
claude mcp add capcut -s user -- uvx --from git+https://github.com/LogicCuteGuy/capcut-mcp capcut-mcp
```

Claude Desktop: add this to `%APPDATA%\Claude\claude_desktop_config.json`:

```json
{
  "mcpServers": {
    "capcut": {
      "command": "uvx",
      "args": ["--from", "git+https://github.com/LogicCuteGuy/capcut-mcp", "capcut-mcp"]
    }
  }
}
```

To update to the latest version, run `uvx --refresh --from git+https://github.com/LogicCuteGuy/capcut-mcp capcut-mcp`
once, or add `--refresh` to the args.

### With pip

```
git clone https://github.com/LogicCuteGuy/capcut-mcp
cd capcut-mcp
pip install -r requirements.txt
python test_server.py        # self-check in a temp folder; your projects are not touched
claude mcp add capcut -s user -- python C:\path\to\capcut-mcp\server.py
```

## How to use it

**Live (CapCut open):** "In CapCut, split the selected clip at 3 seconds and add a Fade In animation."
The assistant takes a screenshot of CapCut, finds the controls, and acts in the background.

**By file:** "Make a 1080p project with intro.mp4, a title 'Day 1' in AlexBrush, a White Flash
transition, then main.mp4." The assistant closes CapCut, writes the project and reopens CapCut. You click
the project, which is at the top of the list.

## Limits

- Keyboard shortcuts don't work in the background. The toolbar buttons and right-click menu do the same
  jobs.
- Dragging assets from CapCut's left panel onto the timeline needs the real mouse. Add those assets by
  file instead.
- File edits need CapCut closed, because CapCut overwrites projects it has open. The server refuses to
  write while CapCut runs and keeps backups in `<project>/mcp_backups/`.
- CapCut can't be told to open a specific project, so you click it once.
- Animations with Chinese names in the asset list come from Jianying (CapCut's Chinese version) and show
  as "Animation loss" in CapCut.

## Credits

Project editing uses [pycapcut](https://github.com/GuanYixuan/pyCapCut) by GuanYixuan.

## License

[MIT](LICENSE)
