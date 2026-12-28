#!/usr/bin/env python3
"""把 IG @offdayz_ 新發佈的帖文、Reel 自動加進旅行筆記。

  python3 tools/auto_stories.py                # 只更新檔案,不 commit
  python3 tools/auto_stories.py --posts F --items F   # 用指定檔案測試

- 只處理 posts.json(IG 實際抓到)裡還沒收錄的帖文。
- 圖文:用連結短碼對 Sona 內容計劃,取標題、來源、圖卡。
- Reel:用「No.xx」對 Sona drafts/*/reel 的影片。
- 同一集數,圖文配 Reel 時合成一頁;其餘各自一頁。
- 對不到原稿的不上站,列在結尾(exit 3),不影響其他篇。
"""
import argparse
import hashlib
import json
import os
import pathlib
import re
import subprocess
import sys
import urllib.request

import build_stories as B

SKIP = {"DhMdmwSm-1v"}  # 開帳介紹
SONA = pathlib.Path(os.environ.get("SONA_DIR", "/Users/sws/Sun/Claude/SonaSNS-Platform"))
BASE = SONA / "brands" / "OFFDAYZ"
SERIES = {"field": "walk", "guide": "leave", "calendar": "leave", "next": "leave"}
NO = re.compile(r"No\.(\d\d)(?![–\-\d])")


def code(url):
    return (url or "").rstrip("/").split("/")[-1]


def fetch_items():
    key = json.loads((pathlib.Path.home() / ".config/sonasns/supabase.json").read_text())["service_role_key"]
    base = re.search(r"https://[\w-]+\.supabase\.co", (SONA / "sona.config.js").read_text())[0]
    req = urllib.request.Request(base + "/rest/v1/content_items?external_key=like.offdayz*&status=eq.published&select=external_key,title,published_url,media,source_refs,metadata&limit=1000",
                                 headers={"apikey": key, "Authorization": "Bearer " + key})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r)


def sources(item):
    """只留公開來源,去掉內部註記。"""
    out = []
    for r in item.get("source_refs") or []:
        url = r.get("url", "")
        if not url.startswith("http") or "github.com/sssunwl" in url or "sssuni.com" in url:
            continue
        title = re.sub(r"（[^）]*(SS|IMG_)[^）]*）", "", re.split(r"[；;]", r.get("title") or url)[0]).strip()
        out.append([title, url])
    return out


def slide_files(item, tmp):
    """圖卡檔名是內容雜湊:先找本機原檔,沒有就下載,兩種都核對雜湊。"""
    local = {hashlib.sha256(f.read_bytes()).hexdigest(): f for f in (BASE / "drafts").glob("*/**/out/*.jpg")}
    out = []
    for m in sorted((m for m in item["media"] if m.get("role", "feed") == "feed"), key=lambda m: m.get("page", 0)):
        h = re.search(r"/([0-9a-f]{64})\.", m["url"])[1]
        if h not in local:
            with urllib.request.urlopen(m["url"], timeout=60) as r:
                data = r.read()
            if hashlib.sha256(data).hexdigest() != h:
                raise ValueError("圖卡雜湊不符")
            local[h] = tmp / f"{h}.jpg"
            local[h].write_bytes(data)
        out.append(local[h])
    if not out:
        raise ValueError("沒有圖卡")
    return out


def reel_file(no):
    hits = []
    for spec in (BASE / "drafts").glob("*/reel/**/*.json"):
        d = json.loads(spec.read_text())
        if isinstance(d, dict) and any(o.get("type") == "hook" and f"No.{no}" in o.get("k", "") for o in d.get("ov", [])):
            f = spec.with_name(d["id"] + ".mp4")
            if f.exists():
                hits.append((d["id"], f))
    if len(hits) != 1:
        raise ValueError(f"No.{no} 對到 {len(hits)} 條影片")
    return hits[0]


def text(post):
    lead, body = B.clean(post["caption"], [])
    return re.sub(r"^實地走一趟 No\.[\d–\-]+[：｜]\s*", "", lead), body


def place(caption):
    first = caption.split("\n")[0]
    m = re.match(r"📍目的地：([^｜]+)｜", first) or re.match(r"📍([^｜]*出發)｜", first)
    if m:
        return m[1].strip()
    return next((p for p in ("澳門", "香港", "台北", "台灣", "北海道", "東京", "沖繩", "首爾", "釜山", "曼谷", "清邁") if p in first), "旅行")


def add_slides(d, files):
    for i, f in enumerate(files, 1):
        B.webp(f, d / f"{i}.webp", 1080)


def add_reel(d, post, f):
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(f), "-c", "copy", "-an", "-movflags", "+faststart", str(d / "reel.mp4")], check=True)
    B.webp(SONA / post["thumb_local"], d / "poster.webp", 720)


def add(post, stories, items, tmp):
    c, reel = code(post["permalink"]), post["type"] == "REELS"
    item = items.get(c)
    if not reel and not item:
        raise ValueError("Sona 內容計劃對不到這篇圖文")
    no = NO.search(post["caption"].split("\n")[0]) or (item and NO.search(item["title"]))
    no = no and no[1]
    link = ["Reel" if reel else "圖文", post["permalink"]]
    lead, body = text(post)
    if reel:
        if not no:
            raise ValueError("Reel 文案第一行沒有 No.xx,找不到影片")
        rid, video = reel_file(no)
    else:
        slides = slide_files(item, tmp)
        title = re.sub(r"^[^：]*：", "", item["title"], count=1) if "：" in item["title"] else item["title"]
    # 同一集:一邊只有圖文、一邊只有 Reel → 合成一頁
    mate = next((s for s in stories if no and s.get("no") == no and (not s["reel"] if reel else not s["slides"])), None)
    if mate:
        d = B.DOCS / "stories" / mate["slug"]
        if reel:
            add_reel(d, post, video)
            mate["reel"] = True
            mate["ig"].append(link)
        else:
            add_slides(d, slides)
            B.crop(slides[0], d, {})
            mate.update(title=title, lead=lead, body=body, slides=len(slides), sources=sources(item))
            mate["ig"].insert(0, link)
        return mate["slug"]
    if reel:
        slug = f"reel-{rid}"
        m = post["caption"].split("\n")[0].partition("｜")[2]
        title = re.split("[\U0001F000-\U0001FAFF\u2600-\u27BF]", m)[0].strip(" ，")
        s = {"series": "walk", "sources": []}
    else:
        slug = re.sub(r"[^a-z0-9]+", "-", item["external_key"].split(":", 1)[1].lower()).strip("-")
        s = {"series": SERIES.get((item["metadata"] or {}).get("series"), "idea"), "sources": sources(item)}
    if not title or not lead or any(o["slug"] == slug for o in stories):
        raise ValueError(f"標題或網址有問題:{slug}")
    d = B.DOCS / "stories" / slug
    d.mkdir(parents=True, exist_ok=True)
    if reel:
        add_reel(d, post, video)
        B.crop(SONA / post["thumb_local"], d, {"crop_y": .25})
    else:
        add_slides(d, slides)
        B.crop(slides[0], d, {})
    s.update(slug=slug, title=title, place=place(post["caption"]), links=[], date=post["published_at"][:10], lead=lead, body=body,
             slides=0 if reel else len(slides), reel=reel, ig=[link], auto=True)
    if no:
        s["no"] = no
    stories.insert(0, s)
    return slug


def main():
    import tempfile
    a = argparse.ArgumentParser()
    a.add_argument("--posts", default=str(BASE / "organic/posts.json"))
    a.add_argument("--items")
    a = a.parse_args()
    stories = json.loads(B.DATA.read_text())["stories"]
    have = {code(u) for s in stories for _, u in s["ig"]} | SKIP
    posts = [p for p in json.loads(pathlib.Path(a.posts).read_text()) if p["platform"] == "IG" and code(p["permalink"]) not in have]
    if not posts:
        print("沒有新帖文")
        return 0
    items = json.loads(pathlib.Path(a.items).read_text()) if a.items else fetch_items()
    items = {code(x["published_url"]): x for x in items if x.get("published_url")}
    bad = []
    with tempfile.TemporaryDirectory() as t:
        for p in sorted(posts, key=lambda p: p["published_at"]):
            try:
                print("加入", add(p, stories, items, pathlib.Path(t)))
            except (ValueError, KeyError, TypeError, OSError, subprocess.CalledProcessError) as x:
                bad.append(f"{p['permalink']} {type(x).__name__}:{x}")
    B.save(stories)
    B.build()
    for b in bad:
        print("略過", b)
    return 3 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
