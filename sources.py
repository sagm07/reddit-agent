"""Read public posts from Reddit (RSS) and Hacker News (hn.algolia.com)."""
import html
import json
import re
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime

ATOM = "{http://www.w3.org/2005/Atom}"
HN_SEARCH = "https://hn.algolia.com/api/v1/search_by_date"
SKIP_HN_THREADS = ("who is hiring", "who wants to be hired", "freelancer?")


def clean(text):
    text = re.sub(r"<[^>]+>", " ", text or "")
    return " ".join(html.unescape(text).split())


def download(url, user_agent):
    request = urllib.request.Request(url, headers={"User-Agent": user_agent})
    with urllib.request.urlopen(request, timeout=30) as response:
        return response.read()


def parse_reddit(feed):
    posts = []
    for entry in ET.fromstring(feed).findall(ATOM + "entry"):
        link = entry.find(ATOM + "link")
        url = link.get("href") if link is not None else ""
        stamp = entry.findtext(ATOM + "published") or entry.findtext(ATOM + "updated") or ""
        try:
            created = datetime.fromisoformat(stamp.replace("Z", "+00:00")).timestamp()
        except ValueError:
            created = time.time()
        posts.append({"id": "reddit:" + (entry.findtext(ATOM + "id") or url), "source": "Reddit",
                      "title": clean(entry.findtext(ATOM + "title")),
                      "text": clean(entry.findtext(ATOM + "content")), "url": url, "created": created})
    return posts


def parse_hn(payload):
    posts = []
    for hit in json.loads(payload)["hits"]:
        title = hit.get("title") or hit.get("story_title") or ""
        if any(word in title.lower() for word in SKIP_HN_THREADS):
            continue
        posts.append({"id": "hn:" + str(hit["objectID"]), "source": "Hacker News", "title": clean(title),
                      "text": clean(hit.get("comment_text") or hit.get("story_text")),
                      "url": "https://news.ycombinator.com/item?id=" + str(hit["objectID"]),
                      "created": hit["created_at_i"]})
    return posts


def fetch_reddit(config, get=download, pause=time.sleep, log=print):
    address = "https://www.reddit.com/r/{}/new/.rss?limit=100"
    try:
        return parse_reddit(get(address.format("+".join(config["subreddits"])), config["user_agent"]))
    except Exception as exc:
        log(f"  Reddit combined feed failed ({exc}); trying one community at a time")
    posts = []
    for name in config["subreddits"]:
        pause(20)
        try:
            posts += parse_reddit(get(address.format(name), config["user_agent"]))
        except Exception as exc:
            log(f"  r/{name} failed: {exc}")
    return posts


def fetch_hn(config, get=download, log=print):
    since = int(time.time()) - config["max_age_days"] * 86400
    posts = []
    for phrase in config["hn_phrases"]:
        for tags, fields in (("story", "title,url,story_text"), ("comment", "comment_text")):
            query = urllib.parse.urlencode({
                "query": f'"{phrase}"', "advancedSyntax": "true", "tags": tags, "hitsPerPage": 50,
                "restrictSearchableAttributes": fields, "numericFilters": f"created_at_i>={since}"})
            try:
                posts += parse_hn(get(f"{HN_SEARCH}?{query}", config["user_agent"]))
            except Exception as exc:
                log(f'  Hacker News "{phrase}" ({tags}) failed: {exc}')
    return posts
