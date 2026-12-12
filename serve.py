import sys, json, hashlib, mimetypes
import urllib.request, urllib.error
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urlparse, quote, unquote
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler

# ---- Config ----------------------------------------------------------------
BASE = Path(__file__).resolve().parent
ROOT = BASE / "downloaded_files"
CACHE = BASE / "api_cache"
UPSTREAM = "https://truffled.lol"
PORT = 8000
START = "/games/balatromodded/main/"

OFFLINE = "--offline" in sys.argv      # cache/disk only, never touch the internet
ISOLATE = "--isolate" in sys.argv      # send COOP/COEP headers (game booted without them)

LIST_PATH = "/api/bmi/mods?limit=200&sort=downloads_desc"
PAGE_SIZE = 200
IMG_EXTS = (".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg", ".ico", ".avif")
SKIP_STATIC = {"/coi-serviceworker.js", "/favicon.ico"}
# -----------------------------------------------------------------------------

mimetypes.add_type("application/javascript", ".js")
mimetypes.add_type("application/javascript", ".mjs")
mimetypes.add_type("application/wasm", ".wasm")
CACHE.mkdir(exist_ok=True)
ROOT_RESOLVED = ROOT.resolve()


# ---- API cache ---------------------------------------------------------------
def norm(path):
    """Canonical form of a path so browser and prefetch produce the same key."""
    return quote(unquote(path), safe="/?&=!'()*-._~:,")


def key_paths(path):
    h = hashlib.sha256(path.encode()).hexdigest()
    return CACHE / (h + ".body"), CACHE / (h + ".meta.json")


def cache_get(path):
    for p in dict.fromkeys([path, norm(path)]):
        body_f, meta_f = key_paths(p)
        if body_f.exists() and meta_f.exists():
            meta = json.loads(meta_f.read_text())
            return meta["status"], meta["ctype"], body_f.read_bytes()
    return None


def cache_put(path, status, ctype, data):
    body_f, meta_f = key_paths(path)
    body_f.write_bytes(data)
    meta_f.write_text(json.dumps({"path": path, "status": status, "ctype": ctype}))


def list_fallback(path):
    """Offline only: for the catalog LIST, accept a cached entry with a different query."""
    if path.split("?")[0] != "/api/bmi/mods":
        return None
    for meta_f in CACHE.glob("*.meta.json"):
        meta = json.loads(meta_f.read_text())
        if meta["path"].split("?")[0] == "/api/bmi/mods":
            body_f = meta_f.with_name(meta_f.name[: -len(".meta.json")] + ".body")
            if body_f.exists():
                print("FALLBACK", path, "->", meta["path"])
                return meta["status"], meta["ctype"], body_f.read_bytes()
    return None


def fetch_upstream(path):
    req = urllib.request.Request(UPSTREAM + path, headers={"User-Agent": "Mozilla/5.0"})
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            return r.status, r.headers.get("Content-Type", "application/octet-stream"), r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.headers.get("Content-Type", "text/plain"), e.read()


def get(path):
    """Cache first. Online: fetch + record 200s. Offline: 503 on a miss."""
    hit = cache_get(path)
    if hit:
        return hit
    if OFFLINE:
        fb = list_fallback(path)
        if fb:
            return fb
        print("MISS", path)
        return 503, "text/plain", b"Offline: not in cache"
    try:
        status, ctype, data = fetch_upstream(path)
    except Exception as e:
        return 502, "text/plain", str(e).encode()
    if status == 200:
        cache_put(path, status, ctype, data)
        print("cached", path[:100], f"({len(data):,} bytes)")
    return status, ctype, data


# ---- Static files (downloaded_files) ------------------------------------------
def local_dest(urlpath):
    dest = (ROOT / unquote(urlpath).lstrip("/")).resolve()
    return dest if ROOT_RESOLVED in dest.parents else None


def fetch_static(urlpath):
    """Download a missing static file from upstream into downloaded_files."""
    if urlpath in SKIP_STATIC or urlpath.endswith("/"):
        return False
    dest = local_dest(urlpath)
    if dest is None or dest.exists():
        return False
    try:
        status, ctype, data = fetch_upstream(norm(urlpath))
    except Exception:
        return False
    # upstream SPA fallbacks return HTML for missing files; don't save those
    if status != 200 or (ctype.startswith("text/html") and not urlpath.endswith((".html", ".htm"))):
        return False
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(data)
    print("saved static", urlpath, f"({len(data):,} bytes)")
    return True


# ---- Prefetch ----------------------------------------------------------------
def walk_strings(obj):
    if isinstance(obj, dict):
        for v in obj.values():
            yield from walk_strings(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from walk_strings(v)
    elif isinstance(obj, str):
        yield obj


def find_id(item):
    """Pull an 'owner@name' id out of a catalog item."""
    if isinstance(item, dict):
        for k in ("id", "slug", "key", "modId", "mod_id"):
            v = item.get(k)
            if isinstance(v, str) and "@" in v:
                return v
        for v in item.values():
            if isinstance(v, str) and v.count("@") == 1 and " " not in v and len(v) < 120:
                return v
    return None


def prefetch():
    if OFFLINE:
        print("--prefetch needs internet; drop --offline.")
        return

    # 1) every catalog list page
    items, cursor = [], 0
    while True:
        path = LIST_PATH + (f"&cursor={cursor}" if cursor else "")
        status, _, data = get(path)
        print(status, path)
        if status != 200:
            break
        try:
            doc = json.loads(data)
        except Exception:
            break
        page = doc if isinstance(doc, list) else next(
            (v for v in doc.values() if isinstance(v, list)), [])
        if not page:
            break
        items += page
        if len(page) < PAGE_SIZE:
            break
        cursor += PAGE_SIZE

    ids = [i for i in (find_id(x) for x in items) if i]
    print(f"{len(items)} list items, {len(ids)} ids found")
    if items and not ids:
        print("No ids found. Paste one list item and the id lookup can be adjusted.")

    # 2) every mod detail page (parallel); collect further links from the JSON
    extra_api, extra_static = set(), set()

    def detail(mid):
        path = norm("/api/bmi/mods/" + mid)
        status, ctype, data = get(path)
        print(status, path)
        found = []
        if status == 200 and "json" in ctype:
            try:
                found = list(walk_strings(json.loads(data)))
            except Exception:
                pass
        return found

    with ThreadPoolExecutor(max_workers=8) as ex:
        for strings in ex.map(detail, ids):
            for s in strings:
                if s.startswith(UPSTREAM):
                    s = s[len(UPSTREAM):]
                if s.startswith("/api/"):
                    extra_api.add(s)
                elif s.startswith("/") and urlparse(s).path.lower().endswith(IMG_EXTS):
                    extra_static.add(urlparse(s).path)

    # 3) follow-up API links and images referenced by the details
    with ThreadPoolExecutor(max_workers=8) as ex:
        for p in sorted(extra_api):
            ex.submit(lambda p=p: print(get(norm(p))[0], p))
        for p in sorted(extra_static):
            ex.submit(fetch_static, p)

    print("Prefetch done. External URLs (GitHub, CDNs) are not mirrored.")


# ---- Server ------------------------------------------------------------------
class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *a, **kw):
        super().__init__(*a, directory=str(ROOT), **kw)

    def end_headers(self):
        if ISOLATE:
            self.send_header("Cross-Origin-Opener-Policy", "same-origin")
            self.send_header("Cross-Origin-Embedder-Policy", "credentialless")
            self.send_header("Cross-Origin-Resource-Policy", "cross-origin")
        super().end_headers()

    def prepare(self, head=False):
        """Handle redirects, API and missing statics. True if the request is done."""
        path = urlparse(self.path).path
        if path in ("/", "/games/balatromodded", "/games/balatromodded/"):
            self.send_response(302)
            self.send_header("Location", START)
            self.end_headers()
            return True
        if self.path.startswith("/api/"):
            self.api(head)
            return True
        if not OFFLINE:
            dest = local_dest(path)
            if dest is not None and not dest.exists():
                fetch_static(path)
        return False

    def do_GET(self):
        if not self.prepare():
            super().do_GET()

    def do_HEAD(self):
        if not self.prepare(head=True):
            super().do_HEAD()

    def do_POST(self):
        self.send_error(503 if OFFLINE else 501, "POST not supported")

    def api(self, head=False):
        status, ctype, data = get(self.path)
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        if not head:
            self.wfile.write(data)


if __name__ == "__main__":
    if "--prefetch" in sys.argv:
        prefetch()
        sys.exit()
    mode = "OFFLINE (cache only)" if OFFLINE else "ONLINE (recording to api_cache/ and downloaded_files/)"
    print(f"{mode}{' + isolation headers' if ISOLATE else ''}")
    print(f"Open http://localhost:{PORT}{START}")
    ThreadingHTTPServer(("", PORT), Handler).serve_forever()