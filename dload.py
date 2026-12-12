import os
import re
import urllib.request
from urllib.parse import urljoin, urlparse, unquote
from html.parser import HTMLParser
from concurrent.futures import ThreadPoolExecutor

# ---- Configuration ---------------------------------------------------------
SCOPE_URL = "https://truffled.lol/games/balatromodded"   # crawl ONLY under this
START_URL = "https://truffled.lol/games/balatromodded/main/"
OUTPUT_DIR = "downloaded_files"
MAX_WORKERS = 10

# Extra paths to try (relative to SCOPE_URL); misses are skipped quietly
EXTRA_PATHS = [
    "main/_app/version.json",
    "main/favicon.png",
    "main/favicon.ico",
    "jszip.min.js",
    "manager-web-warning.css",
    "manager-web-warning.js",
]
# ----------------------------------------------------------------------------

_scope = urlparse(SCOPE_URL)
SCOPE_NETLOC = _scope.netloc
SCOPE_PATH = _scope.path.rstrip("/")  # "/games/balatromodded"

TEXT_EXTS = (".html", ".htm", ".js", ".mjs", ".css", ".json", ".svg", ".webmanifest")

ASSET_EXTS = (
    "js|mjs|css|json|html|htm|svg|png|jpg|jpeg|gif|webp|ico|avif|"
    "woff|woff2|ttf|otf|eot|wasm|mp3|ogg|wav|mp4|webm|zip|lua|txt|"
    "webmanifest|data|bin|atlas|ftl"
)

QUOTED_RE = re.compile(
    r"""["'`]([^"'`\s()<>\\]+\.(?:%s)(?:\?[^"'`\s]*)?)["'`]""" % ASSET_EXTS,
    re.IGNORECASE,
)
CSS_URL_RE = re.compile(r"""url\(\s*["']?([^"')]+)["']?\s*\)""", re.IGNORECASE)
CSS_IMPORT_RE = re.compile(r"""@import\s+["']([^"']+)["']""", re.IGNORECASE)


def in_scope(url):
    """True only for http(s) URLs on the same host under SCOPE_PATH."""
    p = urlparse(url)
    if p.scheme not in ("http", "https") or p.netloc != SCOPE_NETLOC:
        return False
    path = unquote(p.path)
    return path == SCOPE_PATH or path.startswith(SCOPE_PATH + "/")


class HTMLAssetParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.assets = set()

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        for key in ("src", "href", "data-src", "poster", "content"):
            val = attrs.get(key)
            if val:
                self.assets.add(val)
        if attrs.get("srcset"):
            for part in attrs["srcset"].split(","):
                self.assets.add(part.strip().split(" ")[0])

    def handle_data(self, data):
        for m in QUOTED_RE.findall(data):
            self.assets.add(m)
        for m in CSS_URL_RE.findall(data):
            self.assets.add(m)


def fetch(url):
    request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(request, timeout=30) as response:
        return response.read()


def url_to_local_path(url):
    """Mirror the website's path under OUTPUT_DIR."""
    path = unquote(urlparse(url).path)
    if path.endswith("/") or path == "":
        path += "index.html"
    return os.path.join(OUTPUT_DIR, path.lstrip("/"))


def extract_refs(url, data):
    text = data.decode("utf-8", errors="replace")
    ext = os.path.splitext(urlparse(url).path)[1].lower()
    refs = set()

    if ext in (".html", ".htm", "") or url.endswith("/"):
        parser = HTMLAssetParser()
        parser.feed(text)
        refs |= parser.assets
    else:
        refs |= set(QUOTED_RE.findall(text))

    if ext in (".css", ".html", ".htm", ".svg"):
        refs |= set(CSS_URL_RE.findall(text))
        refs |= set(CSS_IMPORT_RE.findall(text))

    return refs


def normalize(ref, parent_url):
    ref = ref.strip()
    if not ref or ref.startswith(("data:", "javascript:", "#", "mailto:", "blob:")):
        return None

    full = urljoin(parent_url, ref)
    full = urlparse(full)._replace(fragment="").geturl()

    return full if in_scope(full) else None


def download(url, required=False):
    dest = url_to_local_path(url)
    try:
        data = fetch(url)
    except Exception as e:
        tag = "FAILED" if required else "SKIP"
        return url, None, f"[{tag}] {urlparse(url).path}: {e}"

    os.makedirs(os.path.dirname(dest), exist_ok=True)
    with open(dest, "wb") as f:
        f.write(data)
    return url, data, f"[OK] {urlparse(url).path} ({len(data):,} bytes)"


def main():
    print("=" * 60)
    print("   TRUFFLED.LOL SCOPED DOWNLOADER")
    print(f"   Scope: {SCOPE_URL}/*")
    print("=" * 60)

    if not in_scope(START_URL):
        print("START_URL is outside SCOPE_URL. Aborting.")
        return

    visited = set()
    ok_count = 0
    fail_count = 0

    queue = [(START_URL, True)]
    for extra in EXTRA_PATHS:
        url = SCOPE_URL + "/" + extra
        if in_scope(url):
            queue.append((url, False))

    while queue:
        batch = []
        for url, required in queue:
            key = url.split("?")[0]
            if key in visited:
                continue
            visited.add(key)
            batch.append((url, required))
        queue = []

        if not batch:
            break

        with ThreadPoolExecutor(max_workers=MAX_WORKERS) as executor:
            results = list(executor.map(lambda a: download(*a), batch))

        for url, data, message in results:
            print(message)
            if data is None:
                if message.startswith("[FAILED]"):
                    fail_count += 1
                continue

            ok_count += 1

            path = urlparse(url).path.lower()
            if path.endswith(TEXT_EXTS) or path.endswith("/"):
                for ref in extract_refs(url, data):
                    new_url = normalize(ref, url)
                    if new_url and new_url.split("?")[0] not in visited:
                        queue.append((new_url, False))

    print("\n" + "=" * 60)
    print("DOWNLOAD COMPLETE")
    print("=" * 60)
    print(f"Downloaded:      {ok_count}")
    print(f"Required failed: {fail_count}")
    print(f"Location:        {os.path.abspath(OUTPUT_DIR)}")
    print("\nTo run it locally:")
    print(f"  cd {OUTPUT_DIR}")
    print("  python -m http.server 8000")
    print(f"  open http://localhost:8000{urlparse(START_URL).path}")


if __name__ == "__main__":
    main()