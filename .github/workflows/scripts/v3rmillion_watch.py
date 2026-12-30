import json
import os
import sys
import time
import urllib.request
import urllib.parse
import xml.etree.ElementTree as ET

from pathlib import Path
from bs4 import BeautifulSoup

BASE_URL = "https://v3rmillion.net"
FEED_URL = BASE_URL + "/forums/roblox.19/index.rss"
STATE_FILE = Path("v3rmillion-state.json")

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131.0 Safari/537.36"
}


def get_page(url):
    request = urllib.request.Request(url, headers=HEADERS)

    with urllib.request.urlopen(request, timeout=30) as response:
        return response.read()


def tag_name(tag):
    return tag.rsplit("}", 1)[-1].lower()


def get_child_text(element, names):
    names = {name.lower() for name in names}

    for node in element.iter():
        if node is element:
            continue

        if tag_name(node.tag) in names:
            value = (node.text or "").strip()

            if value:
                return value

    return ""


def get_entry_link(entry):
    for node in entry.iter():
        if tag_name(node.tag) != "link":
            continue

        href = node.attrib.get("href", "")
        rel = node.attrib.get("rel", "alternate")

        if href and rel in ("alternate", ""):
            return urllib.parse.urljoin(BASE_URL, href)

        if node.text and node.text.strip():
            return urllib.parse.urljoin(BASE_URL, node.text.strip())

    return ""


def fetch_posts():
    root = ET.fromstring(get_page(FEED_URL))

    entries = [
        node for node in root.iter()
        if tag_name(node.tag) in ("item", "entry")
    ]

    posts = []

    for entry in entries:
        title = get_child_text(entry, {"title"})
        link = get_entry_link(entry)

        post_id = (
            get_child_text(entry, {"guid", "id"})
            or link
        )

        author = get_child_text(entry, {"creator", "author"})
        published = get_child_text(
            entry,
            {"pubdate", "published", "updated"}
        )

        if not link.startswith(BASE_URL + "/"):
            continue

        if not post_id:
            continue

        posts.append({
            "id": post_id,
            "title": title or "无标题",
            "author": author or "未知",
            "published": published or "未知",
            "link": link
        })

    if not posts:
        raise RuntimeError("RSS 没有返回有效帖子。")

    return posts


def extract_first_post(url):
    html = get_page(url)
    soup = BeautifulSoup(html, "html.parser")

    # 优先定位 XenForo 首帖正文
    body = soup.select_one(
        ".message--post .message-body .bbWrapper"
    )

    if body is None:
        body = soup.select_one(
            ".message-body .bbWrapper"
        )

    if body is None:
        body = soup.select_one(".bbWrapper")

    if body is None:
        return "暂时无法提取正文，请打开原帖查看。"

    # 移除代码、脚本和不需要转发的内容
    for element in body.select(
        "script, style, pre, code, blockquote, iframe, "
        "button, input, textarea, .bbCodeBlock, "
        ".bbCodeBlock-expandLink, .message-attachments"
    ):
        element.decompose()

    # 保留普通文字和段落
    text = body.get_text("\n", strip=True)

    lines = [
        line.strip()
        for line in text.splitlines()
        if line.strip()
    ]

    result = "\n".join(lines)

    if not result:
        return "帖子正文为空，或正文暂时无法提取。"

    return result


def split_text(text, limit=2800):
    paragraphs = text.splitlines()
    chunks = []
    current = ""

    for paragraph in paragraphs:
        if len(paragraph) > limit:
            if current:
                chunks.append(current)
                current = ""

            for i in range(0, len(paragraph), limit):
                chunks.append(paragraph[i:i + limit])

            continue

        candidate = (
            current + "\n" + paragraph
            if current else paragraph
        )

        if len(candidate) > limit:
            chunks.append(current)
            current = paragraph
        else:
            current = candidate

    if current:
        chunks.append(current)

    return chunks


def translate_text(text):
    if not text:
        return ""

    translated = []

    for chunk in split_text(text):
        try:
            params = urllib.parse.urlencode({
                "client": "gtx",
                "sl": "auto",
                "tl": "zh-CN",
                "dt": "t",
                "q": chunk
            })

            url = (
                "https://translate.googleapis.com/translate_a/single?"
                + params
            )

            request = urllib.request.Request(
                url,
                headers=HEADERS
            )

            with urllib.request.urlopen(
                request,
                timeout=25
            ) as response:
                data = json.loads(response.read().decode("utf-8"))

            result = "".join(
                item[0]
                for item in data[0]
                if item and item[0]
            )

            translated.append(result or chunk)

        except Exception as error:
            print(f"翻译失败，保留原文：{error}")
            translated.append(chunk)

        time.sleep(0.3)

    return "\n".join(translated)


def make_message(post, first_run=False):
    print(f"正在抓取帖子：{post['title']}")

    try:
        original_body = extract_first_post(post["link"])
    except Exception as error:
        print(f"正文抓取失败：{error}")
        original_body = "正文抓取失败，请打开原帖查看。"

    chinese_title = translate_text(post["title"])
    chinese_body = translate_text(original_body)

    label = (
        "📋 V3rmillion Roblox 最新帖子"
        if first_run
        else "🆕 V3rmillion Roblox 新帖子"
    )

    # 避免单条 QQ 消息过长
    original_body = original_body[:3500]
    chinese_body = chinese_body[:3500]

    return (
        f"{label}\n"
        "━━━━━━━━━━━━━━\n"
        f"📌 原帖标题：{post['title']}\n"
        f"🇨🇳 中文标题：{chinese_title}\n"
        f"👤 作者：{post['author']}\n"
        f"🕒 时间：{post['published']}\n"
        "━━━━━━━━━━━━━━\n"
        "📄 正文原文：\n"
        f"{original_body}\n"
        "━━━━━━━━━━━━━━\n"
        "🇨🇳 正文中文翻译：\n"
        f"{chinese_body}\n"
        "━━━━━━━━━━━━━━\n"
        f"🔗 原帖链接：{post['link']}"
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
        # 首次运行只推送当前最新一条
        selected = posts[:1]
    else:
        selected = [
            post for post in posts
            if post["id"] not in old_ids
        ]

        # 按发布时间列表顺序发送
        selected.reverse()

    notifications = []

    for post in selected:
        message = make_message(post, first_run)

        notifications.append({
            "message": message
        })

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

    print(f"帖子总数：{len(posts)}")
    print(f"首次运行：{first_run}")
    print(f"待推送数量：{len(notifications)}")


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        print(f"监控失败：{error}", file=sys.stderr)
        sys.exit(1)
