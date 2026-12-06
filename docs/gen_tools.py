"""Regenerate docs/TOOLS.md from the tool descriptions in server.py: python docs/gen_tools.py"""
import sys
from pathlib import Path

root = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(root))
import server  # noqa: E402

out = ["# Tool reference", "", "Generated from `server.py` by `python docs/gen_tools.py`. Times are seconds.", ""]
for t in sorted(server.mcp._tool_manager.list_tools(), key=lambda t: t.name):
    props = t.parameters.get("properties", {})
    req = set(t.parameters.get("required", []))
    args = ", ".join(f"`{k}`" + ("" if k in req else "?") for k in props)
    out += [f"## `{t.name}`", "", f"Arguments: {args or 'none'}", "", " ".join(t.description.split()), ""]
(root / "docs" / "TOOLS.md").write_text("\n".join(out), encoding="utf-8")
print("wrote docs/TOOLS.md")
