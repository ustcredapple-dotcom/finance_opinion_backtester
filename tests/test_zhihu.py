from __future__ import annotations

from unittest import TestCase

from market_belief_backtester.zhihu import (
    ZhihuClient,
    ZhihuRequestError,
    _should_retry_simple_params,
    describe_cookie,
    normalize_cookie_text,
    paid_excerpt_reason,
)


class ZhihuTests(TestCase):
    def test_paid_column_unlock_marker_is_skipped(self) -> None:
        item = {
            "id": 123,
            "title": "为什么这次通胀这么温和？",
            "content": "主要是能源成本压下去了。购买专栏解锁全部 106 篇内容（本篇剩余 70%）",
        }

        reason = paid_excerpt_reason(item, item["content"])

        self.assertIsNotNone(reason)
        self.assertIn("购买专栏", reason or "")

    def test_normal_public_post_is_not_skipped(self) -> None:
        item = {
            "id": 456,
            "title": "纳斯达克为什么一直在涨？",
            "content": "很多人以为纳斯达克一直在涨是因为 AI，其实还有期权在帮忙。",
        }

        reason = paid_excerpt_reason(item, item["content"])

        self.assertIsNone(reason)

    def test_paid_column_article_type_is_skipped_without_paid_words_in_text(self) -> None:
        item = {
            "id": "2005788996463248698",
            "title": "美国1月通胀数据公布，贵金属面临什么考验？",
            "article_type": "paid_column_content",
            "content": "1月的美国通胀数据出炉，市场松了一口气。",
        }

        reason = paid_excerpt_reason(item, item["content"])

        self.assertEqual(reason, "付费专栏内容：article_type=paid_column_content")

    def test_paid_column_endorsement_is_skipped(self) -> None:
        item = {
            "id": "2005788996463248698",
            "title": "美国1月通胀数据公布，贵金属面临什么考验？",
            "content": "1月的美国通胀数据出炉，市场松了一口气。",
            "endorsements": [
                {
                    "elements": [
                        {"image_key": "zhicon_icon_24_paid_column_fill"},
                        {"content": "来自付费专栏 · 黄金白银铂金 美股 比特币 投资全集"},
                    ]
                }
            ],
        }

        reason = paid_excerpt_reason(item, item["content"])

        self.assertIsNotNone(reason)
        self.assertIn("endorsements", reason or "")

    def test_retry_simple_params_for_zhihu_10003(self) -> None:
        exc = ZhihuRequestError('HTTP 403: url\n{"error":{"message":"请求参数异常，请升级客户端后重试。","code":10003}}')

        should_retry = _should_retry_simple_params(exc, {"include": "data[*].content", "limit": "20"})

        self.assertTrue(should_retry)

    def test_cookie_text_is_normalized(self) -> None:
        cookie = "Cookie: SESSIONID=abc;\n z_c0=def; _xsrf=ghi"

        normalized = normalize_cookie_text(cookie)

        self.assertEqual(normalized, "SESSIONID=abc; z_c0=def; _xsrf=ghi")

    def test_cookie_can_be_extracted_from_full_request_headers(self) -> None:
        headers = """
        :authority www.zhihu.com
        :method GET
        accept: text/html
        Cookie: SESSIONID=abc; z_c0=def; _xsrf=ghi
        user-agent: Mozilla/5.0
        """

        normalized = normalize_cookie_text(headers)

        self.assertEqual(normalized, "SESSIONID=abc; z_c0=def; _xsrf=ghi")

    def test_client_normalizes_cookie(self) -> None:
        client = ZhihuClient(cookie="Cookie: SESSIONID=abc")

        self.assertEqual(client.cookie, "SESSIONID=abc")

    def test_cookie_description_does_not_leak_value(self) -> None:
        description = describe_cookie("SESSIONID=secret-session; z_c0=secret-login-token")

        self.assertIn("SESSIONID", description)
        self.assertIn("z_c0", description)
        self.assertNotIn("secret-session", description)
        self.assertNotIn("secret-login-token", description)
