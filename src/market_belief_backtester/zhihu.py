from __future__ import annotations

import csv
import json
import os
import shutil
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlparse
from urllib.request import Request, urlopen

from .text_utils import html_to_text, safe_filename


DEFAULT_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0 Safari/537.36"
)


class ZhihuRequestError(RuntimeError):
    pass


@dataclass(frozen=True)
class ArchivedPost:
    id: str
    type: str
    title: str
    author: str
    published_at: datetime | None
    updated_at: datetime | None
    url: str
    text_path: Path
    raw_path: Path


@dataclass(frozen=True)
class SkippedPost:
    id: str
    type: str
    title: str
    published_at: datetime | None
    url: str
    reason: str


class ZhihuClient:
    def __init__(
        self,
        cookie: str | None = None,
        user_agent: str = DEFAULT_USER_AGENT,
        timeout: int = 20,
    ) -> None:
        self.cookie = normalize_cookie_text(cookie)
        self.user_agent = user_agent
        self.timeout = timeout

    def get_json(self, url: str) -> dict[str, Any]:
        headers = {
            "Accept": "application/json, text/plain, */*",
            "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
            "User-Agent": self.user_agent,
            "Referer": "https://www.zhihu.com/",
            "Origin": "https://www.zhihu.com",
            "X-Requested-With": "fetch",
            "Sec-Fetch-Site": "same-origin",
            "Sec-Fetch-Mode": "cors",
            "Sec-Fetch-Dest": "empty",
        }
        if self.cookie:
            headers["Cookie"] = self.cookie

        request = Request(url, headers=headers)
        try:
            with urlopen(request, timeout=self.timeout) as response:
                charset = response.headers.get_content_charset() or "utf-8"
                return json.loads(response.read().decode(charset))
        except HTTPError as exc:
            body = exc.read().decode("utf-8", errors="replace")
            raise ZhihuRequestError(f"HTTP {exc.code}: {url}\n{body[:500]}") from exc
        except URLError as exc:
            raise ZhihuRequestError(f"{url}\n{exc}") from exc


def normalize_cookie_text(cookie: str | None) -> str | None:
    if not cookie:
        return None
    value = cookie.strip()

    cookie_line = _extract_cookie_header_line(value)
    if cookie_line:
        value = cookie_line

    if value.lower().startswith("cookie:"):
        value = value.split(":", 1)[1].strip()
    elif value.lower().startswith("cookie\t"):
        value = value.split("\t", 1)[1].strip()
    elif value.lower().startswith("cookie "):
        value = value.split(" ", 1)[1].strip()
    value = " ".join(part.strip() for part in value.splitlines() if part.strip())
    return value or None


def _extract_cookie_header_line(value: str) -> str | None:
    lines = value.splitlines()
    for line_index, line in enumerate(lines):
        stripped = line.strip()
        lowered = stripped.lower()
        if lowered.startswith("set-cookie"):
            continue
        if lowered.startswith("cookie:") or lowered.startswith("cookie\t") or lowered.startswith("cookie "):
            cookie_parts = [stripped]
            for continuation in lines[line_index + 1 :]:
                item = continuation.strip()
                if not item:
                    continue
                item_lowered = item.lower()
                if ":" in item and not item_lowered.startswith(("z_c0=", "sessionid=", "_xsrf=", "d_c0=", "q_c1=")):
                    break
                cookie_parts.append(item)
            return " ".join(cookie_parts)

    normalized = " ".join(part.strip() for part in value.splitlines() if part.strip())
    lowered = normalized.lower()
    marker_patterns = [" cookie: ", " cookie\t", " cookie "]
    for marker in marker_patterns:
        index = lowered.find(marker)
        if index == -1:
            continue
        candidate = normalized[index + len(marker) :].strip()
        next_header = _find_next_header_offset(candidate)
        return candidate[:next_header].strip() if next_header is not None else candidate
    return None


def _find_next_header_offset(value: str) -> int | None:
    known_headers = [
        " accept:",
        " accept-encoding:",
        " accept-language:",
        " cache-control:",
        " referer:",
        " sec-",
        " user-agent:",
        " x-",
    ]
    lowered = value.lower()
    offsets = [lowered.find(header) for header in known_headers if lowered.find(header) > 0]
    return min(offsets) if offsets else None


def describe_cookie(cookie: str | None) -> str:
    value = normalize_cookie_text(cookie)
    if not value:
        return "Cookie 状态：未提供。"

    markers = ["z_c0", "SESSIONID", "_xsrf", "d_c0", "q_c1"]
    found = [marker for marker in markers if f"{marker}=" in value]
    found_text = "、".join(found) if found else "未检测到常见登录字段"
    hint = ""
    if len(value) < 300:
        hint = "；长度偏短，可能只复制了可见片段"
    if "Set-Cookie:" in value or "Max-Age=" in value:
        hint += "；看起来像响应头 Set-Cookie，不是请求头 Cookie"
    return f"Cookie 状态：长度 {len(value)}；检测到字段：{found_text}{hint}。"


def extract_url_token(user_url_or_token: str) -> str:
    value = user_url_or_token.strip()
    parsed = urlparse(value)
    if not parsed.netloc:
        return value.strip("/")

    parts = [part for part in parsed.path.split("/") if part]
    if len(parts) >= 2 and parts[0] == "people":
        return parts[1]
    raise ValueError("无法从知乎主页地址中识别用户 token，请传入形如 https://www.zhihu.com/people/xxx 的地址")


def load_cookie(cookie: str | None = None, cookie_file: str | Path | None = None) -> str | None:
    if cookie:
        return normalize_cookie_text(cookie)
    if cookie_file:
        return normalize_cookie_text(Path(cookie_file).read_text(encoding="utf-8"))
    return normalize_cookie_text(os.environ.get("ZHIHU_COOKIE"))


def fetch_user_posts(
    user_url_or_token: str,
    out_dir: str | Path,
    client: ZhihuClient,
    include_answers: bool = True,
    include_articles: bool = True,
    max_pages: int = 3,
    limit: int = 20,
    sleep_seconds: float = 1.5,
    skip_paid_excerpts: bool = True,
    progress: Callable[[str], None] | None = None,
) -> list[ArchivedPost]:
    token = extract_url_token(user_url_or_token)
    out_path = Path(out_dir)
    raw_dir = out_path / "raw"
    text_dir = out_path / "text"
    raw_dir.mkdir(parents=True, exist_ok=True)
    text_dir.mkdir(parents=True, exist_ok=True)

    archived: list[ArchivedPost] = []
    skipped: list[SkippedPost] = []
    errors: list[str] = []
    if include_articles:
        archived.extend(
            _fetch_collection_or_warn(
                errors=errors,
                skipped=skipped,
                label="文章",
                client=client,
                endpoint=f"https://www.zhihu.com/api/v4/members/{token}/articles",
                params={
                    "include": "data[*].title,content,created,updated,url,author",
                    "sort_by": "created",
                    "limit": str(limit),
                },
                item_type="article",
                out_path=out_path,
                max_pages=max_pages,
                sleep_seconds=sleep_seconds,
                skip_paid_excerpts=skip_paid_excerpts,
                progress=progress,
            )
        )
    if include_answers:
        archived.extend(
            _fetch_collection_or_warn(
                errors=errors,
                skipped=skipped,
                label="回答",
                client=client,
                endpoint=f"https://www.zhihu.com/api/v4/members/{token}/answers",
                params={
                    "include": "data[*].question,title,content,created_time,updated_time,url,author,voteup_count",
                    "sort_by": "created",
                    "limit": str(limit),
                },
                item_type="answer",
                out_path=out_path,
                max_pages=max_pages,
                sleep_seconds=sleep_seconds,
                skip_paid_excerpts=skip_paid_excerpts,
                progress=progress,
            )
        )

    _write_index(out_path / "index.csv", archived)
    _write_skipped(out_path / "skipped_paid.csv", skipped)
    if errors:
        (out_path / "fetch_errors.txt").write_text("\n\n".join(errors), encoding="utf-8")
    if not archived and errors:
        raise ZhihuRequestError(
            "知乎没有返回可保存内容。最常见原因是未登录请求被拒绝。\n\n"
            + "\n\n".join(errors)
            + "\n\n解决办法：登录知乎后导出浏览器 Cookie，保存到 work/zhihu_cookie.txt，"
            "然后在命令里加 --cookie-file work/zhihu_cookie.txt。"
        )
    return archived


def _fetch_collection_or_warn(
    errors: list[str],
    skipped: list[SkippedPost],
    label: str,
    client: ZhihuClient,
    endpoint: str,
    params: dict[str, str],
    item_type: str,
    out_path: Path,
    max_pages: int,
    sleep_seconds: float,
    skip_paid_excerpts: bool,
    progress: Callable[[str], None] | None,
) -> list[ArchivedPost]:
    try:
        return _fetch_collection(
            client=client,
            skipped=skipped,
            endpoint=endpoint,
            params=params,
            item_type=item_type,
            out_path=out_path,
            max_pages=max_pages,
            sleep_seconds=sleep_seconds,
            skip_paid_excerpts=skip_paid_excerpts,
            progress=progress,
        )
    except ZhihuRequestError as exc:
        errors.append(f"{label}采集失败：{exc}")
        return []


def _fetch_collection(
    client: ZhihuClient,
    skipped: list[SkippedPost],
    endpoint: str,
    params: dict[str, str],
    item_type: str,
    out_path: Path,
    max_pages: int,
    sleep_seconds: float,
    skip_paid_excerpts: bool,
    progress: Callable[[str], None] | None,
) -> list[ArchivedPost]:
    archived: list[ArchivedPost] = []
    offset = 0
    limit = int(params["limit"])
    for page in range(max_pages):
        page_params = dict(params)
        page_params["offset"] = str(offset)
        url = f"{endpoint}?{urlencode(page_params)}"
        if progress:
            progress(f"请求 {item_type} 第 {page + 1} 页，offset={offset}。")
        try:
            payload = client.get_json(url)
        except ZhihuRequestError as exc:
            if not _should_retry_simple_params(exc, page_params):
                raise
            if progress:
                progress(f"{item_type} 第 {page + 1} 页参数被拒绝，改用简化参数重试。")
            simple_params = {
                "sort_by": page_params.get("sort_by", "created"),
                "limit": page_params.get("limit", str(limit)),
                "offset": page_params.get("offset", str(offset)),
            }
            simple_url = f"{endpoint}?{urlencode(simple_params)}"
            payload = client.get_json(simple_url)
        raw_page_path = out_path / "raw" / f"{item_type}_page_{page + 1:03d}.json"
        raw_page_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

        items = payload.get("data") or []
        if not isinstance(items, list) or not items:
            if progress:
                progress(f"{item_type} 第 {page + 1} 页没有返回内容，停止这个分类。")
            break
        if progress:
            progress(f"{item_type} 第 {page + 1} 页返回 {len(items)} 条。")
        for item in items:
            if isinstance(item, dict):
                content_html = str(item.get("content") or item.get("excerpt") or "")
                text = html_to_text(content_html)
                skip_reason = paid_excerpt_reason(item, text)
                if skip_paid_excerpts and skip_reason:
                    skipped.append(_skipped_item(item, item_type, skip_reason))
                    continue
                archived.append(_archive_item(item, item_type, out_path, text=text))

        paging = payload.get("paging") or {}
        if paging.get("is_end") is True:
            break
        offset += limit
        if page < max_pages - 1:
            time.sleep(sleep_seconds)
    return archived


def _should_retry_simple_params(exc: ZhihuRequestError, params: dict[str, str]) -> bool:
    message = str(exc)
    return (
        "include" in params
        and "HTTP 403" in message
        and ("10003" in message or "请求参数异常" in message or "升级客户端" in message)
    )


def _archive_item(item: dict[str, Any], item_type: str, out_path: Path, text: str | None = None) -> ArchivedPost:
    post_id = str(item.get("id") or item.get("url") or f"{item_type}_{int(time.time() * 1000)}")
    title = _extract_title(item, item_type)
    author = ((item.get("author") or {}).get("name") if isinstance(item.get("author"), dict) else "") or ""
    created = _to_datetime(item.get("created") or item.get("created_time"))
    updated = _to_datetime(item.get("updated") or item.get("updated_time"))
    content_html = str(item.get("content") or item.get("excerpt") or "")
    if text is None:
        text = html_to_text(content_html)
    url = _extract_web_url(item, item_type)

    name_parts = [created.strftime("%Y%m%d") if created else "unknown_date", item_type, post_id]
    filename = safe_filename("_".join(name_parts))
    raw_path = out_path / "raw" / f"{filename}.json"
    text_path = out_path / "text" / f"{filename}.md"

    raw_path.write_text(json.dumps(item, ensure_ascii=False, indent=2), encoding="utf-8")
    text_path.write_text(_render_post_markdown(item_type, title, author, created, updated, url, text), encoding="utf-8")

    return ArchivedPost(
        id=post_id,
        type=item_type,
        title=title,
        author=author,
        published_at=created,
        updated_at=updated,
        url=url,
        text_path=text_path,
        raw_path=raw_path,
    )


def _skipped_item(item: dict[str, Any], item_type: str, reason: str) -> SkippedPost:
    return SkippedPost(
        id=str(item.get("id") or item.get("url") or ""),
        type=item_type,
        title=_extract_title(item, item_type),
        published_at=_to_datetime(item.get("created") or item.get("created_time")),
        url=_extract_web_url(item, item_type),
        reason=reason,
    )


def paid_excerpt_reason(item: dict[str, Any], text: str) -> str | None:
    article_type = str(item.get("article_type") or "")
    if article_type == "paid_column_content" or "paid" in article_type.lower():
        return f"付费专栏内容：article_type={article_type}"

    endorsements = item.get("endorsements")
    if endorsements:
        endorsements_text = json.dumps(endorsements, ensure_ascii=False)
        endorsement_markers = [
            "来自付费专栏",
            "paid_column",
            "zhicon_icon_24_paid_column",
        ]
        for marker in endorsement_markers:
            if marker in endorsements_text:
                return f"付费专栏内容：endorsements 含“{marker}”"

    marker_text = "\n".join(
        [
            text,
            str(item.get("title") or ""),
            str(item.get("excerpt") or ""),
            str(item.get("excerpt_title") or ""),
        ]
    )
    locked_markers = [
        "购买专栏解锁全部",
        "购买专栏",
        "解锁全部",
        "本篇剩余",
        "付费专栏",
        "付费内容",
        "订阅专栏",
        "所属专栏",
        "篇预计内容",
        "人付费订阅",
        "盐选专栏",
    ]
    for marker in locked_markers:
        if marker in marker_text:
            return f"疑似付费或锁定内容：出现“{marker}”"

    paid_true_keys = [
        "is_paid",
        "is_pay",
        "paid",
        "is_locked",
        "need_pay",
        "is_column_article",
    ]
    for key in paid_true_keys:
        if item.get(key) is True:
            return f"疑似付费或锁定内容：接口字段 {key}=true"

    false_access_keys = ["can_view", "can_read", "has_permission"]
    for key in false_access_keys:
        if item.get(key) is False:
            return f"疑似付费或锁定内容：接口字段 {key}=false"

    for nested_key in ["paid_info", "pay_info", "paid_column", "column"]:
        nested = item.get(nested_key)
        if isinstance(nested, dict):
            nested_text = json.dumps(nested, ensure_ascii=False)
            if any(marker in nested_text for marker in locked_markers):
                return f"疑似付费或锁定内容：接口字段 {nested_key} 含锁定提示"
            if nested.get("is_paid") is True or nested.get("need_pay") is True:
                return f"疑似付费或锁定内容：接口字段 {nested_key} 标记为付费"

    return None


def clean_paid_posts(out_dir: str | Path, dry_run: bool = False) -> list[SkippedPost]:
    out_path = Path(out_dir)
    raw_dir = out_path / "raw"
    text_dir = out_path / "text"
    skipped_text_dir = out_path / "skipped_paid_text"
    skipped: list[SkippedPost] = []

    for raw_path in sorted(raw_dir.glob("*.json")):
        if "_page_" in raw_path.stem:
            continue
        try:
            item = json.loads(raw_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            continue
        if not isinstance(item, dict):
            continue

        content_html = str(item.get("content") or item.get("excerpt") or "")
        text = html_to_text(content_html)
        reason = paid_excerpt_reason(item, text)
        if not reason:
            continue

        item_type = str(item.get("type") or "article")
        skipped.append(_skipped_item(item, item_type, reason))
        text_path = text_dir / f"{raw_path.stem}.md"
        if text_path.exists() and not dry_run:
            skipped_text_dir.mkdir(parents=True, exist_ok=True)
            shutil.move(str(text_path), str(skipped_text_dir / text_path.name))

    if skipped and not dry_run:
        _write_skipped(out_path / "skipped_paid.csv", skipped)
    return skipped


def _extract_title(item: dict[str, Any], item_type: str) -> str:
    if item_type == "answer":
        question = item.get("question")
        if isinstance(question, dict):
            return str(question.get("title") or "知乎回答")
    return str(item.get("title") or "知乎帖子")


def _extract_web_url(item: dict[str, Any], item_type: str) -> str:
    post_id = str(item.get("id") or "")
    if item_type == "article" and post_id:
        return f"https://zhuanlan.zhihu.com/p/{post_id}"
    if item_type == "answer" and post_id:
        question = item.get("question")
        if isinstance(question, dict) and question.get("id"):
            return f"https://www.zhihu.com/question/{question['id']}/answer/{post_id}"
    return str(item.get("url") or "")


def _render_post_markdown(
    item_type: str,
    title: str,
    author: str,
    created: datetime | None,
    updated: datetime | None,
    url: str,
    text: str,
) -> str:
    lines = [
        "---",
        f"type: {item_type}",
        f"title: {title}",
        f"author: {author}",
        f"published_at: {created.isoformat() if created else ''}",
        f"updated_at: {updated.isoformat() if updated else ''}",
        f"url: {url}",
        "---",
        "",
        text,
        "",
    ]
    return "\n".join(lines)


def _write_index(path: Path, posts: list[ArchivedPost]) -> None:
    with path.open("w", encoding="utf-8-sig", newline="") as file:
        writer = csv.DictWriter(
            file,
            fieldnames=[
                "id",
                "type",
                "title",
                "author",
                "published_at",
                "updated_at",
                "url",
                "text_path",
                "raw_path",
            ],
        )
        writer.writeheader()
        for post in posts:
            writer.writerow(
                {
                    "id": post.id,
                    "type": post.type,
                    "title": post.title,
                    "author": post.author,
                    "published_at": post.published_at.isoformat() if post.published_at else "",
                    "updated_at": post.updated_at.isoformat() if post.updated_at else "",
                    "url": post.url,
                    "text_path": str(post.text_path),
                    "raw_path": str(post.raw_path),
                }
            )


def _write_skipped(path: Path, posts: list[SkippedPost]) -> None:
    with path.open("w", encoding="utf-8-sig", newline="") as file:
        writer = csv.DictWriter(
            file,
            fieldnames=["id", "type", "title", "published_at", "url", "reason"],
        )
        writer.writeheader()
        for post in posts:
            writer.writerow(
                {
                    "id": post.id,
                    "type": post.type,
                    "title": post.title,
                    "published_at": post.published_at.isoformat() if post.published_at else "",
                    "url": post.url,
                    "reason": post.reason,
                }
            )


def _to_datetime(value: Any) -> datetime | None:
    if value is None or value == "":
        return None
    try:
        return datetime.fromtimestamp(int(value), tz=timezone.utc).astimezone()
    except (TypeError, ValueError, OSError):
        return None
