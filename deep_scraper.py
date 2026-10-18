#!/usr/bin/env python3
"""
Deep website scraper.

Crawls every internal page of a site (BFS), seeds from robots.txt / sitemap.xml,
extracts structured data from each page, and optionally downloads images/files.

Install:
    pip install requests beautifulsoup4 lxml
    # optional, for JavaScript-rendered sites:
    pip install playwright && playwright install chromium

Usage:
    python deep_scraper.py https://ava.converty.shop/
    python deep_scraper.py https://ava.converty.shop/ --max-pages 500 --delay 1 --save-html
    python deep_scraper.py https://ava.converty.shop/ --render --download-assets

Output (in ./output/<domain>/):
    pages.jsonl      one JSON record per page (full extracted data)
    pages.csv        summary table
    links.csv        every link found (source, target, internal/external)
    html/            raw HTML (with --save-html)
    assets/          images etc. (with --download-assets)

Only scrape sites you are allowed to scrape. Respect the site's terms of service.
"""

import argparse
import csv
import hashlib
import json
import re
import sys
import time
import xml.etree.ElementTree as ET
from collections import deque
from pathlib import Path
from urllib.parse import urldefrag, urljoin, urlparse
from urllib.robotparser import RobotFileParser

import requests
from bs4 import BeautifulSoup
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

USER_AGENT = "Mozilla/5.0 (compatible; DeepScraper/1.0; +https://example.com/bot)"
SKIP_EXT = {
    ".pdf", ".zip", ".rar", ".7z", ".mp3", ".mp4", ".avi", ".mov", ".exe",
    ".dmg", ".css", ".js", ".ico", ".woff", ".woff2", ".ttf", ".eot",
    ".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg", ".avif",
}
ASSET_EXT = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg", ".avif", ".pdf"}


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #
def make_session() -> requests.Session:
    s = requests.Session()
    s.headers.update({"User-Agent": USER_AGENT, "Accept-Language": "en,fr;q=0.8,ar;q=0.6"})
    retry = Retry(total=3, backoff_factor=1, status_forcelist=(429, 500, 502, 503, 504))
    s.mount("http://", HTTPAdapter(max_retries=retry))
    s.mount("https://", HTTPAdapter(max_retries=retry))
    return s


def normalize(url: str) -> str:
    """Strip fragment, normalise trailing slash on root, drop tracking params."""
    url, _ = urldefrag(url)
    p = urlparse(url)
    query = "&".join(
        q for q in p.query.split("&")
        if q and not q.lower().startswith(("utm_", "fbclid", "gclid"))
    )
    path = p.path or "/"
    return p._replace(path=path, query=query).geturl()


def same_site(url: str, base_netloc: str) -> bool:
    return urlparse(url).netloc.lower().removeprefix("www.") == base_netloc.removeprefix("www.")


def has_skipped_ext(url: str) -> bool:
    return Path(urlparse(url).path).suffix.lower() in SKIP_EXT


def clean_text(soup: BeautifulSoup) -> str:
    for tag in soup(["script", "style", "noscript", "template"]):
        tag.decompose()
    text = soup.get_text(separator="\n")
    return re.sub(r"\n{3,}", "\n\n", re.sub(r"[ \t]+", " ", text)).strip()


# --------------------------------------------------------------------------- #
# Fetching (requests or Playwright)
# --------------------------------------------------------------------------- #
class Fetcher:
    def __init__(self, render: bool, timeout: int = 30):
        self.render = render
        self.timeout = timeout
        self.session = make_session()
        self._pw = self._browser = self._page = None
        if render:
            from playwright.sync_api import sync_playwright
            self._pw = sync_playwright().start()
            self._browser = self._pw.chromium.launch(headless=True)
            self._page = self._browser.new_context(user_agent=USER_AGENT).new_page()

    def get(self, url: str):
        """Return (status_code, html, content_type, final_url)."""
        if self.render:
            resp = self._page.goto(url, wait_until="networkidle", timeout=self.timeout * 1000)
            # scroll to trigger lazy loading
            self._page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
            self._page.wait_for_timeout(800)
            status = resp.status if resp else 0
            ctype = (resp.headers.get("content-type", "") if resp else "text/html")
            return status, self._page.content(), ctype, self._page.url
        r = self.session.get(url, timeout=self.timeout)
        return r.status_code, r.text, r.headers.get("content-type", ""), r.url

    def close(self):
        if self._browser:
            self._browser.close()
            self._pw.stop()


# --------------------------------------------------------------------------- #
# Extraction
# --------------------------------------------------------------------------- #
def extract_page(url: str, html: str, status: int, base_netloc: str) -> dict:
    soup = BeautifulSoup(html, "lxml")

    def meta(**attrs):
        tag = soup.find("meta", attrs=attrs)
        return tag.get("content", "").strip() if tag and tag.get("content") else None

    # JSON-LD structured data (products, organisation, etc.)
    json_ld = []
    for tag in soup.find_all("script", type="application/ld+json"):
        try:
            json_ld.append(json.loads(tag.string or ""))
        except (json.JSONDecodeError, TypeError):
            pass

    # Open Graph / Twitter tags
    og = {
        t["property"]: t.get("content", "")
        for t in soup.find_all("meta", property=re.compile(r"^og:"))
    }
    twitter = {
        t["name"]: t.get("content", "")
        for t in soup.find_all("meta", attrs={"name": re.compile(r"^twitter:")})
    }

    headings = {f"h{i}": [h.get_text(" ", strip=True) for h in soup.find_all(f"h{i}")] for i in range(1, 7)}
    headings = {k: v for k, v in headings.items() if v}

    # Links
    links = []
    for a in soup.find_all("a", href=True):
        href = a["href"].strip()
        if href.startswith(("mailto:", "tel:", "javascript:", "#")):
            continue
        abs_url = normalize(urljoin(url, href))
        links.append({
            "url": abs_url,
            "text": a.get_text(" ", strip=True)[:200],
            "internal": same_site(abs_url, base_netloc),
        })

    # Contact info
    emails = sorted({a["href"][7:].split("?")[0] for a in soup.find_all("a", href=re.compile(r"^mailto:"))})
    phones = sorted({a["href"][4:] for a in soup.find_all("a", href=re.compile(r"^tel:"))})

    # Images (handles lazy-loading attributes and srcset)
    images = []
    for img in soup.find_all("img"):
        src = img.get("src") or img.get("data-src") or img.get("data-lazy-src")
        if not src and img.get("srcset"):
            src = img["srcset"].split(",")[0].strip().split(" ")[0]
        if src and not src.startswith("data:"):
            images.append({"src": urljoin(url, src), "alt": img.get("alt", "")})

    # Tables
    tables = []
    for tb in soup.find_all("table"):
        rows = [[c.get_text(" ", strip=True) for c in tr.find_all(["th", "td"])] for tr in tb.find_all("tr")]
        if rows:
            tables.append(rows)

    # Forms
    forms = [{
        "action": urljoin(url, f.get("action", "")),
        "method": f.get("method", "get").lower(),
        "fields": [i.get("name") for i in f.find_all(["input", "select", "textarea"]) if i.get("name")],
    } for f in soup.find_all("form")]

    # Price hints (generic)
    price_pattern = re.compile(r"(?:\$|€|£|TND|DT|USD|EUR)\s?\d[\d.,]*|\d[\d.,]*\s?(?:\$|€|£|TND|DT|USD|EUR)")
    body_text_for_prices = soup.get_text(" ", strip=True)
    prices = sorted(set(price_pattern.findall(body_text_for_prices)))[:50]

    title = soup.title.string.strip() if soup.title and soup.title.string else None
    canonical_tag = soup.find("link", rel="canonical")

    record = {
        "url": url,
        "status": status,
        "title": title,
        "meta_description": meta(name="description"),
        "meta_keywords": meta(name="keywords"),
        "canonical": canonical_tag.get("href") if canonical_tag else None,
        "lang": soup.html.get("lang") if soup.html else None,
        "open_graph": og,
        "twitter": twitter,
        "json_ld": json_ld,
        "headings": headings,
        "emails": emails,
        "phones": phones,
        "prices_detected": prices,
        "images": images,
        "tables": tables,
        "forms": forms,
        "links": links,
    }
    record["text"] = clean_text(soup)  # last: this mutates the soup
    return record


# --------------------------------------------------------------------------- #
# Sitemap / robots
# --------------------------------------------------------------------------- #
def discover_sitemap_urls(session: requests.Session, root: str, robots: RobotFileParser) -> list[str]:
    candidates = list(robots.site_maps() or []) + [urljoin(root, "/sitemap.xml"), urljoin(root, "/sitemap_index.xml")]
    found, seen = [], set()
    queue = deque(candidates)
    while queue and len(seen) < 50:
        sm = queue.popleft()
        if sm in seen:
            continue
        seen.add(sm)
        try:
            r = session.get(sm, timeout=20)
            if r.status_code != 200:
                continue
            tree = ET.fromstring(r.content)
        except (requests.RequestException, ET.ParseError):
            continue
        for loc in tree.iter():
            if loc.tag.endswith("loc") and loc.text:
                u = loc.text.strip()
                if u.endswith(".xml"):
                    queue.append(u)
                else:
                    found.append(u)
    return found


# --------------------------------------------------------------------------- #
# Crawler
# --------------------------------------------------------------------------- #
def crawl(args):
    start = normalize(args.url)
    base = urlparse(start)
    root = f"{base.scheme}://{base.netloc}"
    out_dir = Path(args.output) / base.netloc.replace(":", "_")
    out_dir.mkdir(parents=True, exist_ok=True)
    if args.save_html:
        (out_dir / "html").mkdir(exist_ok=True)

    fetcher = Fetcher(render=args.render)

    robots = RobotFileParser()
    robots.set_url(urljoin(root, "/robots.txt"))
    try:
        robots.parse(fetcher.session.get(robots.url, timeout=15).text.splitlines())
    except requests.RequestException:
        robots.parse([])

    queue = deque([(start, 0)])
    seen = {start}

    if not args.no_sitemap:
        sm_urls = [normalize(u) for u in discover_sitemap_urls(fetcher.session, root, robots)]
        sm_urls = [u for u in sm_urls if same_site(u, base.netloc)]
        print(f"[sitemap] {len(sm_urls)} URLs discovered")
        for u in sm_urls:
            if u not in seen:
                seen.add(u)
                queue.append((u, 1))

    jsonl_f = open(out_dir / "pages.jsonl", "w", encoding="utf-8")
    csv_f = open(out_dir / "pages.csv", "w", newline="", encoding="utf-8")
    links_f = open(out_dir / "links.csv", "w", newline="", encoding="utf-8")
    csv_w = csv.writer(csv_f)
    links_w = csv.writer(links_f)
    csv_w.writerow(["url", "status", "depth", "title", "meta_description", "h1", "images", "internal_links", "text_chars"])
    links_w.writerow(["source", "target", "text", "internal"])

    all_images: set[str] = set()
    count = 0

    try:
        while queue and count < args.max_pages:
            url, depth = queue.popleft()

            if not args.ignore_robots and not robots.can_fetch(USER_AGENT, url):
                print(f"[robots] skipped {url}")
                continue

            try:
                status, html, ctype, final_url = fetcher.get(url)
            except Exception as e:  # noqa: BLE001
                print(f"[error] {url}: {e}")
                continue

            count += 1
            print(f"[{count}/{args.max_pages}] {status} d={depth} {url}")

            if "html" not in ctype.lower() or status >= 400:
                time.sleep(args.delay)
                continue

            rec = extract_page(final_url, html, status, base.netloc)
            rec["depth"] = depth
            jsonl_f.write(json.dumps(rec, ensure_ascii=False) + "\n")

            internal = [l for l in rec["links"] if l["internal"]]
            csv_w.writerow([
                rec["url"], status, depth, rec["title"], rec["meta_description"],
                (rec["headings"].get("h1") or [""])[0], len(rec["images"]),
                len(internal), len(rec["text"]),
            ])
            for l in rec["links"]:
                links_w.writerow([rec["url"], l["url"], l["text"], l["internal"]])

            if args.save_html:
                name = hashlib.md5(url.encode()).hexdigest()[:12]
                (out_dir / "html" / f"{name}.html").write_text(html, encoding="utf-8")

            all_images.update(i["src"] for i in rec["images"])

            # enqueue new internal links
            if depth < args.max_depth:
                for l in internal:
                    u = l["url"]
                    if u not in seen and not has_skipped_ext(u):
                        seen.add(u)
                        queue.append((u, depth + 1))

            time.sleep(args.delay)
    finally:
        for f in (jsonl_f, csv_f, links_f):
            f.close()

    if args.download_assets and all_images:
        download_assets(fetcher.session, all_images, out_dir / "assets", args.delay)

    fetcher.close()
    print(f"\nDone. {count} pages crawled -> {out_dir.resolve()}")


def download_assets(session: requests.Session, urls: set[str], folder: Path, delay: float):
    folder.mkdir(parents=True, exist_ok=True)
    print(f"[assets] downloading {len(urls)} files")
    for i, u in enumerate(sorted(urls), 1):
        ext = Path(urlparse(u).path).suffix.lower()
        if ext not in ASSET_EXT:
            ext = ext if ext else ".bin"
        name = f"{hashlib.md5(u.encode()).hexdigest()[:12]}{ext}"
        dest = folder / name
        if dest.exists():
            continue
        try:
            r = session.get(u, timeout=30)
            if r.status_code == 200:
                dest.write_bytes(r.content)
        except requests.RequestException as e:
            print(f"  [asset error] {u}: {e}")
        time.sleep(delay / 2)


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #
def main(argv=None):
    ap = argparse.ArgumentParser(description="Deep website scraper")
    ap.add_argument("url", nargs="?", default="https://ava.converty.shop/",
                    help="Start URL (default: https://ava.converty.shop/)")
    ap.add_argument("--max-pages", type=int, default=1000, help="Maximum pages to crawl (default 1000)")
    ap.add_argument("--max-depth", type=int, default=10, help="Maximum link depth (default 10)")
    ap.add_argument("--delay", type=float, default=0.5, help="Seconds between requests (default 0.5)")
    ap.add_argument("--output", default="output", help="Output folder (default ./output)")
    ap.add_argument("--render", action="store_true", help="Use Playwright for JavaScript-rendered pages")
    ap.add_argument("--save-html", action="store_true", help="Save raw HTML of each page")
    ap.add_argument("--download-assets", action="store_true", help="Download all images found")
    ap.add_argument("--no-sitemap", action="store_true", help="Don't seed from sitemap.xml")
    ap.add_argument("--ignore-robots", action="store_true", help="Ignore robots.txt (use responsibly)")
    # parse_known_args ignores extra flags such as Jupyter's "-f kernel.json"
    args, _unknown = ap.parse_known_args(argv)

    try:
        crawl(args)
    except KeyboardInterrupt:
        print("\nInterrupted. Partial results are saved.")


if __name__ == "__main__":
    main()
