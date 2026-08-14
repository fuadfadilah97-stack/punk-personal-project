#!/usr/bin/env python3
"""
Daily Economics News Digest
===========================
Fetches economics news from:
  - The Conversation (Global)  - Atom feed (topic: economy-254)
  - The Guardian               - RSS feed (business/economics)

Merges into one newest-first list, dedupes overlapping stories across
the two sources, and sends the digest to Telegram via a bot.

Usage:
  python daily_digest.py                 # run normally (sends to Telegram)
  python daily_digest.py --dry-run       # print digest, don't send
  python daily_digest.py --hours 24      # window size (default 24)
"""

import argparse
import html
import re
import sys
import urllib.request
from datetime import datetime, timedelta, timezone

import xml.etree.ElementTree as ET

# --------------------------------------------------------------------------
# Configuration
# --------------------------------------------------------------------------
CONVERSATION_FEED = "https://theconversation.com/global/topics/economy-254/articles.atom"
GUARDIAN_FEED = "https://www.theguardian.com/business/economics/rss"

# Read from a local secrets file so the token is NOT hardcoded in code.
SECRETS_FILE = r"C:\Users\Fuad\Documents\personalproject\news-agent\secrets.py"

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"

ATOM_NS = "{http://www.w3.org/2005/Atom}"


def load_secrets():
    """Import the token + chat id from the local secrets module."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("secrets", SECRETS_FILE)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.TELEGRAM_BOT_TOKEN, mod.TELEGRAM_CHAT_ID


def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "*/*"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read().decode("utf-8", "replace")


def guess_dt(value):
    """Parse RFC822 (GMT) or ISO8601 datetimes into a tz-aware datetime."""
    value = value.strip()
    for fmt in ("%a, %d %b %Y %H:%M:%S %Z", "%a, %d %b %Y %H:%M:%S %z"):
        try:
            dt = datetime.strptime(value, fmt)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return dt.astimezone(timezone.utc)
        except ValueError:
            continue
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return dt.astimezone(timezone.utc)
    except ValueError:
        return None


def strip_tags(text):
    if not text:
        return ""
    return html.unescape(re.sub(r"<[^>]+>", "", text)).strip()


def norm_title(title):
    """Normalize for dedup: lowercase, alnum only, drop filler words."""
    words = re.findall(r"[a-z0-9]+", title.lower())
    filler = {
        "the", "a", "an", "and", "or", "of", "to", "in", "on", "for", "as",
        "is", "are", "at", "by", "with", "from", "it", "s", "t", "could",
        "that", "this", "uk", "us", "new", "how", "why", "what", "its",
    }
    # keep the first ~8 significant words as a fingerprint
    keep = [w for w in words if w not in filler][:8]
    return " ".join(keep)


def parse_conversation(xml_text):
    root = ET.fromstring(xml_text)
    out = []
    for e in root.findall(f"{ATOM_NS}entry"):
        title = (e.findtext(f"{ATOM_NS}title") or "").strip()
        link = e.find(f"{ATOM_NS}link")
        url = link.get("href") if link is not None else ""
        summary = strip_tags(e.findtext(f"{ATOM_NS}summary") or "")
        published = guess_dt(e.findtext(f"{ATOM_NS}published") or "")
        if title and url:
            out.append({
                "source": "The Conversation",
                "title": title,
                "url": url,
                "summary": summary,
                "published": published,
            })
    return out


def parse_guardian(xml_text):
    root = ET.fromstring(xml_text)
    out = []
    for it in root.findall(".//item"):
        title = (it.findtext("title") or "").strip()
        url = (it.findtext("link") or "").strip()
        summary = strip_tags(it.findtext("description") or "")
        published = guess_dt(it.findtext("pubDate") or "")
        if title and url:
            out.append({
                "source": "The Guardian",
                "title": title,
                "url": url,
                "summary": summary,
                "published": published,
            })
    return out


def dedupe(items):
    """Merge stories from both sources that cover the same core story.

    Strategy: build a map title-fingerprint -> item. If a second source's
    fingerprint matches, attach its source/url to the existing entry.
    """
    merged = []
    by_key = {}
    for it in items:
        key = norm_title(it["title"])
        if key in by_key:
            target = by_key[key]
            # merge: note the second source + url
            target["alt_sources"] += [(it["source"], it["url"])]
        else:
            it["alt_sources"] = []
            by_key[key] = it
            merged.append(it)
    # sort newest first; entries with no publish time go last
    merged.sort(key=lambda x: x["published"] or datetime.min.replace(tzinfo=timezone.utc), reverse=True)
    return merged


def short_summary(text, limit=280):
    """Trim a summary to ~limit chars, cutting cleanly at a sentence end,
    and drop Guardian 'Continue reading...' / 'Business live' boilerplate."""
    if not text:
        return ""
    text = re.sub(r"\s*Continue reading\.{0,3}\s*$", "", text)
    text = re.sub(r"\s*Business live – latest updates\s*$", "", text)
    text = re.sub(r"\s+", " ", text).strip()
    if len(text) <= limit:
        return text
    cut = text[:limit]
    # cut at the last sentence-ending period within the limit
    for m in re.finditer(r"\.\s+[A-Z]", cut):
        pass
    matches = [m.end() for m in re.finditer(r"\.\s", cut)]
    idx = matches[-1] if matches else -1
    if 60 < idx <= limit:
        return cut[:idx].strip()
    return cut.rsplit(" ", 1)[0] + "…"


def fmt_item(it):
    """Render one merged story as 'Headline'\nsummary\n[source(s)] link"""
    pub = ""
    if it.get("published"):
        pub = it["published"].astimezone(timezone.utc).strftime("%d %b")
        pub = f"  _{pub}_"
    lines = [f"**{it['title']}**{pub}"]
    if it.get("summary"):
        lines.append(short_summary(it["summary"]))
    srcs = [(it["source"], it["url"])] + it["alt_sources"]
    links = "  |  ".join(f"[{s}]({u})" for s, u in srcs)
    lines.append(links)
    return "\n".join(lines)


def build_message(items):
    header = (
        f"📈 **Daily Economics Digest**\n"
        f"_{len(items)} stories (The Conversation + The Guardian)_\n\n"
    )
    body = "\n\n".join(fmt_item(it) for it in items)
    return header + body


def chunk_message(message, limit=4000):
    """Split a long digest into Telegram-safe message chunks,
    breaking on story boundaries (between items), never mid-item."""
    if len(message) <= limit:
        return [message]
    # split off header, then group items
    header, _, body = message.partition("\n\n")
    items = body.split("\n\n")
    chunks, cur = [header], ""
    for i, item in enumerate(items):
        sep = "\n\n" if cur else ""
        if len(cur) + len(sep) + len(item) > limit and cur:
            chunks.append(cur)
            cur = item
        else:
            cur += sep + item
    if cur:
        chunks.append(cur)
    return chunks


def send_telegram(token, chat_id, text):
    payload = {
        "chat_id": chat_id,
        "text": text,
        "parse_mode": "Markdown",
        "disable_web_page_preview": True,
    }
    import json
    data = json.dumps(payload).encode("utf-8")
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode("utf-8"))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--hours", type=int, default=24)
    parser.add_argument("--report", action="store_true",
                        help="print a short status line instead of the full digest (for cron)")
    args = parser.parse_args()

    window = timedelta(hours=args.hours)
    now = datetime.now(timezone.utc)
    cutoff = now - window

    # Fetch + parse both feeds
    items = []
    items += parse_conversation(fetch(CONVERSATION_FEED))
    items += parse_guardian(fetch(GUARDIAN_FEED))

    # Filter to window + dedupe
    recent = [it for it in items if it.get("published") and it["published"] >= cutoff]
    no_date = [it for it in items if not it.get("published")]
    recent = recent + no_date
    merged = dedupe(recent)

    if not merged:
        print("No economics stories in the last 24h.")
        return 0

    message = build_message(merged)

    if args.dry_run:
        print(message)
        print("\n---\n[would send in", len(chunk_message(message)), "Telegram message(s)]")
        return 0

    token, chat_id = load_secrets()
    for chunk in chunk_message(message):
        result = send_telegram(token, chat_id, chunk)
        if not result.get("ok"):
            print("Telegram send failed:", result)
            return 1

    if args.report:
        print(f"✅ Daily Economics Digest sent to Telegram: {len(merged)} stories "
              f"(last {args.hours}h), {len(chunk_message(message))} message(s).")
    else:
        print(f"Sent {len(merged)} stories to Telegram in {len(chunk_message(message))} message(s).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
