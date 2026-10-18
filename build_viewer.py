#!/usr/bin/env python3
"""
Build an interactive, Web Scraper-style data browser from deep_scraper.py output.

Usage:
    python build_viewer.py                                # auto-detects the folder inside ./output
    python build_viewer.py output/ava.converty.shop
    python build_viewer.py output/ava.converty.shop --open    # open it in your browser when done

Creates <folder>/viewer.html  (one self-contained file, no server or internet needed for the UI).

Features of the viewer:
    - Tabs: Pages, Products (from JSON-LD), Images, Links, Sitemap tree
    - Search, click-to-sort columns, show/hide columns, pagination
    - Click a page row to see full details (headings, text, images, contact info)
    - Export the filtered table as CSV or JSON
"""

import argparse
import csv
import json
import webbrowser
from pathlib import Path
from urllib.parse import urlparse


# --------------------------------------------------------------------------- #
# Data preparation
# --------------------------------------------------------------------------- #
def find_data_dir(arg):
    if arg:
        return Path(arg)
    out = Path("output")
    if out.exists():
        for p in out.iterdir():
            if p.is_dir() and (p / "pages.jsonl").exists():
                return p
    raise SystemExit("Could not find data. Pass the folder, e.g. output/ava.converty.shop")


def jsonld_items(blocks):
    for b in blocks or []:
        if isinstance(b, dict):
            if "@graph" in b and isinstance(b["@graph"], list):
                yield from (i for i in b["@graph"] if isinstance(i, dict))
            else:
                yield b
        elif isinstance(b, list):
            yield from (i for i in b if isinstance(i, dict))


def as_list(x):
    return x if isinstance(x, list) else ([] if x is None else [x])


def first_image(img):
    for i in as_list(img):
        if isinstance(i, str):
            return i
        if isinstance(i, dict) and i.get("url"):
            return i["url"]
    return ""


def build_data(data_dir: Path):
    pages, images, products = [], [], []
    seen_img = set()

    with open(data_dir / "pages.jsonl", encoding="utf-8") as f:
        for line in f:
            if not line.strip():
                continue
            r = json.loads(line)
            path = urlparse(r["url"]).path or "/"
            internal_out = sum(1 for l in r.get("links", []) if l.get("internal"))
            types = []
            for it in jsonld_items(r.get("json_ld")):
                types += [str(t) for t in as_list(it.get("@type"))]

                if "Product" in as_list(it.get("@type")):
                    offers = as_list(it.get("offers"))
                    o = offers[0] if offers and isinstance(offers[0], dict) else {}
                    brand = it.get("brand")
                    products.append({
                        "name": it.get("name", ""),
                        "price": o.get("price") or o.get("lowPrice") or "",
                        "currency": o.get("priceCurrency", ""),
                        "availability": str(o.get("availability", "")).rsplit("/", 1)[-1],
                        "sku": it.get("sku", ""),
                        "brand": brand.get("name", "") if isinstance(brand, dict) else (brand or ""),
                        "image": first_image(it.get("image")),
                        "description": (it.get("description") or "")[:300],
                        "page": path,
                        "url": r["url"],
                    })

            pages.append({
                "url": r["url"],
                "path": path,
                "status": r.get("status"),
                "depth": r.get("depth", 0),
                "title": r.get("title") or "",
                "description": r.get("meta_description") or "",
                "h1": (r.get("headings", {}).get("h1") or [""])[0],
                "words": len((r.get("text") or "").split()),
                "n_images": len(r.get("images", [])),
                "n_links": internal_out,
                "prices": ", ".join(r.get("prices_detected", [])[:5]),
                "types": ", ".join(sorted(set(types))),
                "lang": r.get("lang") or "",
                "emails": ", ".join(r.get("emails", [])),
                "phones": ", ".join(r.get("phones", [])),
                "canonical": r.get("canonical") or "",
                "og_image": (r.get("open_graph") or {}).get("og:image", ""),
                "text": r.get("text") or "",
                "headings": r.get("headings", {}),
                "imgs": r.get("images", [])[:60],
            })

            for im in r.get("images", []):
                key = (path, im["src"])
                if key in seen_img:
                    continue
                seen_img.add(key)
                images.append({
                    "src": im["src"],
                    "alt": im.get("alt", ""),
                    "page": path,
                    "page_url": r["url"],
                })

    links = []
    lp = data_dir / "links.csv"
    if lp.exists():
        with open(lp, encoding="utf-8", newline="") as f:
            for row in csv.DictReader(f):
                links.append({
                    "source": urlparse(row["source"]).path or "/",
                    "source_url": row["source"],
                    "target": row["target"],
                    "text": row["text"],
                    "internal": row["internal"].strip().lower() == "true",
                })

    return {"name": data_dir.name, "pages": pages, "products": products, "images": images, "links": links}


# --------------------------------------------------------------------------- #
# HTML template
# --------------------------------------------------------------------------- #
TEMPLATE = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Scraped data viewer</title>
<style>
:root{--bg:#f6f7f9;--panel:#fff;--text:#1d2330;--muted:#6b7385;--line:#e3e6ec;--accent:#2f6fed;--accent-bg:#e8f0ff;--row:#f9fafc}
@media (prefers-color-scheme: dark){:root{--bg:#14161b;--panel:#1c1f26;--text:#e7e9ee;--muted:#98a0b3;--line:#2c313b;--accent:#6c9bff;--accent-bg:#22314f;--row:#20242c}}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--text);font:14px/1.45 system-ui,-apple-system,Segoe UI,Roboto,sans-serif}
header{padding:16px 24px 0}
h1{font-size:18px;margin:0 0 12px}
h1 small{color:var(--muted);font-weight:400;margin-left:8px}
.stats{display:flex;gap:10px;flex-wrap:wrap;margin-bottom:14px}
.stat{background:var(--panel);border:1px solid var(--line);border-radius:8px;padding:8px 14px}
.stat b{display:block;font-size:18px}.stat span{color:var(--muted);font-size:12px}
nav{display:flex;gap:4px;padding:0 24px;border-bottom:1px solid var(--line)}
nav button{background:none;border:0;border-bottom:2px solid transparent;padding:10px 14px;color:var(--muted);font:inherit;cursor:pointer}
nav button.on{color:var(--accent);border-color:var(--accent);font-weight:600}
nav button i{font-style:normal;background:var(--line);border-radius:10px;padding:1px 7px;font-size:11px;margin-left:6px}
main{padding:16px 24px 40px}
.toolbar{display:flex;gap:8px;flex-wrap:wrap;align-items:center;margin-bottom:10px}
.toolbar input[type=search]{flex:1;min-width:220px;max-width:420px;padding:8px 10px;border:1px solid var(--line);border-radius:6px;background:var(--panel);color:var(--text);font:inherit}
.btn,summary.btn{padding:7px 12px;border:1px solid var(--line);background:var(--panel);color:var(--text);border-radius:6px;cursor:pointer;font:inherit;list-style:none}
.btn:hover{border-color:var(--accent)}
.toolbar label{color:var(--muted);font-size:13px;display:flex;gap:4px;align-items:center}
.count{margin-left:auto;color:var(--muted)}
details.cols{position:relative}
details.cols .menu{position:absolute;z-index:5;top:36px;left:0;background:var(--panel);border:1px solid var(--line);border-radius:8px;padding:8px 12px;min-width:200px;box-shadow:0 6px 20px rgba(0,0,0,.15)}
.menu label{display:flex;gap:8px;padding:3px 0;color:var(--text)}
.tablewrap{overflow:auto;border:1px solid var(--line);border-radius:8px;background:var(--panel);max-height:calc(100vh - 290px)}
table{border-collapse:collapse;width:100%}
th,td{padding:8px 12px;border-bottom:1px solid var(--line);text-align:left;vertical-align:middle;max-width:380px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
th{position:sticky;top:0;background:var(--panel);cursor:pointer;user-select:none;font-size:12px;text-transform:uppercase;letter-spacing:.04em;color:var(--muted);z-index:1}
th.on{color:var(--accent)}
td.num,th.num{text-align:right}
tbody tr:nth-child(even){background:var(--row)}
tbody tr.click{cursor:pointer}tbody tr:hover{background:var(--accent-bg)}
td a{color:var(--accent);text-decoration:none}td a:hover{text-decoration:underline}
img.thumb{height:40px;width:40px;object-fit:cover;border-radius:4px;background:var(--line);display:block}
.pager{display:flex;gap:8px;align-items:center;justify-content:center;margin-top:12px;color:var(--muted)}
.empty{padding:40px;text-align:center;color:var(--muted)}
.tag{display:inline-block;padding:1px 8px;border-radius:10px;font-size:12px;background:var(--line)}
.tag.ok{background:#d9f3e1;color:#14692e}.tag.bad{background:#fde0e0;color:#a12626}
@media (prefers-color-scheme: dark){.tag.ok{background:#1d3a28;color:#7be3a0}.tag.bad{background:#472225;color:#ff9a9a}}
/* tree */
#tree{background:var(--panel);border:1px solid var(--line);border-radius:8px;padding:12px 16px}
#tree ul{list-style:none;margin:0;padding-left:20px;border-left:1px dashed var(--line)}
#tree>ul{border:0;padding-left:0}
#tree summary{cursor:pointer;padding:2px 0}
#tree .leaf{padding:2px 0 2px 16px;cursor:pointer}
#tree .leaf:hover,#tree summary:hover{color:var(--accent)}
#tree .n{color:var(--muted);font-size:12px;margin-left:6px}
/* drawer */
#drawer{position:fixed;top:0;right:0;height:100%;width:min(640px,100%);background:var(--panel);border-left:1px solid var(--line);box-shadow:-8px 0 30px rgba(0,0,0,.2);transform:translateX(100%);transition:transform .2s;overflow:auto;padding:20px 24px;z-index:20}
#drawer.open{transform:none}
#drawer h2{margin:0 0 4px;font-size:17px;padding-right:30px}
#drawer .x{position:absolute;top:12px;right:16px;font-size:22px;background:none;border:0;color:var(--muted);cursor:pointer}
#drawer h3{font-size:12px;text-transform:uppercase;letter-spacing:.05em;color:var(--muted);margin:18px 0 6px}
#drawer dl{display:grid;grid-template-columns:120px 1fr;gap:4px 12px;margin:0}
#drawer dt{color:var(--muted)}#drawer dd{margin:0;word-break:break-word}
#drawer pre{white-space:pre-wrap;background:var(--row);border:1px solid var(--line);border-radius:6px;padding:10px;max-height:320px;overflow:auto;font:12px/1.5 ui-monospace,Menlo,Consolas,monospace}
.gallery{display:grid;grid-template-columns:repeat(auto-fill,minmax(90px,1fr));gap:6px}
.gallery img{width:100%;aspect-ratio:1;object-fit:cover;border-radius:6px;background:var(--line)}
img.thumb.zoom{cursor:zoom-in;transition:transform .12s}img.thumb.zoom:hover{transform:scale(1.08)}
/* lightbox */
#lightbox{position:fixed;inset:0;background:rgba(0,0,0,.88);display:none;align-items:center;justify-content:center;gap:16px;z-index:50;padding:20px}
#lightbox.open{display:flex}
#lightbox figure{margin:0;text-align:center;max-width:88vw}
#lightbox img{max-width:88vw;max-height:80vh;border-radius:8px;background:#222;box-shadow:0 10px 40px rgba(0,0,0,.5)}
#lightbox figcaption{color:#e5e7eb;margin-top:10px;font-size:14px}
#lightbox button{background:rgba(255,255,255,.12);border:0;color:#fff;cursor:pointer;border-radius:50%;width:44px;height:44px;font-size:26px;line-height:1;flex:none}
#lightbox button:hover{background:rgba(255,255,255,.25)}
#lightbox .lbclose{position:absolute;top:16px;right:20px}
</style>
</head>
<body>
<header>
  <h1>Scraped data viewer <small id="site"></small></h1>
  <div class="stats" id="stats"></div>
</header>
<nav id="tabs"></nav>
<main>
  <div class="toolbar" id="toolbar">
    <input type="search" id="q" placeholder="Search…">
    <label id="ftwrap"><input type="checkbox" id="ft"> include page text</label>
    <details class="cols" id="colsbox"><summary class="btn">Columns ▾</summary><div class="menu" id="colmenu"></div></details>
    <button class="btn" id="csv">Export CSV</button>
    <button class="btn" id="json">Export JSON</button>
    <span class="count" id="count"></span>
  </div>
  <div class="tablewrap" id="tablewrap"><table><thead id="thead"></thead><tbody id="tbody"></tbody></table></div>
  <div id="tree" hidden></div>
  <div class="pager" id="pager"></div>
</main>
<aside id="drawer"><button class="x" id="close">×</button><div id="dbody"></div></aside>
<div id="lightbox">
  <button id="lbprev" title="Previous (←)">‹</button>
  <figure><img id="lbimg" alt=""><figcaption id="lbcap"></figcaption></figure>
  <button id="lbnext" title="Next (→)">›</button>
  <button class="lbclose" id="lbclose" title="Close (Esc)">×</button>
</div>

<script>
const D = __DATA__;
const PAGE_SIZE = 50;
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const $ = id => document.getElementById(id);

const TABS = {
  pages: {label:'Pages', rows:D.pages, detail:true, cols:[
    {k:'path',l:'Path',link:'url'}, {k:'title',l:'Title'}, {k:'status',l:'Status',status:1},
    {k:'depth',l:'Depth',num:1}, {k:'words',l:'Words',num:1}, {k:'n_images',l:'Images',num:1},
    {k:'n_links',l:'Links out',num:1}, {k:'h1',l:'H1'}, {k:'prices',l:'Prices'},
    {k:'description',l:'Meta description',off:1}, {k:'types',l:'Structured data',off:1},
    {k:'lang',l:'Lang',off:1}, {k:'emails',l:'Emails',off:1}, {k:'phones',l:'Phones',off:1},
    {k:'canonical',l:'Canonical',off:1}]},
  products: {label:'Products', rows:D.products, cols:[
    {k:'image',l:'',img:1}, {k:'name',l:'Name',link:'url'}, {k:'price',l:'Price',num:1},
    {k:'currency',l:'Currency'}, {k:'availability',l:'Availability'}, {k:'sku',l:'SKU'},
    {k:'brand',l:'Brand'}, {k:'page',l:'Page'}, {k:'description',l:'Description',off:1}]},
  images: {label:'Images', rows:D.images, cols:[
    {k:'src',l:'',img:1}, {k:'alt',l:'Alt text'}, {k:'page',l:'Found on',link:'page_url'}, {k:'src',l:'Image URL',link:'src',id:'srcurl'}]},
  links: {label:'Links', rows:D.links, cols:[
    {k:'source',l:'From',link:'source_url'}, {k:'target',l:'To',link:'target'},
    {k:'text',l:'Anchor text'}, {k:'internal',l:'Internal',bool:1}]},
  tree: {label:'Sitemap', rows:D.pages, tree:true, cols:[]}
};
Object.values(TABS).forEach(t => { t.off = new Set(t.cols.filter(c=>c.off).map(c=>c.k)); t.sort=null; t.dir=1; t.page=0; });
let cur = 'pages', filtered = [];

/* ---------- header ---------- */
$('site').textContent = D.name;
const nWords = D.pages.reduce((a,p)=>a+p.words,0);
$('stats').innerHTML = [['Pages',D.pages.length],['Products',D.products.length],['Images',D.images.length],
  ['Links',D.links.length],['Words',nWords.toLocaleString()]].map(([l,v])=>`<div class="stat"><b>${v}</b><span>${l}</span></div>`).join('');
$('tabs').innerHTML = Object.entries(TABS).map(([k,t])=>
  `<button data-t="${k}">${t.label}${t.tree?'':`<i>${t.rows.length}</i>`}</button>`).join('');
$('tabs').onclick = e => { const b=e.target.closest('button'); if(b){ cur=b.dataset.t; draw(true); } };

/* ---------- table ---------- */
const visCols = () => TABS[cur].cols.filter(c => !TABS[cur].off.has(c.id||c.k) );
function val(r,c){ return r[c.k]; }

function cell(r,c){
  const v = val(r,c);
  if(c.img) return v ? `<img class="thumb zoom" loading="lazy" src="${esc(v)}" data-full="${esc(v)}" data-cap="${esc(r.name||r.alt||'')}" title="Click to enlarge" onerror="this.style.visibility='hidden'">` : '';
  if(c.status) return `<span class="tag ${v<400?'ok':'bad'}">${esc(v)}</span>`;
  if(c.bool) return v ? '<span class="tag">internal</span>' : '<span class="tag bad">external</span>';
  let s = String(v ?? ''); if(s.length>140) s = s.slice(0,139)+'…';
  if(c.link && r[c.link]) return `<a href="${esc(r[c.link])}" target="_blank" rel="noopener" onclick="event.stopPropagation()">${esc(s)}</a>`;
  return esc(s);
}

function applyFilter(){
  const t = TABS[cur], q = $('q').value.trim().toLowerCase(), ft = $('ft').checked && t.detail;
  let rows = t.rows;
  if(q){
    const keys = t.cols.map(c=>c.k);
    rows = rows.filter(r => keys.some(k => String(r[k]??'').toLowerCase().includes(q)) || (ft && r.text.toLowerCase().includes(q)));
  }
  if(t.sort){
    const k=t.sort, d=t.dir;
    rows = [...rows].sort((a,b)=>{
      const x=a[k], y=b[k];
      if(typeof x==='number' && typeof y==='number') return (x-y)*d;
      const nx=parseFloat(x), ny=parseFloat(y);
      if(!isNaN(nx)&&!isNaN(ny)&&String(nx)===String(x)&&String(ny)===String(y)) return (nx-ny)*d;
      return String(x??'').localeCompare(String(y??''),undefined,{numeric:true})*d;
    });
  }
  filtered = rows;
}

function drawTable(){
  const t = TABS[cur], cols = visCols();
  applyFilter();
  const pages = Math.max(1, Math.ceil(filtered.length/PAGE_SIZE));
  t.page = Math.min(t.page, pages-1);
  $('thead').innerHTML = '<tr>' + cols.map(c=>`<th data-k="${esc(c.k)}" class="${c.num?'num ':''}${t.sort===c.k?'on':''}">${esc(c.l)}${t.sort===c.k?(t.dir>0?' ▲':' ▼'):''}</th>`).join('') + '</tr>';
  const slice = filtered.slice(t.page*PAGE_SIZE, (t.page+1)*PAGE_SIZE);
  $('tbody').innerHTML = slice.length ? slice.map((r,i)=>
    `<tr class="${t.detail?'click':''}" data-i="${t.page*PAGE_SIZE+i}">` + cols.map(c=>`<td class="${c.num?'num':''}">${cell(r,c)}</td>`).join('') + '</tr>').join('')
    : `<tr><td class="empty" colspan="${cols.length||1}">No rows${t.rows.length?' match your search':' – nothing was found for this tab'}.</td></tr>`;
  $('count').textContent = `${filtered.length.toLocaleString()} of ${t.rows.length.toLocaleString()} rows`;
  $('pager').innerHTML = pages>1 ? `<button class="btn" data-p="-1" ${t.page===0?'disabled':''}>‹ Prev</button>
    <span>Page ${t.page+1} / ${pages}</span><button class="btn" data-p="1" ${t.page>=pages-1?'disabled':''}>Next ›</button>` : '';
}

$('thead').onclick = e => { const th=e.target.closest('th'); if(!th) return; const t=TABS[cur], k=th.dataset.k;
  if(t.sort===k) t.dir*=-1; else { t.sort=k; t.dir=1; } drawTable(); };
$('pager').onclick = e => { const b=e.target.closest('button'); if(!b) return; TABS[cur].page += +b.dataset.p; drawTable(); $('tablewrap').scrollTop=0; };
$('tbody').onclick = e => {
  const z = e.target.closest('img.zoom');
  if(z){ openLightbox(z); return; }
  const tr = e.target.closest('tr.click'); if(tr) openDrawer(filtered[+tr.dataset.i]);
};

/* ---------- image lightbox ---------- */
let lbList = [], lbIdx = 0;
function openLightbox(el){ lbList = [...document.querySelectorAll('#tbody img.zoom')]; lbIdx = lbList.indexOf(el); showLb(); }
function showLb(){
  const el = lbList[lbIdx]; if(!el) return;
  $('lbimg').src = el.dataset.full;
  $('lbcap').textContent = (el.dataset.cap || '') + (lbList.length > 1 ? `  (${lbIdx+1}/${lbList.length})` : '');
  $('lightbox').classList.add('open');
}
function closeLb(){ $('lightbox').classList.remove('open'); $('lbimg').removeAttribute('src'); }
function stepLb(d){ if(!lbList.length) return; lbIdx = (lbIdx + d + lbList.length) % lbList.length; showLb(); }
$('lbclose').onclick = closeLb;
$('lbprev').onclick = () => stepLb(-1);
$('lbnext').onclick = () => stepLb(1);
$('lightbox').onclick = e => { if(e.target.id === 'lightbox' || e.target.tagName === 'FIGURE') closeLb(); };
$('q').oninput = () => { TABS[cur].page=0; drawTable(); };
$('ft').onchange = () => { TABS[cur].page=0; drawTable(); };

function drawColMenu(){
  const t=TABS[cur];
  $('colmenu').innerHTML = t.cols.map(c=>{ const id=c.id||c.k; return `<label><input type="checkbox" data-k="${esc(id)}" ${t.off.has(id)?'':'checked'}> ${esc(c.l||'Thumbnail')}</label>`; }).join('');
}
$('colmenu').onchange = e => { const t=TABS[cur], k=e.target.dataset.k; e.target.checked ? t.off.delete(k) : t.off.add(k); drawTable(); };

/* ---------- export ---------- */
function download(name, text, type){
  const a=document.createElement('a'); a.href=URL.createObjectURL(new Blob([text],{type})); a.download=name; a.click(); URL.revokeObjectURL(a.href);
}
$('csv').onclick = () => {
  const cols = visCols().filter(c=>!c.img);
  const q = v => '"' + String(v??'').replace(/"/g,'""') + '"';
  const lines = [cols.map(c=>q(c.l)).join(',')].concat(filtered.map(r=>cols.map(c=>q(val(r,c))).join(',')));
  download(`${cur}.csv`, '\ufeff' + lines.join('\n'), 'text/csv;charset=utf-8');
};
$('json').onclick = () => download(`${cur}.json`, JSON.stringify(filtered, null, 2), 'application/json');

/* ---------- sitemap tree ---------- */
function drawTree(){
  const root = {kids:{}, n:0};
  D.pages.forEach((p,i)=>{
    let node = root; root.n++;
    const segs = p.path.split('/').filter(Boolean);
    segs.forEach(s=>{ node = node.kids[s] = node.kids[s] || {kids:{}, n:0}; node.n++; });
    node.page = i;
  });
  const render = (node,name) => {
    const ks = Object.keys(node.kids).sort();
    const label = `${esc(name)}<span class="n">${node.n}</span>`;
    const self = node.page!==undefined ? `<div class="leaf" data-i="${node.page}">↳ ${esc(D.pages[node.page].title||'(this page)')}</div>` : '';
    if(!ks.length) return `<li><div class="leaf" data-i="${node.page}">${label} — ${esc(D.pages[node.page].title||'')}</div></li>`;
    return `<li><details ${name==='/'?'open':''}><summary>${label}</summary><ul>${self}${ks.map(k=>render(node.kids[k],k)).join('')}</ul></details></li>`;
  };
  $('tree').innerHTML = '<ul>' + render(root,'/') + '</ul>';
}
$('tree').onclick = e => { const l=e.target.closest('.leaf'); if(l) openDrawer(D.pages[+l.dataset.i]); };

/* ---------- drawer ---------- */
function openDrawer(p){
  if(!p) return;
  const h = Object.entries(p.headings||{}).map(([k,v])=>`<div><b>${k.toUpperCase()}</b> ${v.map(esc).join(' · ')}</div>`).join('') || '<i>none</i>';
  const row = (k,v) => v ? `<dt>${k}</dt><dd>${esc(v)}</dd>` : '';
  $('dbody').innerHTML = `
    <h2>${esc(p.title||p.path)}</h2>
    <a href="${esc(p.url)}" target="_blank" rel="noopener">${esc(p.url)}</a>
    <h3>Overview</h3>
    <dl>${row('Status',p.status)}${row('Depth',p.depth)}${row('Words',p.words)}${row('Language',p.lang)}
    ${row('Meta description',p.description)}${row('Prices',p.prices)}${row('Structured data',p.types)}
    ${row('Emails',p.emails)}${row('Phones',p.phones)}${row('Canonical',p.canonical)}</dl>
    <h3>Headings</h3>${h}
    <h3>Images (${p.n_images})</h3>
    <div class="gallery">${(p.imgs||[]).slice(0,36).map(i=>`<a href="${esc(i.src)}" target="_blank" title="${esc(i.alt)}"><img loading="lazy" src="${esc(i.src)}" onerror="this.style.visibility='hidden'"></a>`).join('')}</div>
    <h3>Page text</h3><pre>${esc(p.text.slice(0,8000))}${p.text.length>8000?'\n… (truncated)':''}</pre>`;
  $('drawer').classList.add('open');
}
$('close').onclick = () => $('drawer').classList.remove('open');
document.addEventListener('keydown', e => {
  const lb = $('lightbox').classList.contains('open');
  if(e.key === 'Escape'){ if(lb) closeLb(); else $('drawer').classList.remove('open'); }
  else if(lb && e.key === 'ArrowLeft') stepLb(-1);
  else if(lb && e.key === 'ArrowRight') stepLb(1);
});

/* ---------- main draw ---------- */
function draw(switched){
  const t = TABS[cur];
  document.querySelectorAll('#tabs button').forEach(b=>b.classList.toggle('on', b.dataset.t===cur));
  const isTree = !!t.tree;
  $('tablewrap').hidden = isTree; $('tree').hidden = !isTree; $('pager').hidden = isTree;
  ['q','csv','json'].forEach(id => $(id).style.display = isTree ? 'none' : '');
  $('colsbox').style.display = isTree ? 'none' : ''; $('ftwrap').style.display = t.detail ? '' : 'none';
  $('count').textContent = '';
  if(switched){ $('q').value=''; }
  if(isTree){ drawTree(); return; }
  drawColMenu(); drawTable();
}
draw(true);
</script>
</body>
</html>
"""


# --------------------------------------------------------------------------- #
def main(argv=None):
    ap = argparse.ArgumentParser(description="Build a Web Scraper-style data viewer")
    ap.add_argument("folder", nargs="?", help="Folder containing pages.jsonl (default: auto-detect in ./output)")
    ap.add_argument("--open", action="store_true", help="Open the viewer in your browser")
    args, _ = ap.parse_known_args(argv)

    data_dir = find_data_dir(args.folder)
    data = build_data(data_dir)
    payload = json.dumps(data, ensure_ascii=False).replace("</", "<\\/")
    html = TEMPLATE.replace("__DATA__", payload)

    out = data_dir / "viewer.html"
    out.write_text(html, encoding="utf-8")
    print(f"{len(data['pages'])} pages, {len(data['products'])} products, "
          f"{len(data['images'])} images, {len(data['links'])} links")
    print(f"Viewer -> {out.resolve()}")
    if args.open:
        webbrowser.open(out.resolve().as_uri())


if __name__ == "__main__":
    main()
