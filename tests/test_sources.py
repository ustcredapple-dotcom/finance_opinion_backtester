from __future__ import annotations

import tempfile
import json
import xml.etree.ElementTree as ET
from datetime import date
from pathlib import Path
from unittest import TestCase

from market_belief_backtester.sources import (
    _feed_url_with_dates,
    _parse_futu_profile_html,
    _parse_rss_or_atom,
    _should_backfill_trumpstruth,
    import_statement_csv,
    save_source_statements,
    SourceStatement,
)


class SourceImportTests(TestCase):
    def test_save_source_statement_writes_markdown(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp)
            saved = save_source_statements(
                [
                    SourceStatement(
                        id="example_1",
                        source_type="rss",
                        title="Market comments",
                        author="Example Author",
                        published_at=None,
                        url="https://example.com/post",
                        text="Policy comments may affect the market.",
                    )
                ],
                out_dir,
            )

            files = list((out_dir / "text").glob("*.md"))

        self.assertEqual(len(saved), 1)
        self.assertEqual(len(files), 1)

    def test_import_statement_csv(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            csv_path = root / "statements.csv"
            csv_path.write_text(
                "published_at,title,url,text\n"
                "2025-01-01T10:00:00+00:00,Speech,https://example.com,Stocks will rise.\n",
                encoding="utf-8-sig",
            )
            saved = import_statement_csv(csv_path, root / "out", default_author="Example Author")

            md_text = next((root / "out" / "text").glob("*.md")).read_text(encoding="utf-8")

        self.assertEqual(len(saved), 1)
        self.assertIn("author: Example Author", md_text)
        self.assertIn("Stocks will rise.", md_text)

    def test_parse_rss_with_dc_and_content_namespaces(self) -> None:
        payload = """<?xml version="1.0" encoding="UTF-8"?>
        <rss version="2.0"
             xmlns:dc="http://purl.org/dc/elements/1.1/"
             xmlns:content="http://purl.org/rss/1.0/modules/content/">
          <channel>
            <item>
              <title>Market comment</title>
              <link>https://example.com/post/1</link>
              <pubDate>Mon, 01 Jun 2026 12:00:00 GMT</pubDate>
              <dc:creator>Example Author</dc:creator>
              <content:encoded><![CDATA[<p>Tariffs will make stocks stronger.</p>]]></content:encoded>
            </item>
          </channel>
        </rss>
        """

        items = _parse_rss_or_atom(ET.fromstring(payload), "https://example.com/feed", "", "rss")

        self.assertEqual(len(items), 1)
        self.assertEqual(items[0].author, "Example Author")
        self.assertIn("Tariffs will make stocks stronger.", items[0].text)

    def test_parse_futu_initial_state_into_separate_posts(self) -> None:
        state = {
            "targetUid": "232693481",
            "userInfo": {"userInfo": {"nick": "Example Futu User"}},
            "feedData": {
                "feed": [
                    {
                        "author_info": {"user_id": "232693481", "nick_name": "Example Futu User"},
                        "summary": {
                            "rich_text": [
                                {"stock": {"stock_name": "IonQ Inc", "display_symbol": "IONQ.US"}},
                                {"text": " This time, the low could reach 35."},
                            ]
                        },
                        "common": {"feed_id": "116698618462612", "timestamp": "1780679603"},
                    },
                    {
                        "author_info": {"user_id": "1", "nick_name": "Other"},
                        "summary": {"rich_text": [{"stock": {"stock_name": "IonQ Inc", "display_symbol": "IONQ.US"}}]},
                        "common": {"feed_id": "116698940309908", "timestamp": "1780684514"},
                        "comment": {
                            "comment_items": [
                                {
                                    "comment_id": "116698947780612",
                                    "timestamp": "1780684628",
                                    "author": {"user_id": "232693481", "nick_name": "Example Futu User"},
                                    "rich_text_items": [{"text": "They just won't listen."}],
                                }
                            ]
                        },
                    },
                ]
            },
        }
        html = f"<script>window.__INITIAL_STATE__={json.dumps(state)};(function(){{}}());</script>"

        items = _parse_futu_profile_html(html, "https://q.futunn.com/profile/232693481/post/all", "")

        self.assertEqual(len(items), 2)
        self.assertIn("low could reach 35", items[0].text)
        self.assertIn("They just won't listen", items[1].text)

    def test_trumpstruth_feed_backfill_detection_and_url(self) -> None:
        self.assertTrue(_should_backfill_trumpstruth("https://www.trumpstruth.org/feed"))
        self.assertFalse(_should_backfill_trumpstruth("https://www.trumpstruth.org/feed?start_date=2026-01-01"))
        self.assertFalse(_should_backfill_trumpstruth("https://example.com/feed"))

        url = _feed_url_with_dates("https://www.trumpstruth.org/feed?foo=bar", date(2026, 5, 1), date(2026, 5, 31))

        self.assertIn("foo=bar", url)
        self.assertIn("start_date=2026-05-01", url)
        self.assertIn("end_date=2026-05-31", url)
