from pathlib import Path

src = Path(__file__).resolve().parent / "balatro_offline.html"
out = src.with_name("balatro_offline_debug.html")
h = src.read_text(encoding="utf-8")

DBG = r"""
window.__dbgLog = [];
window.__dbg = function (m) {
  try {
    __dbgLog.push(m);
    var d = document.getElementById("__dbgbox");
    if (!d) {
      d = document.createElement("pre"); d.id = "__dbgbox";
      d.style.cssText = "position:fixed;left:0;bottom:0;max-width:100%;max-height:40vh;overflow:auto;margin:0;padding:4px;background:rgba(0,0,0,.8);color:#0f0;font:11px monospace;z-index:2147483647;white-space:pre-wrap;pointer-events:none";
      (document.body || document.documentElement).appendChild(d);
    }
    d.textContent = __dbgLog.slice(-25).join("\n");
  } catch (e) {}
};
window.addEventListener("error", function (e) { __dbg("ERR " + e.message); });
"""

patches = [
    ("<script>\n(function () {", "<script>" + DBG + "\n(function () {"),
    ("function lookup(u, base) {", "function lookup(u, base) { try { __dbg('req ' + String(u).slice(0, 90)); } catch (e) {}"),
    ("win.__off = 1;", "win.__off = 1; win.addEventListener('error', function (e) { __dbg('GAME ERR ' + e.message); }); win.addEventListener('unhandledrejection', function (e) { __dbg('GAME REJ ' + ((e.reason && e.reason.message) || e.reason)); });"),
]
for old, new in patches:
    if h.count(old) != 1:
        raise SystemExit(f"Patch target not found exactly once: {old[:40]!r}")
    h = h.replace(old, new)

out.write_text(h, encoding="utf-8")
print("Wrote", out.name)