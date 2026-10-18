# Deep Scraper

A small toolkit to crawl a website, extract its product data, and browse the results in an interactive viewer.

It is set up for jewelry stores: by default it only keeps **product pages whose name or type contains "collier", "bague" or "bracelet"**, but the keywords are configurable.

## What's inside

| File | Purpose |
| --- | --- |
| `deep_scraper.py` | Crawls a site (every internal page), extracts data, and saves matching products |
| `build_viewer.py` | Builds `viewer.html`, a Web Scraper-style data browser, from the scraped files |
| `visualize_scrape.py` | Optional: builds charts and an HTML analytics report (SEO audit, link graph, etc.) |

## Features

**Scraper**
- Breadth-first crawl of all internal links, seeded from `robots.txt` and `sitemap.xml`
- Respects `robots.txt` by default, retries failed requests, and waits between requests
- Product filter by keyword, accent-insensitive and plural-friendly ("Colliers", "Bracelét" both match)
- Extracts titles, meta tags, Open Graph, JSON-LD (product data), headings, text, images, links, tables, forms, emails, phones, and detected prices
- Optional JavaScript rendering with Playwright for sites that load content dynamically
- Optional download of raw HTML and images

**Viewer**
- Tabs for Pages, Products, Images, Links, and a Sitemap tree
- Search, sortable columns, show/hide columns, and pagination
- Click a page row to see its full details (headings, text, image gallery, contact info)
- Click a product image to view it enlarged, and browse with the arrow keys
- Export the current table as CSV or JSON
- A single self-contained HTML file; no server needed

## Installation

Requires Python 3.9 or newer.

```bash
git clone https://github.com/YOUR-USERNAME/deep-scraper.git
cd deep-scraper
pip install -r requirements.txt
```

For JavaScript-rendered sites (needed for `--render`):

```bash
pip install playwright
playwright install chromium
```

## Usage

### 1. Scrape a website

```bash
python deep_scraper.py https://example-store.com/
```

If the site builds its pages with JavaScript (the product list is empty or very short without it), add `--render`:

```bash
python deep_scraper.py https://example-store.com/ --render
```

More examples:

```bash
# Custom keywords
python deep_scraper.py https://example-store.com/ --keywords collier,bague,bracelet,boucle

# Save every page instead of only matching products
python deep_scraper.py https://example-store.com/ --no-filter

# Polite, thorough crawl with raw HTML and images
python deep_scraper.py https://example-store.com/ --max-pages 500 --delay 1 --save-html --download-assets
```

#### Options

| Option | Default | Description |
| --- | --- | --- |
| `url` | `https://ava.converty.shop/` | Start URL |
| `--keywords` | `collier,bague,bracelet` | Comma-separated words a product's name/type must contain |
| `--no-filter` | off | Save every page instead of only matching products |
| `--max-pages` | `1000` | Maximum number of pages to crawl |
| `--max-depth` | `10` | Maximum link depth from the start page |
| `--delay` | `0.5` | Seconds to wait between requests |
| `--output` | `output` | Output folder |
| `--render` | off | Render pages with Playwright (for JavaScript sites) |
| `--save-html` | off | Save the raw HTML of each saved page |
| `--download-assets` | off | Download the images found on saved pages |
| `--no-sitemap` | off | Don't seed the crawl from `sitemap.xml` |
| `--ignore-robots` | off | Ignore `robots.txt` (use responsibly) |

#### Output

Results are written to `output/<domain>/`:

| File | Content |
| --- | --- |
| `pages.jsonl` | One JSON record per saved page, with all extracted data |
| `pages.csv` | Summary table (URL, status, depth, title, H1, counts, ...) |
| `links.csv` | Every link found on saved pages |
| `html/` | Raw HTML (with `--save-html`) |
| `assets/` | Downloaded images (with `--download-assets`) |

### 2. Browse the data

```bash
python build_viewer.py --open
```

This creates `output/<domain>/viewer.html` and opens it in your browser. You can also pass the folder explicitly:

```bash
python build_viewer.py output/example-store.com
```

The Products tab is filled from the site's JSON-LD product data (name, price, currency, availability, SKU, brand, image). If a store doesn't publish that data, the tab will be empty.

### 3. Optional: charts and report

```bash
python visualize_scrape.py
```

Creates a `charts/` folder with PNG charts and a `report.html` with summary stats and an SEO and content audit.

## Notes

- **SKU** is a store's internal product code. It identifies a product or variant and is not the stock quantity.
- **Stock:** most stores only publish availability (`InStock` / `OutOfStock`). Exact quantities, when available at all, are usually in the site's API responses rather than the page HTML.
- **Jupyter / notebooks:** the scripts accept being run from a notebook, but `--render` (Playwright) is best run from a terminal.
- If a run ends with "0 saved", try `--render`, check your `--keywords`, or run once with `--no-filter` to see what the site returns.

## Responsible use

Only scrape websites you have permission to scrape. Check the site's terms of service and `robots.txt`, keep the delay reasonable, and don't overload servers. Scraped content may be protected by copyright or privacy laws, so make sure you are allowed to store and use it.

## License

Add a license of your choice here (for example MIT).
