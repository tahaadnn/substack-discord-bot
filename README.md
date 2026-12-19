# Curated Sources → Discord Daily Poster

بوت يومي ينشر مقالة مترجمة إلى العربية من **مصادر مختارة وموثوقة** في ثلاثة مجالات: **الطب**، **الثقافة**، و**الدين الإسلامي**.

## المصادر المختارة (Catalog)

### الطب (Medicine)
- Your Local Epidemiologist
- Inside Medicine
- Ground Truths — Eric Topol
- Sensible Medicine
- StayCurious Metabolism
- Health Nerd

### الثقافة (Culture)
- Culture Study
- The Intrinsic Perspective
- Waking Fiction
- Footnotes and Tangents
- Res Obscura
- The Honest Broker
- The Marginalian
- History, Etc — Dan Jones
- The Booker Prizes

### الدين الإسلامي (Islam)
- Quran Mind Maps
- Calmed By Quran
- Islamic Psychology
- Islamic Discourse
- The Great Books of Islam
- Quran Researcher
- Salim Badat
- Fikriyya
- The Quran Notes Newsletter
- Muslim Writers' Salon
- Yaqeen Newsletter
- Islam and Neuroscience

## كيف يعمل

1. يختار فئة عشوائية (طب / ثقافة / إسلام) ثم مصدراً عشوائياً لم يُنشر منه خلال آخر 14 يوماً (قابل للتغيير عبر `COOLDOWN_DAYS`).
2. يجلب أحدث مقالة من تغذية RSS للمصدر (مع محاولة جلب صفحة المقالة إذا كان النص قصيراً).
3. يتجاوز المقالات القصيرة/المقفلة (أقل من 700 حرف) ويجرب مصدراً آخر.
4. يترجم العنوان ومقتطفاً طويلاً (حتى 20 سطراً) إلى العربية عبر Google Translate.
5. ينشر الرسالة كـ Discord Embed أنيق:
   - **Author:** اسم المصدر مع شعاره
   - **Title:** العنوان بالعربية (يفتح المقالة عند النقر)
   - **Description:** المقتطف بالعربية + `Read more →`
   - **Thumbnail:** صورة غلاف المقالة
   - **Footer:** `Medicine / Culture / Islam • Daily Read`
   - **Color:** أزرق للطب، برتقالي للثقافة، أخضر للإسلام
6. يحفظ الحالة في `posted.json` (المصدر، المقالة، التاريخ، الفئة).

## الملفات

- `send_articles.py` — السكريبت الرئيسي
- `.github/workflows/daily.yml` — مهمة GitHub Actions (يومياً 09:00 UTC)
- `requirements.txt` — المكتبات المطلوبة (`feedparser`, `requests`, `beautifulsoup4`, `lxml`)
- `posted.json` — يُنشأ تلقائياً لتخزين حالة النشر
- `README.md` — هذا الملف

## الإعداد على GitHub

1. ارفع الملفات إلى مستودع على GitHub.
2. **Settings → Secrets and variables → Actions** وأضف:

| السر | القيمة | مطلوب |
|------|--------|-------|
| `WEBHOOK_URL` | رابط ويبهوك ديسكورد | نعم |
| `COOLDOWN_DAYS` | عدد الأيام قبل إعادة استخدام نفس المصدر (افتراضي: `14`) | لا |

3. لا حاجة إلى `PAT` — الـ workflow يستخدم `GITHUB_TOKEN` التلقائي مع صلاحية `contents: write`.
4. شغّل يدوياً من **Actions → Daily Random Substack to Discord → Run workflow**.

## ملاحظات

- إذا كانت كل المصادر في فترة الانتظار، يختار البوت الأقدم نشراً حتى لا يتوقف النشر اليومي.
- إذا فشلت الترجمة، يُنشر النص الأصلي كبديل.
- GitHub يعطّل workflows المجدولة بعد 60 يوماً من عدم وجود أي commit في المستودع؛ البوت يرفع commit لـ `posted.json` مع كل نشر ناجح فيبقي المستودع نشطاً.
- لتعديل قائمة المصادر: حرّر قاموس `CATALOG` في `send_articles.py`.
