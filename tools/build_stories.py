#!/usr/bin/env python3
"""旅行筆記:把已發佈的 IG 帖文、Reel 整理成網頁。

  python3 tools/build_stories.py --import [slug…]  # 匯入清單裡還沒匯入的;寫 slug 會重新匯入那幾篇
                                                   # (需要本機有 Sona repo、cwebp、ffmpeg、Pillow)
  python3 tools/build_stories.py            # 只用 docs/data/stories.json 重新產生頁面

平常不用手動:tools/auto_stories.py 會把新發佈的帖文自動加進 docs/data/stories.json。
手動清單在 tools/stories.json。只收已經在 IG 發佈的內容(posts.json 找不到短碼就中止)。
"""
import html
import json
import os
import pathlib
import re
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
DOCS = ROOT / "docs"
DATA = DOCS / "data" / "stories.json"
SITE = "https://offdayz.sssuni.com"
# 影片直接走 GitHub Pages:Worker 不轉送 Range,iPhone Safari 會播不到
VIDEO = "https://sssunwl.github.io/offdayz"
SERIES = {"walk": "實地走一趟", "leave": "請假攻略", "idea": "想去的地方"}
NUM = "①②③④⑤⑥⑦⑧⑨"
e = html.escape

# ---------- 匯入 ----------
DROP = re.compile(r"^(#|💾|👉|收藏|存起來|你的 Bucket List|每段假的日期和訂票連結)")


def clean(caption, replace):
    text = "\n".join(l.rstrip() for l in caption.split("\n") if not DROP.match(l))
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    for a, b in replace:
        if a not in text:
            sys.exit(f"replace 找不到:{a}")
        text = text.replace(a, b)
    lead, _, body = text.partition("\n")
    return re.sub(r"^[^｜]*｜", "", lead).strip(), body.strip()


def crop(src, dst, s):
    """封面裁成 4:5、寬 900;分享圖 1200×630。"""
    from PIL import Image
    im = Image.open(src).convert("RGB")
    w, h = im.size
    cw, ch = (w, round(w * 5 / 4)) if w * 5 / 4 <= h else (round(h * 4 / 5), h)
    x, y = round((w - cw) * s.get("crop_x", .5)), round((h - ch) * s.get("crop_y", .5))
    im = im.crop((x, y, x + cw, y + ch)).resize((900, 1125))
    im.save(dst / "cover.webp", quality=80)
    im.crop((0, 300, 900, 773)).resize((1200, 630)).save(dst / "og.jpg", quality=82)


def webp(src, dst, width):
    subprocess.run(["cwebp", "-quiet", "-q", "80", "-resize", str(width), "0", str(src), "-o", str(dst)], check=True)


def do_import(force=()):
    old = json.loads(DATA.read_text())["stories"] if DATA.exists() else []
    have = {s["slug"] for s in old} - set(force)
    sona = pathlib.Path(os.environ.get("SONA_DIR", ROOT.parents[2] / "SonaSNS-Platform"))
    base = sona / "brands" / "OFFDAYZ"
    drafts = base / "drafts"
    posts = {p["permalink"].rstrip("/").split("/")[-1]: p for p in json.loads((base / "organic/posts.json").read_text())}
    out = []
    for s in json.loads((ROOT / "tools/stories.json").read_text())["stories"]:
        if s["slug"] in have:
            continue
        missing = [c for c in s["posts"] if c not in posts]
        if missing:
            sys.exit(f"{s['slug']}:IG 還沒發佈或還沒抓到 {missing}")
        ig = [posts[c] for c in s["posts"]]
        lead, body = clean(ig[0]["caption"], s.get("replace", []))
        d = DOCS / "stories" / s["slug"]
        d.mkdir(parents=True, exist_ok=True)
        crop(drafts / s["cover"], d, s)
        n = 0
        if "slides" in s:
            pre, a, b = s["slides"]
            for i in range(a, b + 1):
                n += 1
                webp(drafts / f"{pre}{i}.jpg", d / f"{n}.webp", 1080)
        if "reel" in s:
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(drafts / s["reel"]), "-c", "copy", "-an",
                            "-movflags", "+faststart", str(d / "reel.mp4")], check=True)
            webp(base / f"organic/thumbs/ig_{s['reel_thumb']}.jpg", d / "poster.webp", 720)
        keep = {k: s[k] for k in ("slug", "title", "series", "place", "no", "until", "links", "sources") if k in s}
        out.append({**keep, "date": min(p["published_at"] for p in ig)[:10], "lead": lead, "body": body, "slides": n,
                    "reel": "reel" in s, "ig": [["Reel" if p["type"] == "REELS" else "圖文", p["permalink"]] for p in ig]})
    new = {s["slug"]: s for s in out}
    save([new.pop(s["slug"], s) for s in old], list(new.values()))


def save(old, new=()):
    """新的放最前面。"""
    DATA.write_text(json.dumps({"stories": [*new, *old]}, ensure_ascii=False, indent=1) + "\n")


# ---------- 內文 ----------
EMOJI = re.compile("^[\U0001F000-\U0001FAFF\u2300-\u23FF\u2600-\u27BF\uFE0F]+\\s*")


def bold(t, sep="｜"):
    a, m, b = t.partition(sep)
    return f"<b>{e(a)}</b>　{e(b)}" if m and b and len(a) <= 22 else e(t)


def render(body):
    out = []
    for block in re.split(r"\n\s*\n", body):
        lines = [l.strip() for l in block.split("\n") if l.strip()]
        items = []

        def flush():
            if items:
                out.append("<ul>" + "".join(f"<li>{i}</li>" for i in items) + "</ul>")
                items.clear()
        # 一行標題+一長串沒有項目符號的短行(例如 9 個連假)當清單
        listy = len(lines) > 4 and all(l[0] not in "・" + NUM for l in lines[1:])
        for i, l in enumerate(lines):
            follow = i + 1 < len(lines)
            if l[0] == "・":
                items.append(bold(l[1:]) if "｜" in l else bold(l[1:], "："))
            elif l[0] in NUM and "｜" not in l and (not follow or lines[i + 1][0] in NUM or i and lines[i - 1][0] in NUM):
                items.append(f'<span class="st-n">{NUM.index(l[0]) + 1}</span> {bold(l[1:].strip(), "：")}')
            elif l[0] in NUM:
                flush()
                head, _, rest = l[1:].strip().partition("：")
                out.append(f'<h2><span class="st-n">{NUM.index(l[0]) + 1}</span>{e(head)}</h2>')
                if rest:
                    out.append(f"<p>{e(rest)}</p>")
            elif i == 0 and follow and (listy and len(l) <= 12 or l.endswith("：") or lines[1][0] == "・" or (EMOJI.match(l) and "｜" not in l and not EMOJI.match(lines[1]))):
                out.append(f"<h2>{e(EMOJI.sub('', l).rstrip('：'))}</h2>")
            elif listy:
                items.append(e(l))
            elif l.endswith("：") and follow:
                flush()
                out.append(f"<h3>{e(l.rstrip('：'))}</h3>")
            else:
                flush()
                out.append(f"<p>{bold(l)}</p>")
        flush()
    return "\n".join(out)


# ---------- 頁面 ----------
def chrome(up):
    """站頭、站尾跟目的地頁同一份。"""
    src = (DOCS / "destinations/index.html").read_text()
    head = re.search(r'<header class="site-header".*?</header>', src, re.S)[0].replace(' aria-current="page"', "")
    foot = re.search(r'<footer class="site-footer".*?</footer>', src, re.S)[0]
    head = head.replace('<a href="../stories/"', '<a href="../stories/" aria-current="page"')
    return head.replace('"../', f'"{up}'), foot.replace('"../', f'"{up}')


def page(up, path, title, desc, main, og, ld=None):
    head, foot = chrome(up)
    ldj = f'\n<script type="application/ld+json">{json.dumps(ld, ensure_ascii=False)}</script>' if ld else ""
    return f"""<!DOCTYPE html>
<html lang="zh-Hant">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<title>{e(title)} · OffDayz</title>
<meta name="description" content="{e(desc)}">
<link rel="canonical" href="{SITE}/{path}">
<meta property="og:title" content="{e(title)}">
<meta property="og:description" content="{e(desc)}">
<meta property="og:url" content="{SITE}/{path}">
<meta property="og:type" content="article">
<meta property="og:image" content="{SITE}/{og}">
<meta name="twitter:card" content="summary_large_image">
<link rel="icon" href="data:image/svg+xml,<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 100 100'><text y='.9em' font-size='90'>☀️</text></svg>">
<link rel="stylesheet" href="{up}assets/sosol.css">
<link rel="stylesheet" href="{up}assets/magazine.css">
<link rel="stylesheet" href="{up}stories/stories.css">{ldj}
</head>
<body>
<a class="skip-link" href="#main">跳到主要內容</a>
{head}
<main id="main" class="column-main">
{main}
</main>
{foot}
<script src="{up}assets/site.js"></script>
<script src="{up}stories/stories.js"></script>
</body>
</html>
"""


def series(s):
    return SERIES[s["series"]] + (f" No.{s['no']}" if "no" in s else "")


def card(s, base, lazy=True):
    until = f' data-until="{s["until"]}"' if "until" in s else ""
    film = '<span class="st-film">▶ 有影片</span>' if s["reel"] else ""
    return f"""<a class="st-card" href="{base}{s['slug']}/" data-series="{s['series']}"{until}>
<span class="st-pic"><img src="{base}{s['slug']}/cover.webp" alt="" width="900" height="1125"{' loading="lazy"' if lazy else ''}>{film}</span>
<span class="st-meta">{series(s)} · {e(s['place'])}</span>
<b>{e(s['title'])}</b>
</a>"""


def mast(up, right):
    return f"""<div class="masthead"><a class="mast-logo" href="{up}">Off<i>Dayz</i></a><div class="issue"><span>TRAVEL NOTES</span><br>HK · TPE DEPARTURES</div></div>
<div class="dateline"><span>旅行筆記</span><span>{right}</span></div>"""


def related(s, stories):
    """沒有手動指定時,接同地點的其他筆記。"""
    if s.get("links"):
        return s["links"]
    same = [o for o in stories if o["slug"] != s["slug"] and o["place"] == s["place"]]
    return [[f"../{o['slug']}/", o["title"]] for o in same[:3]]


def story_page(s, stories):
    slug, title, until, n = s["slug"], e(s["title"]), s.get("until"), s["slides"]
    facts = [("系列", series(s)), ("適用" if s["series"] == "leave" else "地點", s["place"]), ("發佈", s["date"].replace("-", "."))]
    if until:
        facts.append(("活動到", until.replace("-", ".")))
    facts = "".join(f"<div><dt>{k}</dt><dd>{e(v)}</dd></div>" for k, v in facts)
    ended = f'<p class="st-ended" data-ended="{until}" hidden>這個活動已經結束，內容留作下次參考。</p>' if until else ""
    video = f"""<figure class="st-reel"><video controls playsinline preload="none" poster="poster.webp" src="{VIDEO}/stories/{slug}/reel.mp4" aria-label="{title}（影片，無聲）"></video><figcaption>影片無聲，約半分鐘</figcaption></figure>""" if s["reel"] else ""
    slides = ""
    if n:
        pics = "".join(f'<a href="{i}.webp" target="_blank" rel="noopener"><img src="{i}.webp" alt="{title}，圖卡 {i}／{n}" width="1080" height="1350" loading="lazy" decoding="async"></a>' for i in range(1, n + 1))
        slides = f'<section class="feature-sheet kraft"><div class="section-head"><h2 class="mag-heading">圖卡 <i>Cards</i></h2></div><p class="sheet-lead">點開看大圖，方便存進手機。</p><div class="st-slides" tabindex="0" role="group" aria-label="圖卡，可左右滑動">{pics}</div></section>'
    links = "".join(f'<a class="toc-row" href="{e(u)}"><span><b>{e(t)}</b></span><span class="toc-dots"></span><strong>→</strong></a>' for u, t in related(s, stories))
    src = "".join(f'<li><a href="{e(u)}" target="_blank" rel="noopener">{e(t)}</a></li>' for t, u in s["sources"])
    src = f'<div class="st-src"><h2>資料來源</h2><ul>{src}</ul></div>' if src else ""
    ig = "".join(f'<a class="st-ig" href="{e(u)}" target="_blank" rel="noopener">在 Instagram 看{" " + k if k == "Reel" else k} →</a>' for k, u in s["ig"])
    main = f"""<div class="cover-wrap feature-wrap"><span class="paper-tape" aria-hidden="true"></span><article class="column-masthead">
{mast('../../', e(s['place']))}
<div class="st-open"><div class="photo-print st-cover"><img src="cover.webp" alt="{title}" width="900" height="1125"></div>
<div><h1>{title}</h1><p class="cover-lead">{e(s['lead'])}</p>
<dl class="st-facts">{facts}</dl>
{ended}</div></div>
<div class="st-body{' has-reel' if video else ''}">{video}<div class="st-text">
{render(s['body'])}
<p class="st-igs">{ig}</p></div></div>
</article></div>
{slides}
<section class="feature-sheet"><div class="section-head"><h2 class="mag-heading">接著看 <i>Next</i></h2><a class="section-link" href="../">全部筆記 →</a></div>{links}{src}</section>"""
    ld = {"@context": "https://schema.org", "@type": "Article", "headline": s["title"], "description": s["lead"],
          "datePublished": s["date"], "image": f"{SITE}/stories/{slug}/og.jpg",
          "mainEntityOfPage": f"{SITE}/stories/{slug}/", "inLanguage": "zh-Hant",
          "author": {"@type": "Organization", "name": "OffDayz", "url": SITE + "/"}}
    return page("../../", f"stories/{slug}/", s["title"], s["lead"], main, f"stories/{slug}/og.jpg", ld)


def build():
    stories = json.loads(DATA.read_text())["stories"]
    root = DOCS / "stories"
    for s in stories:
        (root / s["slug"] / "index.html").write_text(story_page(s, stories))
    chips = '<button type="button" class="on" data-f="all" aria-pressed="true">全部</button>' + "".join(
        f'<button type="button" data-f="{k}" aria-pressed="false">{v}</button>' for k, v in SERIES.items())
    main = f"""<div class="cover-wrap feature-wrap"><span class="paper-tape" aria-hidden="true"></span><div class="column-masthead">
{mast('../', 'Travel Notes')}
<div class="st-intro"><h1>旅行筆記</h1><p class="cover-lead">我們走過的地方，和每段假怎麼請。Instagram 上發過的帖文和影片，都整理在這裡。</p>
<div class="toggle st-filter" role="group" aria-label="筆記分類">{chips}</div></div>
<div class="st-grid">{''.join(card(s, '', i > 3) for i, s in enumerate(stories))}</div>
</div></div>"""
    (root / "index.html").write_text(page("../", "stories/", "旅行筆記", "OffDayz 的實地走訪、請假攻略和想去的地方，圖文和影片整理在一起。",
                                          main, f"stories/{stories[0]['slug']}/og.jpg"))
    # 首頁:最新四篇寫進標記之間
    home = DOCS / "index.html"
    cards = "".join(card(s, "stories/") for s in stories[:4])
    block = f"""<!-- stories:start 由 tools/build_stories.py 產生 -->
<section class="sheet" id="stories"><div class="section-head"><h2 class="mag-heading"><span>NEW</span>旅行筆記 <i>Travel Notes</i></h2><a class="section-link" href="stories/">翻閱全部 →</a></div><div class="st-grid st-home">{cards}</div></section>
<!-- stories:end -->"""
    text, n = re.subn(r"<!-- stories:start.*?<!-- stories:end -->", lambda _: block, home.read_text(), flags=re.S)
    if n != 1:
        sys.exit("首頁缺 stories 標記")
    home.write_text(text)
    print(f"{len(stories)} 篇")


if __name__ == "__main__":
    if "--import" in sys.argv:
        do_import(sys.argv[sys.argv.index("--import") + 1:])
    build()
