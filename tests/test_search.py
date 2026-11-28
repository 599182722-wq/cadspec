# -*- coding: utf-8 -*-
"""L1 检索：一句人话能不能落到对的那条上。

top-1 用例是真实提问的回归集：改打分、改同义词表之后先看这十条有没有退。
"""
from __future__ import annotations

import json
import subprocess
import sys

import pytest

from cadspec.search import normalize, render_text, search

# 查询 → 应该排第一的条文。选的都是「这句话只可能问这条」的例子。
TOP1 = [
    ("住宅厨房最小使用面积", "GB55038-2025/4.1.4"),
    ("楼梯踏步宽度", "GB55031-2022/5.3.9"),
    ("轮椅坡道坡度", "GB55019-2021/2.3.1"),
    ("卧室最小面积", "GB55038-2025/4.1.1"),
    ("卫生间最小面积", "GB55038-2025/4.1.6"),
    ("阳台栏杆高度", "GB55038-2025/4.1.15"),
    ("走廊净宽", "GB55038-2025/4.2.1"),
    ("住宅层高", "GB55038-2025/4.1.2"),
    ("户门通行净宽", "GB55038-2025/4.1.14"),
    ("轴号圆圈直径", "GBT50001-2017/8.0.2"),
    ("图线线宽", "GBT50001-2017/4.0.1"),
    ("尺寸标注数量", "SJD-2016/4.3.4-1"),
]


@pytest.mark.parametrize(("query", "expected"), TOP1)
def test_top1(query: str, expected: str) -> None:
    hits = search(query, limit=3)
    assert hits, f"{query} 没有结果"
    assert hits[0].clause.clause_id == expected, [
        (h.clause.clause_id, round(h.score, 1)) for h in hits
    ]


def test_empty_query_is_empty() -> None:
    assert search("") == []
    assert search("   ") == []


def test_nonsense_query_returns_nothing() -> None:
    """查不到就返回空，不拿字面碎片凑数。"""
    assert search("量子纠缠态") == []


def test_standard_filter() -> None:
    hits = search("厨房", standard="GB55038-2025", limit=10)
    assert hits
    assert all(h.clause.standard == "GB55038-2025" for h in hits)


def test_section_filter() -> None:
    hits = search("楼梯", section="5.3", limit=10)
    assert hits
    assert all("5.3" in h.clause.chapter for h in hits)


def test_synonym_expansion() -> None:
    """「灶间」在库里一条都没有，靠同义词表扩到「厨房」。"""
    hits = search("灶间最小面积", limit=3)
    assert hits
    assert "厨房" in hits[0].clause.verbatim


def test_normalize_units() -> None:
    assert normalize("厨房 3.5平方米") == "厨房 3.5㎡"
    assert normalize("净宽５００毫米") == "净宽500mm"


def test_render_text_lists_verbatim() -> None:
    hits = search("厨房最小面积", limit=2)
    text = render_text(hits, "厨房最小面积")
    assert hits[0].clause.clause_id in text
    assert "依据" in text
    assert "没有找到" in render_text([], "量子纠缠态")


def test_hit_as_dict_has_machine() -> None:
    hit = search("厨房最小面积", limit=1)[0]
    data = hit.as_dict()
    assert data["clause_id"] == "GB55038-2025/4.1.4"
    assert data["checkable"] == "full"
    assert isinstance(data["matched"], list) and data["matched"]


def test_cli_ask_json(tmp_path) -> None:
    out = tmp_path / "hits.json"
    proc = subprocess.run(
        [
            sys.executable,
            "-m",
            "cadspec.cli",
            "ask",
            "厨房最小面积",
            "--format",
            "json",
            "--limit",
            "2",
            "-o",
            str(out),
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    assert proc.returncode == 0, proc.stderr
    data = json.loads(out.read_text(encoding="utf-8"))
    assert len(data) == 2
    assert data[0]["clause_id"] == "GB55038-2025/4.1.4"
    assert out.read_bytes()[:3] != b"\xef\xbb\xbf"  # UTF-8 无 BOM
