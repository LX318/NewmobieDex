
import json
import os
import sys
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

FEED_URL = "https://v3rmillion.net/forums/roblox.19/index.rss"
STATE_FILE = Path("v3rmillion-state.json")


def tag_name(tag):
    return tag.rsplit("}", 1)[-1].lower()


def get_value(element, names):
    names = {n.lower() for n in names}

    for node in element.iter():
        if node is element:
            continue

        if tag_name(node.tag) in names:
            value = (node.text or "").strip()

            if value:
                return value

            href = node.attrib.get("href")
            if href:
                return href

    return ""


def fetch_posts():
    request = urllib.request.Request(
        FEED_URL,
        headers={
            "User-Agent": "Mozilla/5.0 V3rmillionMonitor/1.0",
            "Accept": "application/rss+xml, application/atom+xml, application/xml"
        }
    )

    with urllib.request.urlopen(request, timeout=30) as response:
        root = ET.fromstring(response.read())

    entries = [
        node for node in root.iter()
        if tag_name(node.tag) in ("item", "entry")
    ]

    posts = []

    for entry in entries:
        title = get_value(entry, {"title"})
        link = get_value(entry, {"link"})
        author = get_value(entry, {"creator", "author"})
        published = get_value(
            entry, {"pubdate", "published", "updated"}
        )
        post_id = get_value(entry, {"guid", "id"}) or link

        if link.startswith("/"):
            link = "https://v3rmillion.net" + link

        if not post_id or not link.startswith(
            "https://v3rmillion.net/"
        ):
            continue

        posts.append({
            "id": post_id,
            "title": title or "无标题",
            "author": author or "未知",
            "published": published or "未知",
            "link": link
        })

    if not posts:
        raise RuntimeError(
            "RSS 没有返回有效帖子，请检查 RSS 是否开放。"
        )

    return posts


def make_message(post, first_run=False):
    title = (
        "📋 V3rmillion Roblox 最新帖子"
        if first_run
        else "🆕 V3rmillion Roblox 新帖子"
    )

    return (
        f"{title}\n"
        "━━━━━━━━━━━━━━\n"
        f"📌 标题：{post['title']}\n"
        f"👤 作者：{post['author']}\n"
        f"🕒 时间：{post['published']}\n"
        f"🔗 原帖：{post['link']}"
    )


def main():
    posts = fetch_posts()

    if STATE_FILE.exists():
        old = json.loads(
            STATE_FILE.read_text(encoding="utf-8")
        )
    else:
        old = None

    first_run = old is None
    old_ids = set(old.keys()) if old else set()

    if first_run:
        # 首次运行仅汇报最新一条
        selected = posts[:1]
    else:
        # 后续运行只处理新帖子
        selected = [
            post for post in posts
            if post["id"] not in old_ids
        ]

        selected.reverse()

    notifications = [
        {"message": make_message(post, first_run)}
        for post in selected
    ]

    new_state = {
        post["id"]: {
            "title": post["title"],
            "published": post["published"]
        }
        for post in posts
    }

    STATE_FILE.write_text(
        json.dumps(
            new_state,
            ensure_ascii=False,
            indent=2
        ),
        encoding="utf-8"
    )

    with open(
        os.environ["GITHUB_OUTPUT"],
        "a",
        encoding="utf-8"
    ) as output:

        output.write("matrix<<EOF\n")
        output.write(
            json.dumps(notifications, ensure_ascii=True)
        )
        output.write("\nEOF\n")

        output.write(
            "has_notifications="
            + ("true" if notifications else "false")
            + "\n"
        )

        output.write("changed=true\n")

    print(f"帖子数量：{len(posts)}")
    print(f"首次运行：{first_run}")
    print(f"待推送数量：{len(notifications)}")


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        print(f"监控失败：{error}", file=sys.stderr)
        sys.exit(1)
