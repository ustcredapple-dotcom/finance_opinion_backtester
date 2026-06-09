from __future__ import annotations

import csv
import json
import re
import time
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse
from urllib.request import Request, urlopen

from .text_utils import html_to_text, safe_filename


DEFAULT_SOURCE_USER_AGENT = "Mozilla/5.0 market-belief-backtester/0.2"
RSS_NAMESPACES = {
    "atom": "http://www.w3.org/2005/Atom",
    "content": "http://purl.org/rss/1.0/modules/content/",
    "dc": "http://purl.org/dc/elements/1.1/",
}


@dataclass(frozen=True)
class SourceStatement:
    id: str
    source_type: str
    title: str
    author: str
    published_at: datetime | None
    url: str
    text: str


def fetch_rss_items(
    feed_url: str,
    out_dir: str | Path,
    author: str = "",
    source_type: str = "rss",
    max_items: int = 50,
    timeout: int = 30,
    auth_header: str = "",
) -> list[SourceStatement]:
    payload = _read_url(feed_url, timeout=timeout, auth_header=auth_header)
    root = ET.fromstring(payload)
    items = _parse_rss_or_atom(root, feed_url=feed_url, author=author, source_type=source_type)
    raw_payloads = [payload]
    if len(items) < max_items and _should_backfill_trumpstruth(feed_url):
        more_items, more_payloads = _fetch_trumpstruth_feed_backfill(
            feed_url=feed_url,
            existing_items=items,
            author=author,
            source_type=source_type,
            max_items=max_items,
            timeout=timeout,
            auth_header=auth_header,
        )
        items = more_items
        raw_payloads.extend(more_payloads)
    items = items[:max_items]
    return save_source_statements(items, out_dir, raw_payload="\n\n".join(raw_payloads), raw_name="rss_feed.xml")


def import_statement_csv(
    csv_path: str | Path,
    out_dir: str | Path,
    default_author: str = "",
    default_source_type: str = "csv",
) -> list[SourceStatement]:
    statements: list[SourceStatement] = []
    with Path(csv_path).open("r", encoding="utf-8-sig", newline="") as file:
        reader = csv.DictReader(file)
        for index, row in enumerate(reader, start=1):
            text = (row.get("text") or row.get("content") or row.get("body") or "").strip()
            if not text:
                continue
            published = _parse_datetime(row.get("published_at") or row.get("date") or row.get("time") or "")
            url = (row.get("url") or row.get("source_url") or "").strip()
            title = (row.get("title") or f"Imported statement {index}").strip()
            author = (row.get("author") or default_author).strip()
            source_type = (row.get("source_type") or default_source_type).strip()
            statements.append(
                SourceStatement(
                    id=str(row.get("id") or _stable_id(url or title, index)),
                    source_type=source_type,
                    title=title,
                    author=author,
                    published_at=published,
                    url=url,
                    text=text,
                )
            )
    return save_source_statements(statements, out_dir)


def fetch_web_page(
    url: str,
    out_dir: str | Path,
    author: str = "",
    title: str = "",
    published_at: str = "",
    source_type: str = "web",
    timeout: int = 30,
    auth_header: str = "",
) -> list[SourceStatement]:
    html = _read_url(url, timeout=timeout, auth_header=auth_header)
    extracted_title = title or _extract_html_title(html) or url
    text = html_to_text(_extract_body_html(html) or html)
    statement = SourceStatement(
        id=_stable_id(url, int(time.time())),
        source_type=source_type,
        title=extracted_title,
        author=author,
        published_at=_parse_datetime(published_at),
        url=url,
        text=text,
    )
    return save_source_statements([statement], out_dir, raw_payload=html, raw_name="web_page.html")


def fetch_futu_profile(
    profile_url: str,
    out_dir: str | Path,
    author: str = "",
    timeout: int = 30,
    auth_header: str = "",
) -> list[SourceStatement]:
    """Capture a public Futu/NiuNiu profile page as a source document.

    Futu OpenAPI is mainly for quote/trading data and does not expose a stable
    public endpoint for community profile posts. This connector therefore treats
    the profile page as a web source, while keeping a distinct source_type so the
    downstream AI prompt and audit files can identify where it came from.
    """
    if "futunn.com" not in urlparse(profile_url).netloc.lower():
        raise ValueError("futu-fetch 需要 q.futunn.com 或 futunn.com 的 profile 页面链接。")
    items = fetch_web_page(
        url=profile_url,
        out_dir=out_dir,
        author=author,
        source_type="futu",
        timeout=timeout,
        auth_header=auth_header,
    )
    if not items or len(items[0].text.strip()) < 80:
        raise RuntimeError(
            "富途页面没有返回足够的可保存文本。常见原因是页面需要登录、地区访问受限，"
            "或内容由客户端动态加载。可以在浏览器登录后传入 Cookie/header，"
            "或者把页面文字整理成 CSV 后用 statement-csv-import 导入。"
        )
    return items


def save_source_statements(
    statements: list[SourceStatement],
    out_dir: str | Path,
    raw_payload: str | None = None,
    raw_name: str | None = None,
) -> list[SourceStatement]:
    out_path = Path(out_dir)
    text_dir = out_path / "text"
    raw_dir = out_path / "raw"
    text_dir.mkdir(parents=True, exist_ok=True)
    raw_dir.mkdir(parents=True, exist_ok=True)

    if raw_payload is not None and raw_name:
        (raw_dir / safe_filename(raw_name)).write_text(raw_payload, encoding="utf-8")

    saved: list[SourceStatement] = []
    for statement in statements:
        if not statement.text.strip():
            continue
        date_part = statement.published_at.strftime("%Y%m%d") if statement.published_at else "unknown_date"
        name = safe_filename(f"{date_part}_{statement.source_type}_{statement.id}")
        text_path = text_dir / f"{name}.md"
        raw_path = raw_dir / f"{name}.json"
        text_path.write_text(_render_markdown(statement), encoding="utf-8")
        raw_path.write_text(json.dumps(statement.__dict__, ensure_ascii=False, default=str, indent=2), encoding="utf-8")
        saved.append(statement)

    _write_index(out_path / "index.csv", saved)
    return saved


def _parse_rss_or_atom(root: ET.Element, feed_url: str, author: str, source_type: str) -> list[SourceStatement]:
    items: list[SourceStatement] = []
    channel_items = root.findall(".//item") or _findall_by_local_name(root, "item")
    if channel_items:
        for index, item in enumerate(channel_items, start=1):
            title = _child_text(item, "title") or f"RSS item {index}"
            link = _child_text(item, "link") or feed_url
            published = _parse_datetime(_child_text(item, "pubDate") or _child_text(item, "published") or "")
            description = (
                _child_text(item, "description")
                or _child_text(item, "content:encoded")
                or _child_text(item, "summary")
                or ""
            )
            item_author = _child_text(item, "author") or _child_text(item, "dc:creator") or author
            items.append(
                SourceStatement(
                    id=_stable_id(link or title, index),
                    source_type=source_type,
                    title=html_to_text(title),
                    author=html_to_text(item_author),
                    published_at=published,
                    url=link,
                    text=html_to_text(description or title),
                )
            )
        return items

    for index, entry in enumerate(root.findall(".//atom:entry", RSS_NAMESPACES) or _findall_by_local_name(root, "entry"), start=1):
        title = _child_text(entry, "atom:title") or f"Atom entry {index}"
        link_node = _child_element(entry, "atom:link")
        link = link_node.attrib.get("href", "") if link_node is not None else feed_url
        published = _parse_datetime(_child_text(entry, "atom:published") or _child_text(entry, "atom:updated") or "")
        content = _child_text(entry, "atom:content") or _child_text(entry, "atom:summary") or title
        items.append(
            SourceStatement(
                id=_stable_id(link or title, index),
                source_type=source_type,
                title=html_to_text(title),
                author=author,
                published_at=published,
                url=link,
                text=html_to_text(content),
            )
        )
    return items


def _render_markdown(statement: SourceStatement) -> str:
    return "\n".join(
        [
            "---",
            f"type: {statement.source_type}",
            f"title: {statement.title}",
            f"author: {statement.author}",
            f"published_at: {statement.published_at.isoformat() if statement.published_at else ''}",
            f"updated_at: ",
            f"url: {statement.url}",
            "---",
            "",
            statement.text.strip(),
            "",
        ]
    )


def _write_index(path: Path, statements: list[SourceStatement]) -> None:
    with path.open("w", encoding="utf-8-sig", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=["id", "type", "title", "author", "published_at", "url"])
        writer.writeheader()
        for statement in statements:
            writer.writerow(
                {
                    "id": statement.id,
                    "type": statement.source_type,
                    "title": statement.title,
                    "author": statement.author,
                    "published_at": statement.published_at.isoformat() if statement.published_at else "",
                    "url": statement.url,
                }
            )


def _fetch_trumpstruth_feed_backfill(
    feed_url: str,
    existing_items: list[SourceStatement],
    author: str,
    source_type: str,
    max_items: int,
    timeout: int,
    auth_header: str,
) -> tuple[list[SourceStatement], list[str]]:
    items = list(existing_items)
    payloads: list[str] = []
    seen = {_statement_key(item) for item in items}
    dated_items = [item for item in items if item.published_at is not None]
    end_day = min((item.published_at.date() for item in dated_items), default=date.today()) - timedelta(days=1)
    empty_windows = 0

    for _window in range(84):
        if len(items) >= max_items or empty_windows >= 6:
            break
        start_day = end_day - timedelta(days=30)
        window_url = _feed_url_with_dates(feed_url, start_day, end_day)
        try:
            payload = _read_url(window_url, timeout=timeout, auth_header=auth_header)
            parsed = _parse_rss_or_atom(ET.fromstring(payload), feed_url=window_url, author=author, source_type=source_type)
        except Exception:
            empty_windows += 1
            end_day = start_day - timedelta(days=1)
            continue

        payloads.append(f"<!-- fetched: {window_url} -->\n{payload}")
        added = 0
        for item in parsed:
            key = _statement_key(item)
            if key in seen:
                continue
            seen.add(key)
            items.append(item)
            added += 1
            if len(items) >= max_items:
                break
        empty_windows = empty_windows + 1 if added == 0 else 0
        end_day = start_day - timedelta(days=1)
    return items, payloads


def _should_backfill_trumpstruth(feed_url: str) -> bool:
    parsed = urlparse(feed_url)
    params = dict(parse_qsl(parsed.query, keep_blank_values=True))
    return (
        parsed.netloc.lower().endswith("trumpstruth.org")
        and parsed.path.rstrip("/") == "/feed"
        and "start_date" not in params
        and "end_date" not in params
    )


def _feed_url_with_dates(feed_url: str, start_day: date, end_day: date) -> str:
    parsed = urlparse(feed_url)
    params = dict(parse_qsl(parsed.query, keep_blank_values=True))
    params["start_date"] = start_day.isoformat()
    params["end_date"] = end_day.isoformat()
    return urlunparse(parsed._replace(query=urlencode(params)))


def _statement_key(statement: SourceStatement) -> str:
    return statement.url or statement.id or f"{statement.published_at}:{statement.title}"


def _read_url(url: str, timeout: int = 30, auth_header: str = "") -> str:
    headers = {"User-Agent": DEFAULT_SOURCE_USER_AGENT}
    headers.update(_parse_header_line(auth_header))
    request = Request(url, headers=headers)
    with urlopen(request, timeout=timeout) as response:
        charset = response.headers.get_content_charset() or "utf-8"
        return response.read().decode(charset, errors="replace")


def _parse_header_line(value: str) -> dict[str, str]:
    value = (value or "").strip()
    if not value:
        return {}
    if ":" not in value:
        return {"Authorization": value}
    key, header_value = value.split(":", 1)
    key = key.strip()
    header_value = header_value.strip()
    return {key: header_value} if key and header_value else {}


def _child_text(node: ET.Element, name: str, ns: dict[str, str] | None = None) -> str:
    child = _child_element(node, name, ns)
    return (child.text or "").strip() if child is not None else ""


def _child_element(node: ET.Element, name: str, ns: dict[str, str] | None = None) -> ET.Element | None:
    namespaces = dict(RSS_NAMESPACES)
    if ns:
        namespaces.update(ns)
    try:
        child = node.find(name, namespaces)
    except (SyntaxError, KeyError):
        child = None
    if child is not None:
        return child

    local_name = name.split(":", 1)[-1]
    for child_node in list(node):
        if _local_name(child_node.tag) == local_name:
            return child_node
    return None


def _findall_by_local_name(node: ET.Element, local_name: str) -> list[ET.Element]:
    return [child for child in node.iter() if _local_name(child.tag) == local_name]


def _local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1] if "}" in tag else tag.split(":", 1)[-1]


def _parse_datetime(value: str | None) -> datetime | None:
    if not value:
        return None
    value = value.strip()
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        pass
    try:
        return parsedate_to_datetime(value)
    except (TypeError, ValueError, IndexError):
        return None


def _stable_id(value: str, fallback: int) -> str:
    parsed = urlparse(value)
    seed = parsed.path.strip("/") or value or str(fallback)
    seed = re.sub(r"[^a-zA-Z0-9_-]+", "_", seed)
    return safe_filename(seed or str(fallback), max_length=48)


def _extract_html_title(value: str) -> str:
    match = re.search(r"<title[^>]*>(.*?)</title>", value, flags=re.IGNORECASE | re.DOTALL)
    return html_to_text(match.group(1)) if match else ""


def _extract_body_html(value: str) -> str:
    match = re.search(r"<body[^>]*>(.*?)</body>", value, flags=re.IGNORECASE | re.DOTALL)
    return match.group(1) if match else ""
