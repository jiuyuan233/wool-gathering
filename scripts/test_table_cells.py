"""回归测试：标题/福利里的换行不能撑破 Markdown 表格。

运行：python3 -m unittest test_table_cells -v（在 scripts/ 目录下）
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from calendar_generator import _md_table
from dedup import normalize_activity
from utils import md_cell


class TestMdCell(unittest.TestCase):
    def test_collapses_newlines_and_escapes_pipe(self):
        self.assertEqual(md_cell("第一行\n第二行 | 管道"), "第一行 第二行 \\| 管道")

    def test_collapses_tabs_and_runs_of_spaces(self):
        self.assertEqual(md_cell("  a\t b\r\n\r\nc  "), "a b c")

    def test_none_and_empty(self):
        self.assertEqual(md_cell(None), "")
        self.assertEqual(md_cell(""), "")


class TestMdTableRowStaysOneLine(unittest.TestCase):
    def test_title_with_newline_renders_single_row(self):
        acts = [{
            "status": "active",
            "title": "标题第一行\n第二行 | 管道",
            "value": "免费\n额度",
            "start_date": "2026-12-01",
            "end_date": "2027-01-01",
            "days_left": 3,
            "claim_url": "https://example.com",
        }]
        lines = _md_table(acts).strip().splitlines()
        # 表头 + 分隔线 + 恰好一行数据
        self.assertEqual(len(lines), 3)
        self.assertIn("标题第一行 第二行 \\| 管道", lines[2])
        self.assertIn("免费 额度", lines[2])


class TestNormalizeCollapsesTitle(unittest.TestCase):
    def test_new_title_has_no_internal_newline(self):
        norm = normalize_activity({"title": "a\n\nb  c", "value": "x\ny"}, "ai")
        self.assertEqual(norm["title"], "a b c")
        self.assertEqual(norm["value"], "x y")


if __name__ == "__main__":
    unittest.main()
