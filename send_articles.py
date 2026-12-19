"""
Substack Explore -> Discord Daily Poster
يختار مجلة عشوائية من صفحة استكشاف ستاباك، يجلب أحدث مقالة منها،
وينشرها في قناة ديسكورد عبر ويبهوك.
"""

import os
import json
import pathlib
import random
import re
import urllib.parse

import requests
from bs4 import BeautifulSoup

WEBHOOK_URL = os.environ["WEBHOOK_URL"]
EXPLORE_URL = os.environ.get("EXPLORE_URL", "https://substack.com/explore")
STATE_FILE = pathlib.Path("posted.json")
MAX_SUMMARY = 500
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/124.0 Safari/537.36"
)


def load_posted():
    if STATE_FILE.exists():
        try:
            return json.loads(STATE_FILE.read_text(encoding="utf-8"))
        except Exception:
            return {}
    return {}


def save_posted(data):
    STATE_FILE.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


def post_to_discord(content: str):
    resp = requests.post(
        WEBHOOK_URL,
        json={"content": content},
        headers={"User-Agent": USER_AGENT},
        timeout=30,
    )
    resp.raise_for_status()


def fetch_text(url: str) -> str:
    resp = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=30)
    resp.raise_for_status()
    return resp.text


def extract_substack_links(html: str):
    """يستخرج روابط المجلات من صفحة الاستكشاف."""
    soup = BeautifulSoup(html, "html.parser")
    links = set()

    for a in soup.find_all("a", href=True):
        href = a["href"]
        # الروابط الداخلية على substack تكون مثل /publication/name أو /name
        if href.startswith("http"):
            parsed = urllib.parse.urlparse(href)
            if "substack.com" in parsed.netloc:
                path = parsed.path.strip("/")
                if path and path not in ("explore", "login", "signup", "about"):
                    links.add(href)
        elif href.startswith("/"):
            path = href.strip("/")
            if path and path not in ("explore", "login", "signup", "about"):
                links.add("https://substack.com" + href)

    return list(links)


def get_publication_feed(publication_url: str) -> str:
    """يحاول استخراج رابط التغذية (RSS) من صفحة المجلة."""
    parsed = urllib.parse.urlparse(publication_url)
    base = f"{parsed.scheme}://{parsed.netloc}"
    path = parsed.path.strip("/")

    # التجارب الشائعة لرابط التغذية
    candidates = [
        publication_url.rstrip("/") + "/feed",
        base + "/" + path + "/feed",
        base + "/feed",
    ]

    for feed_url in candidates:
        try:
            html = fetch_text(feed_url)
            # إذا كانت الصفحة تحتوي على XML/RSS أو عناوين مقالات فهي تغذية صالحة
            if "<rss" in html.lower() or "<entry" in html.lower() or "<feed" in html.lower():
                return feed_url
        except Exception:
            continue

    return None


def get_latest_article_from_feed(feed_url: str):
    """يجلب أحدث مقالة من تغذية RSS/Atom."""
    try:
        import feedparser
    except Exception:
        return None

    try:
        feed = feedparser.parse(feed_url)
        if not getattr(feed, "entries", None):
            return None
        entry = feed.entries[0]
        return {
            "title": entry.get("title", "بدون عنوان"),
            "summary": (entry.get("summary") or entry.get("description") or "")[:MAX_SUMMARY],
            "link": entry.get("link", feed_url),
        }
    except Exception:
        return None


def build_message(article, source_url: str) -> str:
    return (
        f"**{article['title']}**\n"
        f"{article['summary']}\n\n"
        f"المصدر: {source_url}\n"
        f"إقرأ المزيد: {article['link']}\n\n"
        f"#إسلام #ثقافة_عامة #ستاباك"
    )


def main():
    print(f"جلب صفحة الاستكشاف: {EXPLORE_URL}")
    try:
        html = fetch_text(EXPLORE_URL)
    except Exception as exc:
        print(f"فشل في جلب صفحة الاستكشاف: {exc}")
        return

    links = extract_substack_links(html)
    print(f"تم العثور على {len(links)} رابط مجلة")

    if not links:
        print("لم يتم العثور على روابط مجلات.")
        return

    # خلط الروابط لاختيار عشوائي
    random.shuffle(links)

    posted = load_posted()
    new_posted = dict(posted)

    for publication_url in links:
        if publication_url in posted:
            print(f"تم النشر مسبقاً من هذه المجلة: {publication_url}")
            continue

        print(f"جرب المجلة: {publication_url}")
        feed_url = get_publication_feed(publication_url)
        if not feed_url:
            print(f"لم يتم العثور على تغذية لـ {publication_url}")
            continue

        article = get_latest_article_from_feed(feed_url)
        if not article:
            print(f"لا توجد مقالات في التغذية: {feed_url}")
            continue

        message = build_message(article, publication_url)
        try:
            post_to_discord(message)
            print(f"تم النشر: {article['title']}")
            new_posted[publication_url] = {
                "title": article["title"],
                "link": article["link"],
            }
            save_posted(new_posted)
            return  # مقالة واحدة فقط يومياً
        except Exception as exc:
            print(f"فشل النشر إلى ديسكورد: {exc}")
            continue

    print("لم يتم نشر أي مقالة اليوم.")


if __name__ == "__main__":
    main()
