"""Self-check for the draft + media layers. Uses a temp drafts folder; never touches real projects."""
import json, os, subprocess, tempfile
from pathlib import Path

tmp = Path(tempfile.mkdtemp(prefix="capcut_mcp_test_"))
os.environ["CAPCUT_DRAFTS"] = str(tmp)
import server as s  # noqa: E402  (reads CAPCUT_DRAFTS at call time)

clip = tmp / "clip.mp4"
subprocess.run([s.FFMPEG, "-v", "error", "-f", "lavfi", "-i", "testsrc=size=640x360:rate=30:duration=3",
                "-f", "lavfi", "-i", "sine=duration=3", "-shortest", "-pix_fmt", "yuv420p", str(clip)], check=True)

assert s.media_probe(str(clip))["duration"] > 2.9
s.draft_create("MCP_TEST", 1920, 1080, 30)
s.draft_add_media("MCP_TEST", str(clip), start=0)
s.draft_add_media("MCP_TEST", str(clip), start=1, duration=1.5, scale=0.4, x=0.5, y=0.5)  # PIP on a new track
s.draft_add_text("MCP_TEST", "สวัสดี hello", start=0.5, duration=2)
s.draft_save("MCP_TEST", force=True)

info = s.draft_info("MCP_TEST")
types = [t["type"] for t in info["tracks"]]
assert types.count("video") == 2 and "text" in types, types
assert abs(info["duration"] - 3) < 0.01, info["duration"]
pip = next(t for t in info["tracks"] if t["type"] == "video" and t["items"][0]["start"] == 1)
assert pip["items"][0]["duration"] == 1.5

s.draft_add_marker("MCP_TEST", 1.0, "check", force=True)
assert s.draft_info("MCP_TEST")["markers"][0]["title"] == "check"
s.json_set("MCP_TEST", "tracks.0.segments.0.volume", "0.25", force=True)
assert json.loads(s.json_get("MCP_TEST", "tracks.0.segments.0.volume")) == 0.25
assert len(list((tmp / "MCP_TEST" / "mcp_backups").glob("*.json"))) >= 2
assert s.draft_missing_media("MCP_TEST") == []
s.draft_relink("MCP_TEST", str(tmp), "Z:\\nowhere", force=True)
assert len(s.draft_missing_media("MCP_TEST")) >= 1
assert s.media_silence(str(clip)) == []
s.draft_close_session("MCP_TEST")  # reload from disk: existing tracks become imported
s.draft_add_text("MCP_TEST", "second", start=0, duration=1)
s.draft_save("MCP_TEST", force=True)
names = [t["name"] for t in s.draft_info("MCP_TEST")["tracks"]]
assert len(names) == len(set(names)), names
assert any(a["title"] == "White Flash" for a in s.asset_search("transition", "white flash"))
s.draft_add_media("MCP_TEST", str(clip), start=0, duration=1, looks=["filter:BW 2@50", "transition:White Flash@0.5"],
                  keyframes=[{"property": "alpha", "time": 0, "value": 0}])
s.draft_add_global("MCP_TEST", "filter", "BW 2", 0, 2)
s.draft_save("MCP_TEST", force=True)
m = s._read("MCP_TEST")["materials"]
assert m["transitions"] and len(m["effects"]) >= 2, {k: len(v) for k, v in m.items() if isinstance(v, list)}
# edit existing clips through raw JSON
base = next(t for t in s.draft_info("MCP_TEST")["tracks"] if t["name"] == "mcp_video")
sid = base["items"][0]["id"]
parts = s.seg_split("MCP_TEST", sid[:8], 1.0, force=True)
t0 = next(t for t in s.draft_info("MCP_TEST")["tracks"] if t["name"] == "mcp_video")
assert [(i["start"], i["duration"]) for i in t0["items"]] == [(0, 1), (1, 2)], t0["items"]
src2 = json.loads(s.json_get("MCP_TEST", f"tracks.{t0['index']}.segments.1.source_timerange"))
assert src2 == {"start": 1_000_000, "duration": 2_000_000}, src2
r = s.seg_edit("MCP_TEST", parts["second"], speed=2.0, volume=0.5, x=0.3, force=True)
assert r["duration"] == 1.0, r  # 2s of media at 2x
s.seg_delete("MCP_TEST", [parts["first"]], ripple=True, force=True)
t0 = next(t for t in s.draft_info("MCP_TEST")["tracks"] if t["name"] == "mcp_video")
assert [(i["start"], i["duration"]) for i in t0["items"]] == [(0, 1)], t0["items"]
try:
    s.seg_edit("MCP_TEST", parts["second"], start=1.2, track=next(
        t["index"] for t in s.draft_info("MCP_TEST")["tracks"] if t["name"] == "mcp_video_2"), force=True)
    raise AssertionError("overlap not caught")
except ValueError as e:
    assert "overlap" in str(e)
print("OK", tmp)
