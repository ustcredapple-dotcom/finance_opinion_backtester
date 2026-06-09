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
FUTU_SOURCE_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/125.0.0.0 Safari/537.36 Edg/125.0.0.0"
)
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
    max_items: int = 50,
) -> list[SourceStatement]:
    """Capture a public Futu/NiuNiu profile page as a source document.

    Futu OpenAPI is mainly for quote/trading data and does not expose a stable
    public endpoint for community profile posts. This connector therefore treats
    the profile page as a web source, while keeping a distinct source_type so the
    downstream AI prompt and audit files can identify where it came from.
    """
    if "futunn.com" not in urlparse(profile_url).netloc.lower():
        raise ValueError("futu-fetch 需要 q.futunn.com 或 futunn.com 的 profile 页面链接。")
    html = _read_url(
        profile_url,
        timeout=timeout,
        auth_header=auth_header,
        extra_headers={
            "User-Agent": FUTU_SOURCE_USER_AGENT,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        },
    )
    state = _extract_futu_initial_state(html)
    items = _parse_futu_profile_state(state, profile_url=profile_url, author=author) if state else []
    raw_payloads = [html]
    if state and len(items) < max_items:
        more_items, more_payloads = _fetch_futu_more_items(
            state=state,
            profile_url=profile_url,
            author=author,
            timeout=timeout,
            auth_header=auth_header,
            max_items=max_items,
        )
        items.extend(more_items)
        raw_payloads.extend(more_payloads)
    items = _dedupe_statements(items)[:max_items]
    if items:
        _clear_saved_source_type(out_dir, "futu")
        return save_source_statements(items, out_dir, raw_payload="\n\n".join(raw_payloads), raw_name="futu_profile.html")

    fallback_title = _extract_html_title(html) or profile_url
    fallback_text = html_to_text(_extract_body_html(html) or html)
    if len(fallback_text.strip()) < 80:
        raise RuntimeError(
            "富途页面没有返回足够的可保存文本。常见原因是页面需要登录、地区访问受限，"
            "或内容由客户端动态加载。可以在浏览器登录后传入 Cookie/header，"
            "或者把页面文字整理成 CSV 后用 statement-csv-import 导入。"
        )
    statement = SourceStatement(
        id=_stable_id(profile_url, int(time.time())),
        source_type="futu",
        title=fallback_title,
        author=author,
        published_at=None,
        url=profile_url,
        text=fallback_text,
    )
    _clear_saved_source_type(out_dir, "futu")
    return save_source_statements([statement], out_dir, raw_payload=html, raw_name="futu_profile.html")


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


def _clear_saved_source_type(out_dir: str | Path, source_type: str) -> None:
    out_path = Path(out_dir)
    for pattern in (f"*_ {source_type}_*.md", f"*_{source_type}_*.md"):
        for path in (out_path / "text").glob(pattern):
            path.unlink(missing_ok=True)
    for pattern in (f"*_ {source_type}_*.json", f"*_{source_type}_*.json"):
        for path in (out_path / "raw").glob(pattern):
            path.unlink(missing_ok=True)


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


def _parse_futu_profile_html(html: str, profile_url: str, author: str) -> list[SourceStatement]:
    state = _extract_futu_initial_state(html)
    if not state:
        return []
    return _parse_futu_profile_state(state, profile_url=profile_url, author=author)


def _parse_futu_profile_state(state: dict[str, Any], profile_url: str, author: str) -> list[SourceStatement]:
    target_uid = str(state.get("targetUid") or "")
    profile_author = author or (
        state.get("userInfo", {}).get("userInfo", {}).get("nick")
        or state.get("userInfo", {}).get("userInfo", {}).get("nickname")
        or ""
    )
    feeds = state.get("feedData", {}).get("feed") or []
    return _futu_statements_from_feeds(
        feeds=feeds,
        profile_url=profile_url,
        target_uid=target_uid,
        author=profile_author,
    )


def _futu_statements_from_feeds(
    feeds: list[Any],
    profile_url: str,
    target_uid: str,
    author: str,
) -> list[SourceStatement]:
    statements: list[SourceStatement] = []
    seen: set[str] = set()
    for index, feed in enumerate(feeds, start=1):
        if not isinstance(feed, dict):
            continue
        statements.extend(
            _futu_statements_from_feed(
                feed=feed,
                profile_url=profile_url,
                target_uid=target_uid,
                author=author,
                fallback_index=index,
                seen=seen,
            )
        )
    return statements


def _fetch_futu_more_items(
    state: dict[str, Any],
    profile_url: str,
    author: str,
    timeout: int,
    auth_header: str,
    max_items: int,
) -> tuple[list[SourceStatement], list[str]]:
    feed_data = state.get("feedData") or {}
    target_uid = str(state.get("targetUid") or "")
    profile_author = author or (
        state.get("userInfo", {}).get("userInfo", {}).get("nick")
        or state.get("userInfo", {}).get("userInfo", {}).get("nickname")
        or ""
    )
    url_type = str(feed_data.get("urlType") or "/post/all")
    params = _futu_request_params(target_uid=target_uid, url_type=url_type, feed_data=feed_data, next_page=True)
    statements: list[SourceStatement] = []
    payloads: list[str] = []

    for _ in range(50):
        if len(statements) >= max_items or not params.get("more_mark"):
            break
        url = "https://q.futunn.com/nnq/personal-list?" + urlencode(params)
        try:
            payload = _read_url(
                url,
                timeout=timeout,
                auth_header=auth_header,
                extra_headers={
                    "User-Agent": FUTU_SOURCE_USER_AGENT,
                    "Accept": "application/json, text/plain, */*",
                    "Referer": profile_url,
                },
            )
            data = json.loads(payload)
        except Exception:
            break

        payloads.append(f"<!-- futu page: {url} -->\n{payload}")
        page_items = _futu_statements_from_feeds(
            feeds=data.get("feed") or [],
            profile_url=profile_url,
            target_uid=target_uid,
            author=profile_author,
        )
        statements.extend(page_items)
        if not data.get("has_more"):
            break
        params = _futu_request_params(target_uid=target_uid, url_type=url_type, feed_data=data, next_page=True)
    return _dedupe_statements(statements)[:max_items], payloads


def _futu_request_params(
    target_uid: str,
    url_type: str,
    feed_data: dict[str, Any],
    next_page: bool,
) -> dict[str, Any]:
    type_map = {
        "/post/all": 301,
        "/post/original": 300,
        "/post/best": 303,
        "/post/hot": 305,
        "/column": 302,
        "/live": 304,
        "/note": 1000,
    }
    params: dict[str, Any] = {
        "type": type_map.get(url_type, 301),
        "num": 10,
        "load_list_type": 1 if next_page else 2,
        "target_uid": target_uid,
    }
    for key in ("multi_prefer_lang", "sequence", "refresh_cycle_info"):
        value = feed_data.get(key)
        if value not in (None, ""):
            params[key] = value
    more_mark = feed_data.get("more_mark")
    if next_page and more_mark:
        params["more_mark"] = more_mark
    return params


def _dedupe_statements(items: list[SourceStatement]) -> list[SourceStatement]:
    seen: set[str] = set()
    deduped: list[SourceStatement] = []
    for item in items:
        key = _statement_key(item)
        if key in seen:
            continue
        seen.add(key)
        deduped.append(item)
    return deduped


def _extract_futu_initial_state(html: str) -> dict[str, Any]:
    match = re.search(r"window\.__INITIAL_STATE__=(\{.*?\});\s*\(function", html, flags=re.DOTALL)
    if not match:
        return {}
    try:
        return json.loads(match.group(1))
    except json.JSONDecodeError:
        return {}


def _futu_statements_from_feed(
    feed: dict[str, Any],
    profile_url: str,
    target_uid: str,
    author: str,
    fallback_index: int,
    seen: set[str],
) -> list[SourceStatement]:
    statements: list[SourceStatement] = []
    common = feed.get("common") or feed.get("feed_comm") or {}
    feed_id = str(common.get("feed_id") or feed.get("feed_id") or fallback_index)
    feed_url = f"https://q.futunn.com/feed/{feed_id}" if feed_id else f"{profile_url}#feed-{fallback_index}"
    stock_context = _futu_stock_context(feed)
    summary = feed.get("summary") or {}
    author_info = feed.get("author_info") or feed.get("user_info") or {}
    summary_text = _futu_rich_text_to_plain(summary.get("rich_text") or [])
    if summary_text and _same_futu_user(author_info, target_uid):
        key = f"feed:{feed_id}"
        if key not in seen:
            seen.add(key)
            statements.append(
                SourceStatement(
                    id=safe_filename(f"feed_{feed_id}"),
                    source_type="futu",
                    title=_futu_title(feed, summary_text),
                    author=author or str(author_info.get("nick_name") or ""),
                    published_at=_futu_datetime(common.get("timestamp")),
                    url=feed_url,
                    text=_join_nonempty([stock_context, summary_text]),
                )
            )

    for comment in _futu_comment_items(feed):
        comment_author = comment.get("author") or {}
        if not _same_futu_user(comment_author, target_uid):
            continue
        comment_text = _futu_rich_text_to_plain(comment.get("rich_text_items") or []) or str(comment.get("content") or "")
        if not comment_text.strip():
            continue
        comment_id = str(comment.get("comment_id") or f"{feed_id}_{len(statements) + 1}")
        key = f"comment:{comment_id}"
        if key in seen:
            continue
        seen.add(key)
        statements.append(
            SourceStatement(
                id=safe_filename(f"feed_{feed_id}_comment_{comment_id}"),
                source_type="futu",
                title=_futu_title(feed, comment_text),
                author=author or str(comment_author.get("nick_name") or ""),
                published_at=_futu_datetime(comment.get("timestamp") or common.get("timestamp")),
                url=f"{feed_url}#comment-{comment_id}",
                text=_join_nonempty([stock_context, comment_text]),
            )
        )
    return statements


def _futu_comment_items(feed: dict[str, Any]) -> list[dict[str, Any]]:
    comments: list[dict[str, Any]] = []
    for item in feed.get("comment_items") or []:
        if isinstance(item, dict):
            comments.append(item)
    comment_block = feed.get("comment") or {}
    for item in comment_block.get("comment_items") or []:
        if isinstance(item, dict):
            comments.append(item)
    return comments


def _same_futu_user(user: dict[str, Any], target_uid: str) -> bool:
    if not target_uid:
        return True
    return str(user.get("user_id") or user.get("userId") or "") == target_uid


def _futu_title(feed: dict[str, Any], text: str) -> str:
    common = feed.get("common") or feed.get("feed_comm") or {}
    title = str(feed.get("feed_title") or common.get("feed_title") or "").strip()
    if title:
        return html_to_text(title)[:120]
    cleaned = re.sub(r"\s+", " ", html_to_text(text)).strip()
    return cleaned[:80] or "Futu post"


def _futu_stock_context(feed: dict[str, Any]) -> str:
    stocks: list[str] = []
    for stock in _futu_iter_stocks(feed):
        name = str(stock.get("stock_name") or "").strip()
        symbol = str(stock.get("display_symbol") or stock.get("symbol") or stock.get("stock_code") or "").strip()
        label = f"${name} ({symbol})$" if name and symbol else f"${symbol or name}$"
        if label not in stocks and label.strip("$"):
            stocks.append(label)
    return "相关标的：" + " ".join(stocks) if stocks else ""


def _futu_iter_stocks(value: Any) -> list[dict[str, Any]]:
    stocks: list[dict[str, Any]] = []
    if isinstance(value, dict):
        stock = value.get("stock")
        if isinstance(stock, dict):
            stocks.append(stock)
        for child in value.values():
            stocks.extend(_futu_iter_stocks(child))
    elif isinstance(value, list):
        for child in value:
            stocks.extend(_futu_iter_stocks(child))
    return stocks


def _futu_rich_text_to_plain(items: list[Any]) -> str:
    parts: list[str] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        if "text" in item:
            parts.append(str(item.get("text") or ""))
        elif isinstance(item.get("stock"), dict):
            stock = item["stock"]
            name = str(stock.get("stock_name") or "").strip()
            symbol = str(stock.get("display_symbol") or stock.get("symbol") or stock.get("stock_code") or "").strip()
            parts.append(f"${name} ({symbol})$" if name and symbol else f"${symbol or name}$")
        elif isinstance(item.get("emotion"), dict):
            parts.append(str(item["emotion"].get("text") or ""))
    text = " ".join(parts)
    text = html_to_text(text.replace("<br/>", "\n").replace("<br>", "\n"))
    return re.sub(r"[ \t]+", " ", text).strip()


def _futu_datetime(timestamp: Any) -> datetime | None:
    try:
        value = int(str(timestamp))
    except (TypeError, ValueError):
        return None
    if value <= 0:
        return None
    return datetime.fromtimestamp(value)


def _join_nonempty(parts: list[str]) -> str:
    return "\n".join(part.strip() for part in parts if part and part.strip())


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


def _read_url(
    url: str,
    timeout: int = 30,
    auth_header: str = "",
    extra_headers: dict[str, str] | None = None,
) -> str:
    headers = {"User-Agent": DEFAULT_SOURCE_USER_AGENT}
    if extra_headers:
        headers.update(extra_headers)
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
