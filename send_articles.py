"""
Substack / Official Sources -> Discord Daily Poster (Curated)

قائمة مختارة من المصادر الموثوقة في ثلاثة مجالات: الطب، الثقافة، والدين الإسلامي.
كل يوم يختار مجلة/مصدراً عشوائياً لم يُنشر منه مؤخراً، يجلب أحدث مقالة عبر
تغذية RSS، يترجم العنوان ومقتطفاً طويلاً من نص المقالة إلى العربية،
ثم ينشرها في ديسكورد على شكل Embed أنيق.
"""

import datetime
import json
import os
import pathlib
import random
import re
import textwrap
import time

import feedparser
import requests
from bs4 import BeautifulSoup

WEBHOOK_URL = os.environ["WEBHOOK_URL"]

# (الاسم، رابط التغذية RSS)
CATALOG = {
    "medicine": [
        ("Your Local Epidemiologist", "https://yourlocalepidemiologist.substack.com/feed"),
        ("Inside Medicine", "https://insidemedicine.substack.com/feed"),
        ("Ground Truths — Eric Topol", "https://erictopol.substack.com/feed"),
        ("Sensible Medicine", "https://www.sensible-med.com/feed"),
        ("StayCurious Metabolism", "https://staycuriousmetabolism.substack.com/feed"),
        ("Health Nerd", "https://gidmk.substack.com/feed"),
    ],
    "culture": [
        ("Culture Study", "https://annehelen.substack.com/feed"),
        ("The Intrinsic Perspective", "https://www.theintrinsicperspective.com/feed"),
        ("Waking Fiction", "https://wakingfiction.substack.com/feed"),
        ("Footnotes and Tangents", "https://footnotesandtangents.substack.com/feed"),
        ("Res Obscura", "https://resobscura.substack.com/feed"),
        ("The Honest Broker", "https://www.honest-broker.com/feed"),
        ("The Marginalian", "https://www.themarginalian.org/feed"),
        ("History, Etc — Dan Jones", "https://danjones.substack.com/feed"),
        ("The Booker Prizes", "https://thebookerprizes.substack.com/feed"),
    ],
    "islam": [
        ("Quran Mind Maps", "https://quranmindmaps.substack.com/feed"),
        ("Calmed By Quran", "https://calmedbyquran.substack.com/feed"),
        ("Islamic Psychology", "https://islamicpsychologyblog.substack.com/feed"),
        ("Islamic Discourse", "https://islamicdiscourse.substack.com/feed"),
        ("The Great Books of Islam", "https://islamicbooks.substack.com/feed"),
        ("Quran Researcher", "https://quranresearcher.substack.com/feed"),
        ("Salim Badat", "https://salimbadat.substack.com/feed"),
        ("Fikriyya", "https://fikriyya.substack.com/feed"),
        ("The Quran Notes Newsletter", "https://thequrannotesnewsletter.substack.com/feed"),
        ("Muslim Writers' Salon", "https://muslimwriterssalon.substack.com/feed"),
        ("Yaqeen Newsletter", "https://yaqeennewsletter.substack.com/feed"),
        ("Islam and Neuroscience", "https://islamandneuroscience.substack.com/feed"),
    ],
}

CATEGORY_LABELS = {"medicine": "Medicine", "culture": "Culture", "islam": "Islam"}
CATEGORY_COLORS = {"medicine": 0x0EA5E9, "culture": 0xD97706, "islam": 0x2E7D32}

STATE_FILE = pathlib.Path("posted.json")
TRANSLATE_URL = "https://translate.googleapis.com/translate_a/single"
SOURCE_CHARS = 2600      # كمية النص الأصلي المرسلة للترجمة
MIN_SOURCE_CHARS = 700   # أقل طول مقبول لنص المقالة (نتجاوز المقالات القصيرة/المقفلة)
LINE_WIDTH = 70          # عرض السطر بعد الترجمة
MAX_LINES = 20           # أقصى عدد أسطر للمقتطف
MAX_ATTEMPTS = 12
COOLDOWN_DAYS = int(os.environ.get("COOLDOWN_DAYS") or 14)
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/124.0 Safari/537.36"
)

session = requests.Session()
session.headers.update({"User-Agent": USER_AGENT})


def all_publications():
    pubs = []
    for category, items in CATALOG.items():
        for name, feed in items:
            pubs.append({"name": name, "feed": feed, "category": category})
    return pubs


def load_posted():
    if STATE_FILE.exists():
        try:
            return json.loads(STATE_FILE.read_text(encoding="utf-8"))
        except Exception:
            return {}
    return {}


def save_posted(data):
    STATE_FILE.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


def post_to_discord(embed: dict):
    resp = session.post(WEBHOOK_URL, json={"embeds": [embed]}, timeout=30)
    resp.raise_for_status()


def parse_dt(ts: str):
    try:
        dt = datetime.datetime.fromisoformat(ts)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=datetime.timezone.utc)
        return dt
    except Exception:
        return None


def recently_posted(feed_url: str, posted: dict, now) -> bool:
    entry = posted.get(feed_url)
    if not isinstance(entry, dict):
        return False
    dt = parse_dt(entry.get("posted_at", ""))
    if not dt:
        return False
    return (now - dt).days < COOLDOWN_DAYS


def last_posted_time(feed_url: str, posted: dict) -> datetime.datetime:
    entry = posted.get(feed_url)
    if isinstance(entry, dict):
        dt = parse_dt(entry.get("posted_at", ""))
        if dt:
            return dt
    return datetime.datetime.min.replace(tzinfo=datetime.timezone.utc)


def html_to_paragraphs(html: str):
    """يحول HTML إلى قائمة فقرات نصية نظيفة."""
    if not html:
        return []
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup(["script", "style"]):
        tag.decompose()
    text = soup.get_text("\n", strip=True)
    paragraphs = []
    for line in text.split("\n"):
        line = re.sub(r"\s+", " ", line).strip()
        if line:
            paragraphs.append(line)
    return paragraphs


def get_cover_image(entry: dict, raw_html: str) -> str:
    """يستخرج صورة الغلاف من التغذية أو من محتوى المقالة."""
    for enc in entry.get("enclosures") or []:
        href = enc.get("href", "")
        if enc.get("type", "").startswith("image/") and href:
            return href
    soup = BeautifulSoup(raw_html or "", "html.parser")
    img = soup.find("img")
    if img and img.get("src"):
        return img["src"]
    return ""


def get_latest_article(pub: dict):
    """يجلب أحدث مقالة من تغذية RSS الخاصة بالمصدر مع نصها الكامل."""
    feed_url = pub["feed"]
    try:
        resp = session.get(
            feed_url,
            headers={"Accept": "application/rss+xml, application/xml, text/xml, */*"},
            timeout=30,
        )
        resp.raise_for_status()
        feed = feedparser.parse(resp.content)
        if not feed.entries:
            return None
        entry = feed.entries[0]

        raw_html = ""
        if entry.get("content"):
            raw_html = entry["content"][0].get("value", "") or ""
        if not raw_html:
            raw_html = entry.get("summary") or entry.get("description") or ""

        paragraphs = html_to_paragraphs(raw_html)
        image_url = get_cover_image(entry, raw_html)
        link = entry.get("link") or (feed.feed.get("link") or "")

        # إذا كان النص قصيراً جداً، نحاول جلب صفحة المقالة نفسها
        if sum(len(p) for p in paragraphs) < 500 and link:
            try:
                page = session.get(
                    link,
                    headers={"Accept": "text/html,application/xhtml+xml", "Accept-Language": "en-US,en;q=0.9"},
                    timeout=30,
                )
                page.raise_for_status()
                soup = BeautifulSoup(page.text, "html.parser")
                body = (
                    soup.select_one(".body.markup")
                    or soup.select_one(".available-content")
                    or soup.select_one(".entry-content")
                    or soup.select_one("article")
                )
                if body:
                    page_paras = html_to_paragraphs(str(body))
                    if sum(len(p) for p in page_paras) > sum(len(p) for p in paragraphs):
                        paragraphs = page_paras
                if not image_url:
                    og = soup.select_one('meta[property="og:image"]')
                    if og and og.get("content"):
                        image_url = og["content"]
            except Exception as exc:
                print(f"Page fetch failed for {link}: {exc}")

        # نأخذ أول مجموعة فقرات تكفي للترجمة ضمن حد SOURCE_CHARS
        source_parts, total = [], 0
        for p in paragraphs:
            if total + len(p) > SOURCE_CHARS and total > 0:
                break
            source_parts.append(p)
            total += len(p)

        logo = ""
        image_meta = feed.feed.get("image")
        if isinstance(image_meta, dict):
            logo = image_meta.get("href") or ""

        return {
            "title": (entry.get("title") or "").strip(),
            "body_source": "\n".join(source_parts),
            "link": link,
            "publication": pub["name"],
            "category": pub["category"],
            "logo": logo,
            "image": image_url,
            "feed": feed_url,
        }
    except Exception as exc:
        print(f"Feed failed for {feed_url}: {exc}")
        return None


def translate_to_arabic(text: str) -> str:
    """يترجم النص إلى العربية عبر واجهة Google Translate المجانية."""
    text = text.strip()
    if not text:
        return ""
    for attempt in range(2):
        try:
            resp = session.get(
                TRANSLATE_URL,
                params={"client": "gtx", "sl": "auto", "tl": "ar", "dt": "t", "q": text},
                headers={"Accept": "application/json, text/plain, */*", "Referer": "https://translate.google.com/"},
                timeout=30,
            )
            resp.raise_for_status()
            data = resp.json()
            translated = "".join(seg[0] for seg in data[0] if seg and seg[0])
            if translated.strip():
                return translated.strip()
        except Exception as exc:
            print(f"Translation attempt {attempt + 1} failed: {exc}")
        time.sleep(2)
    print("Translation failed, falling back to original text.")
    return text


def build_embed(article: dict) -> dict:
    title_ar = translate_to_arabic(article["title"])[:250]
    body_ar = translate_to_arabic(article["body_source"])

    lines = []
    for para in body_ar.split("\n"):
        para = para.strip()
        if not para:
            continue
        lines.extend(textwrap.wrap(para, width=LINE_WIDTH) or [""])
    if len(lines) > MAX_LINES:
        lines = lines[:MAX_LINES]
        lines[-1] = lines[-1].rstrip() + " …"

    link = article["link"]
    read_more = f"\n\n[Read more →]({link})"
    budget = 4000 - len(read_more)  # حد وصف الإمبد 4096 حرف
    while lines and len("\n".join(lines)) > budget:
        lines.pop()

    category = article.get("category", "")
    embed = {
        "title": title_ar,
        "url": link,
        "description": "\n".join(lines) + read_more,
        "color": CATEGORY_COLORS.get(category, 0x2E7D32),
        "author": {"name": (article["publication"] or "Substack")[:250]},
        "footer": {"text": f"{CATEGORY_LABELS.get(category, 'Daily')} • Daily Read"},
        "timestamp": datetime.datetime.now(datetime.timezone.utc).isoformat(),
    }
    if article.get("logo"):
        embed["author"]["icon_url"] = article["logo"]
    image = article.get("image") or article.get("logo")
    if image:
        embed["thumbnail"] = {"url": image}
    return embed


def choose_candidates(posted: dict, now) -> list:
    """يختار قائمة مرشحين: فئة عشوائية ثم مصادر عشوائية غير منشورة مؤخراً."""
    pubs = all_publications()
    available_by_cat = {
        cat: [p for p in pubs if p["category"] == cat and not recently_posted(p["feed"], posted, now)]
        for cat in CATALOG
    }
    cats_with = [c for c, v in available_by_cat.items() if v]

    if cats_with:
        cat = random.choice(cats_with)
        pool = available_by_cat[cat][:]
        random.shuffle(pool)
        rest = [p for p in pubs if p not in pool]
        random.shuffle(rest)
        return pool + rest

    # كل المصادر في فترة الانتظار: نختار الأقدم نشراً
    ordered = sorted(pubs, key=lambda p: last_posted_time(p["feed"], posted))
    print("All sources are in cooldown; reusing the least recently posted.")
    return ordered


def main():
    posted = load_posted()
    now = datetime.datetime.now(datetime.timezone.utc)

    candidates = choose_candidates(posted, now)
    print(f"Attempting up to {MAX_ATTEMPTS} of {len(candidates)} sources...")

    for pub in candidates[:MAX_ATTEMPTS]:
        print(f"Trying [{pub['category']}] {pub['name']} ({pub['feed']})")
        article = get_latest_article(pub)
        if not article:
            continue
        if len(article["body_source"]) < MIN_SOURCE_CHARS:
            print(f"  Article too short ({len(article['body_source'])} chars), skipping.")
            continue
        prev = posted.get(pub["feed"]) or {}
        if prev.get("link") == article["link"]:
            print("  Latest article already posted, skipping.")
            continue
        try:
            embed = build_embed(article)
            post_to_discord(embed)
            print(f"Posted: {article['title']}")
            posted[pub["feed"]] = {
                "title": article["title"],
                "link": article["link"],
                "publication": pub["name"],
                "category": pub["category"],
                "posted_at": now.isoformat(),
            }
            save_posted(posted)
            return
        except Exception as exc:
            print(f"  Posting failed: {exc}")

    print("No article was posted this run.")


if __name__ == "__main__":
    main()
