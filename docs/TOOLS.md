# Tool reference

Generated from `server.py` by `python docs/gen_tools.py`. Times are seconds.

## `app_close`

Arguments: `timeout`?

Quit CapCut. First asks the window to close, which makes CapCut save the open project and go back to its home screen; then ends the process (CapCut stays in the tray otherwise).

## `app_export_wait`

Arguments: `path`, `timeout`?

Wait until an export file exists and its size stops changing. Start the export first: capcut_click the Export button, check the dialog with app_screenshot (it shows the "Export to" path), click Export. Returns size and ffprobe info.

## `app_launch`

Arguments: `timeout`?

Start CapCut and wait for its window. It shows the home screen with the project list.

## `app_screenshot`

Arguments: `max_width`?

Picture of CapCut, captured from its own windows: works when CapCut is behind other windows and never moves focus, the mouse or the keyboard. Open menus, dialogs and popups are drawn on top, as on screen.

## `app_status`

Arguments: none

Is CapCut running, where is its window, where are the drafts, and which draft changed last.

## `asset_search`

Arguments: `kind`, `query`?, `limit`?

Search CapCut's built-in assets (real CapCut resource ids, ~5000). kind: filter | effect | transition | intro | outro | combo (clip animations) | text_intro | text_outro | text_loop | font | mask | mix (blend mode) | audio_effect | voice. Names are English or Chinese; empty query lists the first `limit`. Use the returned name in looks=["<kind>:<name>"] of draft_add_media / draft_add_text, or draft_add_global.

## `capcut_click`

Arguments: `x`, `y`, `button`?, `double`?, `modifier`?

Click inside CapCut at (x, y) of the last app_screenshot image, in the background (no real mouse, no focus change). button: left | right. modifier: "" | "ctrl" | "shift" (multi-select).

## `capcut_drag`

Arguments: `x1`, `y1`, `x2`, `y2`, `steps`?

Drag inside CapCut in the background (playhead, clip edges, clips along a track, sliders). Image coordinates of the last app_screenshot.

## `capcut_key`

Arguments: `combo`, `times`?

Press a key or chord inside CapCut in the background, e.g. "space", "delete", "ctrl+b", "ctrl+z", "left", "esc". times repeats it.

## `capcut_scroll`

Arguments: `x`, `y`, `clicks`?, `modifier`?

Mouse wheel inside CapCut at (x, y), in the background. clicks < 0 scrolls down. modifier "ctrl" zooms the timeline, "shift" scrolls it sideways.

## `capcut_type`

Arguments: `text`, `enter`?

Type text (any language) into the CapCut field that has keyboard focus inside CapCut (click it first with capcut_click), in the background.

## `draft_add_global`

Arguments: `name`, `kind`, `asset`, `start`, `duration`, `intensity`?

Add a filter or effect on its own track, over everything below it from start for duration (seconds). kind: filter | effect; asset: name from asset_search.

## `draft_add_marker`

Arguments: `name`, `time_s`, `title`?, `duration_s`?, `color`?, `force`?

Add a timeline marker.

## `draft_add_media`

Arguments: `name`, `path`, `start`, `duration`?, `source_start`?, `speed`?, `volume`?, `x`?, `y`?, `scale`?, `alpha`?, `track`?, `looks`?, `keyframes`?, `fade_in`?, `fade_out`?

Add a video, image or audio file to the session (seconds). Existing tracks of a loaded draft can't take new clips, so new clips go on new tracks (default mcp_video / mcp_audio). x, y are canvas-relative (-1..1). duration defaults to the rest of the file. fade_* are volume fades. looks: assets from asset_search as "kind:name[@param]" - param is intensity for filter (0-100), seconds for transition/intro/outro/combo/text_*, size for mask. e.g. ["filter:BW 2@80", "transition:White Flash@0.5", "intro:<name>@1"]. A transition joins this clip to the next one. keyframes: [{"property": "alpha|scale_x|scale_y|uniform_scale|position_x|position_y|rotation| brightness|contrast|saturation|volume", "time": seconds from clip start, "value": number}].

## `draft_add_text`

Arguments: `name`, `text`, `start`, `duration`, `size`?, `color`?, `bold`?, `align`?, `x`?, `y`?, `track`?, `font`?, `looks`?, `keyframes`?

Add a text segment to the session (seconds). align 0 left / 1 center / 2 right; y=-0.8 is a lower third. font: name from asset_search("font"). looks: text_intro / text_outro / text_loop animations.

## `draft_close_session`

Arguments: `name`

Drop unsaved session edits.

## `draft_create`

Arguments: `name`, `width`?, `height`?, `fps`?

Create a new empty project and open an edit session on it (add with draft_add_*, then draft_save).

## `draft_info`

Arguments: `name`, `track`?

Summary of a draft: canvas, fps, duration, tracks and their segments (seconds). track=N lists every segment of that track; otherwise at most 20 per track.

## `draft_list`

Arguments: none

Projects in the CapCut drafts folder, newest first.

## `draft_missing_media`

Arguments: `name`

Media paths referenced by the draft that don't exist on disk.

## `draft_python`

Arguments: `name`, `code`

Escape hatch: run Python against the open session with the full pycapcut API. In scope: cc (pycapcut), script (ScriptFile), trange, SEC. Set `result` to return a value. Example: script.add_filter(cc.FilterType.from_name("..."), cc.trange("0s","5s"))

## `draft_relink`

Arguments: `name`, `old_prefix`, `new_prefix`, `force`?

Replace a path prefix in every media path (moved media folder).

## `draft_save`

Arguments: `name`, `force`?

Write the session to disk (backup kept in mcp_backups/, Timelines copy synced). Needs CapCut closed.

## `json_get`

Arguments: `name`, `path`?, `max_chars`?

Read any part of draft_content.json by dotted path, e.g. "tracks.0.segments.2", "materials.texts". Use for fields no other tool exposes.

## `json_set`

Arguments: `name`, `path`, `value_json`, `force`?

Set any field in draft_content.json (value is JSON text), e.g. path "tracks.0.segments.2.volume", value_json "0.5". Writes the file directly (backup kept); drops any open session for this draft.

## `media_frame`

Arguments: `path`, `time_s`?, `width`?

One frame of a media file, to see source footage without CapCut.

## `media_probe`

Arguments: `path`

Duration, size, codecs, resolution and fps of a media file.

## `media_scenes`

Arguments: `path`, `threshold`?

Scene-cut times (seconds) in a video.

## `media_silence`

Arguments: `path`, `noise_db`?, `min_s`?

Silent stretches [start, end] in seconds.

## `seg_delete`

Arguments: `name`, `segments`, `ripple`?, `force`?

Delete clips. ripple=True closes the gap by pulling later clips on the same track left.

## `seg_edit`

Arguments: `name`, `segment`, `start`?, `duration`?, `source_start`?, `track`?, `volume`?, `speed`?, `x`?, `y`?, `scale`?, `alpha`?, `rotation`?, `visible`?, `force`?

Change any existing clip in any project (ids from draft_info; a unique prefix is enough). Seconds. start moves it, duration trims its tail, source_start slips which part of the media plays, track moves it to another track index of the same type, speed keeps the same media span (so the timeline length changes) unless duration is also given. x, y canvas-relative -1..1.

## `seg_split`

Arguments: `name`, `segment`, `at`, `force`?

Cut a clip in two at timeline time `at` (seconds). Returns both ids. Keyframes stay on the first part.
