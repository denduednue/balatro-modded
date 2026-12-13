import base64, json, mimetypes
from pathlib import Path
from urllib.parse import quote, unquote

BASE = Path(__file__).resolve().parent
SITE = BASE / "downloaded_files"
API = BASE / "api_cache"
OUT = BASE / "Single-File.html"
MANAGER = "/games/balatromodded/main/index.html"
SKIP_SUFFIX = (".py", ".pyc", ".pem")

mimetypes.add_type("text/javascript", ".js")
mimetypes.add_type("text/javascript", ".mjs")
mimetypes.add_type("application/wasm", ".wasm")

if not (SITE / MANAGER.lstrip("/")).exists():
    raise SystemExit(f"Missing {MANAGER} under downloaded_files")
for need in ("games/balatromodded/play.html", "games/balatromodded/web-mod-runtime.js"):
    if not (SITE / need).exists():
        print("WARNING: missing", need)

b64 = lambda b: base64.b64encode(b).decode()
norm = lambda p: quote(unquote(p), safe="/?&=!'()*-._~:,")
norm_at = lambda p: quote(unquote(p), safe="/?&=!'()*-._~:,@")

def rewrite_manager_downloads(path, content):
    if path != "games/balatromodded/_app/immutable/chunks/Cn8N4q6l.js":
        return content
    source = content.decode("utf-8")
    old = """let e = s[d++].path, t = `https://raw.githubusercontent.com/${encodeURIComponent(n.owner)}/${encodeURIComponent(n.repo)}/${encodeURIComponent(i)}/${e.split(`/`).map(encodeURIComponent).join(`/`)}`, r = await fetch(t);
            if (!r.ok) throw Error(`Could not download ${e}`);
            u.file(e, await r.arrayBuffer());"""
    new = """let entry = s[d++], e = entry.path, t = `https://api.github.com/repos/${encodeURIComponent(n.owner)}/${encodeURIComponent(n.repo)}/git/blobs/${entry.sha}`, r = await fetch(t);
            if (!r.ok) throw Error(`Could not download ${e} (${r.status})`);
            let blob = await r.json();
            if (blob.encoding !== "base64" || typeof blob.content !== "string") throw Error(`Could not decode ${e} from the GitHub API`);
            let binary = atob(blob.content.replace(/\\s/g, "")), bytes = new Uint8Array(binary.length);
            for (let j = 0; j < binary.length; j++) bytes[j] = binary.charCodeAt(j);
            u.file(e, bytes);"""
    if source.count(old) != 1:
        raise SystemExit("Could not uniquely locate the mod download code in the manager bundle")
    source = source.replace(old, new, 1)
    # "Launch Vanilla" pointed at /games/balatro/, which is not part of the offline copy. Use the bundled
    # game with every mod disabled (the runtime's safe-mode flag) instead.
    van_old = "window.location.assign($() === `vanilla` ? `/games/balatro/index.html` : `/games/balatromodded/play.html`)"
    van_new = "($() === `vanilla` && sessionStorage.setItem(`balatro-web-safe-mode`, `1`), window.location.assign(`/games/balatromodded/play.html`))"
    if source.count(van_old) != 1:
        raise SystemExit("Could not uniquely locate the launch code in the manager bundle")
    return source.replace(van_old, van_new, 1).encode("utf-8")

files = {}
for f in SITE.rglob("*"):
    if not f.is_file() or f.suffix.lower() in SKIP_SUFFIX:
        continue
    rel = f.relative_to(SITE).as_posix()
    if any(part.startswith(".") for part in rel.split("/")):
        continue
    content = rewrite_manager_downloads(rel, f.read_bytes())
    files["/" + rel] = [mimetypes.guess_type(f.name)[0] or "application/octet-stream", b64(content)]

entries, keys = [], {}
for m in sorted(API.glob("*.meta.json")):
    meta = json.loads(m.read_text(encoding="utf-8"))
    body = API / (m.name[: -len(".meta.json")] + ".body")
    if not body.exists():
        continue
    idx = len(entries)
    entries.append([meta["status"], meta["ctype"], b64(body.read_bytes())])
    p = meta["path"]
    for k in {p, norm(p), norm_at(p)}:
        keys.setdefault(k, idx)
    if p.split("?")[0] == "/api/bmi/mods" and "cursor" not in p:
        keys.setdefault("__list", idx)

data = json.dumps({"manager": MANAGER, "files": files, "api": {"entries": entries, "keys": keys}},
                  separators=(",", ":")).replace("<", "\\u003c")

RUNTIME = r"""
(function () {
"use strict";
// document.open() erases window event listeners but keeps window properties. JSZip's setImmediate
// shim (installed by the manager bundle) listens for window "message" events, so after the manager is
// replaced by the game page that shim silently never fires again and every JSZip call hangs.
// MessageChannel ports are not erased by document.open(), so provide a shim that survives it.
(function () {
  try {
    const ch = new MessageChannel(), q = new Map(); let id = 0;
    ch.port1.onmessage = e => { const f = q.get(e.data); if (f) { q.delete(e.data); f(); } };
    window.setImmediate = function (fn) {
      const a = Array.prototype.slice.call(arguments, 1);
      if (typeof fn !== "function") fn = new Function("" + fn);
      const h = ++id; q.set(h, () => fn.apply(undefined, a)); ch.port2.postMessage(h); return h;
    };
    window.clearImmediate = h => { q.delete(h); };
  } catch (e) { console.warn("[offline] setImmediate shim failed", e); }
})();
const D = JSON.parse(document.getElementById("vfs").textContent);
const FILES = D.files, AE = D.api.entries, AK = D.api.keys, MANAGER = D.manager;
const FAKE = "https://truffled.offline", REAL = "https://truffled.lol";
const dec = b => { const s = atob(b), n = s.length, u = new Uint8Array(n); for (let i = 0; i < n; i++) u[i] = s.charCodeAt(i); return u; };
const text = p => new TextDecoder().decode(dec(FILES[p][1]));
const blobs = {};
const asset = p => blobs[p] || (blobs[p] = URL.createObjectURL(new Blob([dec(FILES[p][1])], { type: FILES[p][0] })));

function parse(u, base) {
  if (typeof u !== "string" || /^(blob:|data:|javascript:|about:|#)/i.test(u)) return null;
  try { const x = new URL(u, base || FAKE + "/"); return (x.origin === FAKE || x.origin === REAL) ? x : null; }
  catch (e) { return null; }
}
function decPath(x) { let p; try { p = decodeURIComponent(x.pathname); } catch (e) { p = x.pathname; } return p.endsWith("/") ? p + "index.html" : p; }
function filePath(u, base) {
  const x = parse(u, base); if (!x || x.pathname.indexOf("/api/") >= 0) return null;
  const p = decPath(x); return FILES[p] ? p : null;
}
function normKey(p) {
  let d; try { d = decodeURIComponent(p); } catch (e) { d = p; }
  return encodeURIComponent(d).replace(/%2F/g, "/").replace(/%3F/g, "?").replace(/%26/g, "&")
    .replace(/%3D/g, "=").replace(/%3A/g, ":").replace(/%2C/g, ",");
}
function apiGet(raw) {
  let i = AK[raw]; if (i === undefined) i = AK[normKey(raw)];
  if (i === undefined && raw.split("?")[0] === "/api/bmi/mods") i = AK.__list;
  return i === undefined ? null : AE[i];
}
function lookup(u, base) {
  const x = parse(u, base); if (!x) return null;
  const k = x.pathname.indexOf("/api/");
  if (k >= 0) {
    const raw = x.pathname.slice(k) + x.search, e = apiGet(raw);
    if (!e) { console.warn("[offline] API miss:", raw); return { status: 503, mime: "text/plain", b64: btoa("Offline: not in cache") }; }
    return { status: e[0], mime: e[1], b64: e[2] };
  }
  const p = decPath(x), f = FILES[p];
  if (!f) { console.warn("[offline] file miss:", p); return { status: 404, mime: "text/plain", b64: "" }; }
  return { status: 200, mime: f[0], b64: f[1] };
}

// ---------- code rewriting ----------
function rewriteLoc(s) {
  return s
    .replace(/new URL\(([^()]*?),\s*(?:(?:window|globalThis|self)\.)?location\s*\)/g, "new URL($1,__L.href)")
    .replace(/(?<![\w$.])(?:(?:window|globalThis|self)\.)?location\.(href|pathname|origin|host|hostname|protocol|port|search|hash|assign|replace|reload)\b/g, "__L.$1");
}
function rewriteDyn(s, base) {
  return s.replace(/(?<![\w$.])import\s*\(/g, "__impAt(" + JSON.stringify(base) + ")(");
}
const mods = {}, busy = new Set();
function mod(p) {
  if (mods[p]) return mods[p];
  if (busy.has(p)) { console.warn("[offline] import cycle at", p); return FAKE + p; }
  busy.add(p);
  const code = rewriteModule(text(p), p);
  busy.delete(p);
  return (mods[p] = URL.createObjectURL(new Blob([code], { type: "text/javascript" })));
}
function rewriteModule(s, p) {
  s = rewriteLoc(s).replace(/import\.meta\.url/g, JSON.stringify(FAKE + p));
  s = s.replace(/(\bfrom\s*|\bimport\s*)(["'])([^"']+)\2/g, (m, a, q, sp) => {
    const r = filePath(sp, FAKE + p); return r ? a + q + mod(r) + q : m;
  });
  return rewriteDyn(s, p);
}
window.__impAt = base => sp => {
  const r = filePath(String(sp), FAKE + base);
  return r && /\.m?js$/.test(r) ? import(mod(r)) : import(sp);
};
function rewriteCss(css, path) {
  return css.replace(/url\(\s*(["']?)([^"')]+)\1\s*\)/g, (m, q, u) => {
    const r = filePath(u, FAKE + path); return r ? 'url("' + asset(r) + '")' : m;
  });
}

// ---------- HTML page processing ----------
function processHtml(path, isTop) {
  const doc = new DOMParser().parseFromString(text(path), "text/html");
  const dir = path.slice(0, path.lastIndexOf("/") + 1), baseUrl = FAKE + dir;
  doc.querySelectorAll("script").forEach(sc => {
    const src = sc.getAttribute("src"), isMod = sc.type === "module";
    let code, p = path;
    if (src) {
      const r = filePath(src, baseUrl);
      if (!r) { console.info("[offline] dropped script:", src); sc.remove(); return; }
      code = text(r); p = r;
    } else code = sc.textContent;
    if (isMod) code = rewriteModule(code, p);
    else if (isTop) code = rewriteDyn(rewriteLoc(code), p);
    const onload = sc.getAttribute("onload");
    if (onload) code += "\n" + onload.replace(/\bthis\b/g, "document.currentScript");
    const ns = doc.createElement("script");
    if (sc.type) ns.type = sc.type;
    ns.textContent = code.replace(/<\/script/gi, "<\\/script");
    sc.replaceWith(ns);
  });
  doc.querySelectorAll("link").forEach(l => {
    const rel = (l.getAttribute("rel") || "").toLowerCase(), r = filePath(l.getAttribute("href") || "", baseUrl);
    if (rel.includes("stylesheet")) {
      if (r) { const st = doc.createElement("style"); st.dataset.p = r; st.textContent = rewriteCss(text(r), r); l.replaceWith(st); }
      else l.remove();
    } else if (rel.includes("icon") && r) l.setAttribute("href", asset(r));
    else l.remove();
  });
  doc.querySelectorAll("iframe[src]").forEach(f => {
    const r = filePath(f.getAttribute("src"), baseUrl);
    if (r && /\.html?$/.test(r)) { f.setAttribute("srcdoc", processHtml(r, false)); f.removeAttribute("src"); }
  });
  doc.querySelectorAll("[src]:not(script):not(iframe)").forEach(el => {
    const r = filePath(el.getAttribute("src"), baseUrl); if (r) el.setAttribute("src", asset(r));
  });
  doc.querySelectorAll("[style]").forEach(el => {
    el.setAttribute("style", rewriteCss(el.getAttribute("style"), path));
  });
  const b = doc.createElement("base"); b.href = baseUrl; doc.head.prepend(b);
  if (!isTop) {
    const pre = doc.createElement("script");
    pre.textContent = "(function(){var w=window;while(w&&!w.__install){w=w.opener||(w.parent!==w?w.parent:null);}w.__install(window)})()";
    doc.head.prepend(pre);
  }
  return "<!doctype html>" + doc.documentElement.outerHTML;
}

// ---------- per-window interceptors ----------
function install(win) {
  if (win.__off) return; win.__off = 1;
  const doc = win.document, bh = () => doc.baseURI;
  win.__impAt = window.__impAt; win.__L = window.__L;

  const rf = win.fetch.bind(win);
  win.fetch = function (i, init) {
    const u = (i && i.url) ? i.url : String(i), h = lookup(u, bh());
    if (!h) {
      if (/^(blob:|data:)/i.test(u)) return rf(i, init);
      let parsed;
      try { parsed = new URL(u, bh()); } catch (e) {}
      if (parsed && /^https?:$/.test(parsed.protocol) && parsed.origin !== FAKE && parsed.origin !== REAL)
        return rf(i, init);
      return Promise.reject(new TypeError("Offline resource unavailable: " + u));
    }
    return Promise.resolve(new win.Response(h.status === 204 ? null : dec(h.b64), { status: h.status, headers: { "Content-Type": h.mime } }));
  };

  const X = win.XMLHttpRequest.prototype;
  const o = { open: X.open, send: X.send, srh: X.setRequestHeader, gah: X.getAllResponseHeaders, grh: X.getResponseHeader, om: X.overrideMimeType, ab: X.abort };
  X.open = function (m, u) { const h = lookup(String(u), bh()); if (h) { this.__h = h; this.__u = String(u); return; } this.__h = null; return o.open.apply(this, arguments); };
  X.setRequestHeader = function () { if (this.__h) return; return o.srh.apply(this, arguments); };
  X.overrideMimeType = function () { if (this.__h) return; return o.om.apply(this, arguments); };
  X.getResponseHeader = function (n) { if (this.__h) return /content-type/i.test(n) ? this.__h.mime : null; return o.grh.apply(this, arguments); };
  X.getAllResponseHeaders = function () { if (this.__h) return "content-type: " + this.__h.mime + "\r\n"; return o.gah.apply(this, arguments); };
  X.abort = function () { if (this.__h) { this.__ab = 1; return; } return o.ab.apply(this, arguments); };
  X.send = function () {
    const h = this.__h; if (!h) return o.send.apply(this, arguments);
    const x = this;
    setTimeout(() => {
      if (x.__ab) return;
      const u8 = dec(h.b64); let resp;
      switch (x.responseType) {
        case "arraybuffer": resp = u8.buffer; break;
        case "blob": resp = new Blob([u8], { type: h.mime }); break;
        case "json": try { resp = JSON.parse(new TextDecoder().decode(u8)); } catch (e) { resp = null; } break;
        default: resp = new TextDecoder().decode(u8);
      }
      const def = (k, v) => Object.defineProperty(x, k, { value: v, configurable: true });
      def("status", h.status); def("statusText", h.status === 200 ? "OK" : ""); def("responseURL", x.__u); def("response", resp);
      if (!x.responseType || x.responseType === "text") def("responseText", resp);
      for (const s of [2, 3, 4]) { def("readyState", s); x.dispatchEvent(new win.Event("readystatechange")); }
      const pe = t => new win.ProgressEvent(t, { loaded: u8.length, total: u8.length, lengthComputable: true });
      x.dispatchEvent(pe("progress")); x.dispatchEvent(pe("load")); x.dispatchEvent(pe("loadend"));
    }, 0);
  };

  const osa = win.Element.prototype.setAttribute;
  const cssProto = win.CSSStyleDeclaration.prototype, setProp = cssProto.setProperty;
  cssProto.setProperty = function (name, value, priority) {
    if (typeof value === "string") value = rewriteCss(value, decPath(new URL(bh())));
    return setProp.call(this, name, value, priority);
  };
  const cssText = Object.getOwnPropertyDescriptor(cssProto, "cssText");
  if (cssText && cssText.set) Object.defineProperty(cssProto, "cssText", {
    configurable: cssText.configurable, enumerable: cssText.enumerable,
    get() { return cssText.get.call(this); },
    set(value) { cssText.set.call(this, rewriteCss(value, decPath(new URL(bh())))); }
  });
  function setSrc(el, v) {
    const r = typeof v === "string" ? filePath(v, bh()) : null; if (!r) return false;
    const tag = el.tagName;
    if (tag === "SCRIPT" && /\.m?js$/.test(r) && el.type !== "module") { el.__vsrc = r; el.text = text(r) + "\n//# sourceURL=" + FAKE + r; return true; }
    if (tag === "IFRAME" && /\.html?$/.test(r)) { el.srcdoc = processHtml(r, false); return true; }
    osa.call(el, "src", asset(r)); return true;
  }
  win.Element.prototype.setAttribute = function (n, v) {
    if (typeof n === "string" && n.toLowerCase() === "src" && setSrc(this, v)) return;
    if (typeof n === "string" && n.toLowerCase() === "style" && typeof v === "string")
      v = rewriteCss(v, decPath(new URL(bh())));
    return osa.call(this, n, v);
  };
  ["HTMLImageElement", "HTMLSourceElement", "HTMLMediaElement", "HTMLIFrameElement", "HTMLScriptElement"].forEach(n => {
    const P = win[n].prototype, d = Object.getOwnPropertyDescriptor(P, "src"); if (!d) return;
    Object.defineProperty(P, "src", { configurable: true, enumerable: d.enumerable,
      get() { return d.get.call(this); }, set(v) { if (!setSrc(this, v)) d.set.call(this, v); } });
  });

  function addCss(r) {
    if (doc.querySelector('style[data-p="' + r + '"]')) return;
    const st = doc.createElement("style"); st.dataset.p = r; st.textContent = rewriteCss(text(r), r);
    oac.call(doc.head, st);
  }
  const oac = win.Node.prototype.appendChild, oib = win.Node.prototype.insertBefore;
  function pre(n) {
    if (n && n.tagName === "LINK") {
      const rel = (n.getAttribute("rel") || "").toLowerCase(), r = filePath(n.getAttribute("href") || "", bh());
      if (rel.includes("stylesheet") && r) addCss(r);
      if (/preload|prefetch|stylesheet/.test(rel)) { setTimeout(() => n.dispatchEvent(new win.Event("load")), 0); return true; }
    }
    return false;
  }
  const post = n => { if (n && n.__vsrc) setTimeout(() => n.dispatchEvent(new win.Event("load")), 0); };
  win.Node.prototype.appendChild = function (n) { if (pre(n)) return n; const r = oac.call(this, n); post(n); return r; };
  win.Node.prototype.insertBefore = function (n, ref) { if (pre(n)) return n; const r = oib.call(this, n, ref); post(n); return r; };

  const fixEl = el => {
    if (el.nodeType !== 1) return;
    const style = el.getAttribute("style");
    if (style) {
      const rewritten = rewriteCss(style, decPath(new URL(bh())));
      if (rewritten !== style) osa.call(el, "style", rewritten);
    }
    if (/^(IMG|SOURCE|VIDEO|AUDIO)$/.test(el.tagName)) {
      const v = el.getAttribute("src");
      if (v && !/^(blob:|data:)/.test(v)) { const r = filePath(v, bh()); if (r) osa.call(el, "src", asset(r)); }
    }
    el.querySelectorAll && el.querySelectorAll("img[src],source[src],video[src],audio[src]").forEach(fixEl);
  };
  const mo = new win.MutationObserver(ms => ms.forEach(m => {
    if (m.type === "attributes") {
      const style = m.target.getAttribute("style");
      if (style) {
        const rewritten = rewriteCss(style, decPath(new URL(bh())));
        if (rewritten !== style) osa.call(m.target, "style", rewritten);
      }
    } else m.addedNodes.forEach(fixEl);
  }));
  win.__mo = () => mo.observe(doc, { childList: true, subtree: true, attributes: true, attributeFilter: ["style"] });
  win.__mo();
}
window.__install = install;

// ---------- top window: virtual location and navigation ----------
let cur = new URL(FAKE + MANAGER), curFile = MANAGER;
function boot(path) {
  curFile = path;
  const html = processHtml(path, true);
  document.open(); document.write(html); document.close();
  window.__mo();
}
function nav(v) {
  const x = parse(String(v), cur.href);
  if (!x) { console.warn("[offline] navigation blocked:", v); return; }
  if (x.pathname === cur.pathname && x.search === cur.search) { cur = new URL(FAKE + x.pathname + x.search + x.hash); return; }
  const p = decPath(x);
  if (FILES[p] && /\.html?$/.test(p)) { cur = new URL(FAKE + x.pathname + x.search + x.hash); boot(p); return; }
  if (!/\.[a-z0-9]+$/i.test(p)) { cur = new URL(FAKE + x.pathname + x.search + x.hash); boot(MANAGER); return; }
  console.warn("[offline] navigation to missing file:", v);
}
window.__L = {
  get href() { return cur.href; }, set href(v) { nav(v); },
  get pathname() { return cur.pathname; }, get search() { return cur.search; }, get hash() { return cur.hash; },
  get origin() { return FAKE; }, get host() { return cur.host; }, get hostname() { return cur.hostname; },
  get protocol() { return "https:"; }, get port() { return ""; },
  assign: v => nav(v), replace: v => nav(v), reload: () => boot(curFile), toString() { return cur.href; }
};
for (const m of ["pushState", "replaceState"]) {
  const orig = history[m].bind(history);
  history[m] = (s, t) => { try { orig(s, t); } catch (e) {} };
}
try { Object.defineProperty(navigator, "serviceWorker", { get: () => undefined, configurable: true }); } catch (e) {}
const wo = window.open.bind(window);
window.open = function (u, t, f) {
  const r = typeof u === "string" ? filePath(u, FAKE + curFile.slice(0, curFile.lastIndexOf("/") + 1)) : null;
  if (r && /\.html?$/.test(r)) {
    const w = wo("about:blank", t, f);
    if (w) { try { w.document.open(); w.document.write(processHtml(r, false)); w.document.close(); } catch (e) { console.warn(e); } }
    return w;
  }
  return wo(u, t, f);
};
install(window);
const go = () => boot(MANAGER);
if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", go, { once: true }); else go();
})();
"""

html = ('<!doctype html><html><head><meta charset="utf-8"><title>Balatro Mod Manager (offline)</title></head><body>'
        '<script id="vfs" type="application/json">' + data + "</script><script>" + RUNTIME + "</script></body></html>")
OUT.write_text(html, encoding="utf-8")
print(f"Built {OUT.name}: {len(files)} site files, {len(entries)} API responses, {OUT.stat().st_size/1e6:.1f} MB")