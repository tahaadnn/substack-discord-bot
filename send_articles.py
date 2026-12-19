"""
Substack Random Explorer -> Discord Daily Poster (API-based)

يختار موضوعاً عشوائياً، يبحث في ستاباك عن مجلات منشورة في هذا الموضوع،
يختار مجلة عشوائية، يجلب أحدث مقالة منها عبر تغذية RSS، يترجم العنوان
ومقتطفاً طويلاً من نص المقالة إلى العربية، ثم ينشرها في ديسكورد.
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
TOPICS = [
    t.strip()
    for t in (os.environ.get("TOPICS") or "islam,islamic,muslim,quran,culture,history,philosophy").split(",")
    if t.strip()
]
SEARCH_URL = "https://substack.com/api/v1/publication/search"
TRANSLATE_URL = "https://translate.googleapis.com/translate_a/single"
STATE_FILE = pathlib.Path("posted.json")
SOURCE_CHARS = 2600      # كمية النص الإنجليزي المرسلة للترجمة
LINE_WIDTH = 70          # عرض السطر بعد الترجمة
MAX_LINES = 20           # أقصى عدد أسطر للمقتطف
MAX_MESSAGE = 1950       # أقل من حد ديسكورد (2000)
MAX_ATTEMPTS = 12
COOLDOWN_DAYS = int(os.environ.get("COOLDOWN_DAYS") or 60)
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/124.0 Safari/537.36"
)

session = requests.Session()
session.headers.update({"User-Agent": USER_AGENT, "Accept": "application/json"})
PAGE_HEADERS = {
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9,ar;q=0.8",
}
API_HEADERS = {
    "Accept": "application/json, text/plain, */*",
    "Referer": "https://substack.com/explore",
    "Origin": "https://substack.com",
}


def warm_up():
    """زيارة صفحة الاستكشاف أولاً للحصول على ملفات تعريف الارتباط اللازمة للبحث."""
    try:
        session.get("https://substack.com/explore", headers=PAGE_HEADERS, timeout=30)
    except Exception as exc:
        print(f"Warm-up request failed: {exc}")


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
    resp = session.post(WEBHOOK_URL, json={"content": content}, timeout=30)
    resp.raise_for_status()


def recently_posted(base: str, posted: dict, now) -> bool:
    entry = posted.get(base)
    if not isinstance(entry, dict):
        return False
    ts = entry.get("posted_at")
    if not ts:
        return False
    try:
        dt = datetime.datetime.fromisoformat(ts)
        return (now - dt).days < COOLDOWN_DAYS
    except Exception:
        return False


def search_publications(query: str):
    """يبحث عن مجلات ستاباك ضمن موضوع معين عبر واجهة البحث العامة."""
    for attempt in range(3):
        try:
            resp = session.get(SEARCH_URL, params={"query": query}, headers=API_HEADERS, timeout=30)
            resp.raise_for_status()
            results = resp.json().get("results", [])
            if results:
                return results
        except Exception as exc:
            print(f"Search failed for '{query}' (attempt {attempt + 1}): {exc}")
        time.sleep(2)
    return []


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


def get_latest_article(pub: dict):
    """يجلب أحدث مقالة من تغذية RSS الخاصة بالمجلة مع نصها الكامل."""
    base = (pub.get("base_url") or f"https://{pub.get('subdomain')}.substack.com").rstrip("/")
    feed_url = base + "/feed"
    try:
        resp = session.get(feed_url, headers={"Accept": "application/xml, text/xml, */*"}, timeout=30)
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
        # إذا كان النص قصيراً جداً، نحاول جلب صفحة المقالة نفسها
        if sum(len(p) for p in paragraphs) < 300:
            try:
                page = session.get(
                    entry.get("link", base),
                    headers={"Accept": "text/html,application/xhtml+xml", "Accept-Language": "en-US,en;q=0.9"},
                    timeout=30,
                )
                page.raise_for_status()
                soup = BeautifulSoup(page.text, "html.parser")
                body = soup.select_one(".body.markup") or soup.select_one(".available-content")
                if body:
                    page_paras = html_to_paragraphs(str(body))
                    if sum(len(p) for p in page_paras) > sum(len(p) for p in paragraphs):
                        paragraphs = page_paras
            except Exception as exc:
                print(f"Page fetch failed for {entry.get('link', base)}: {exc}")

        # نأخذ أول مجموعة فقرات تكفي للترجمة ضمن حد SOURCE_CHARS
        source_parts, total = [], 0
        for p in paragraphs:
            if total + len(p) > SOURCE_CHARS and total > 0:
                break
            source_parts.append(p)
            total += len(p)

        return {
            "title": entry.get("title", "").strip(),
            "body_source": "\n".join(source_parts),
            "link": entry.get("link", base),
            "publication": pub.get("name", "") or base,
            "base": base,
        }
    except Exception as exc:
        print(f"Feed failed for {base}: {exc}")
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


def build_message(article: dict) -> str:
    title_ar = translate_to_arabic(article["title"])[:200]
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

    head = f"**{title_ar}**\n\n"
    tail = (
        f"\n\nPublication: {article['publication']}\n"
        f"Read more: <{article['link']}>\n\n"
        f"#Islam #Culture #Substack"
    )

    budget = MAX_MESSAGE - len(head) - len(tail)
    while lines and len("\n".join(lines)) > budget:
        lines.pop()

    excerpt = "\n".join(lines)
    return f"{head}{excerpt}{tail}"


def main():
    warm_up()
    posted = load_posted()
    now = datetime.datetime.now(datetime.timezone.utc)

    queries = TOPICS[:]
    random.shuffle(queries)

    candidates = []
    seen_bases = set()
    for query in queries[:3]:
        results = search_publications(query)
        print(f"Topic '{query}': {len(results)} publications")
        for pub in results:
            base = (pub.get("base_url") or "").rstrip("/")
            if not base or base in seen_bases:
                continue
            if not pub.get("has_posts") or pub.get("flagged_as_spam"):
                continue
            if recently_posted(base, posted, now):
                continue
            seen_bases.add(base)
            candidates.append(pub)

    print(f"Total fresh candidates: {len(candidates)}")
    if not candidates:
        print("No new publications found.")
        return

    random.shuffle(candidates)

    for pub in candidates[:MAX_ATTEMPTS]:
        print(f"Trying: {pub.get('name')} ({pub.get('base_url')})")
        article = get_latest_article(pub)
        if not article:
            continue
        if (posted.get(article["base"]) or {}).get("link") == article["link"]:
            print("  Latest article already posted, skipping.")
            continue
        try:
            message = build_message(article)
            post_to_discord(message)
            print(f"Posted: {article['title']}")
            posted[article["base"]] = {
                "title": article["title"],
                "link": article["link"],
                "publication": article["publication"],
                "posted_at": now.isoformat(),
            }
            save_posted(posted)
            return
        except Exception as exc:
            print(f"  Posting failed: {exc}")

    print("No article was posted this run.")


if __name__ == "__main__":
    main()
