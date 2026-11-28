# -*- coding: utf-8 -*-
"""M2 机器可读约束：字段、单位、以及「这个数是不是条文里真有的」。

约束表是数据，最怕的不是少，是编。这里既验结构，也验每个数值都能在原文
里找到，或者有明确的 basis 说明它是怎么推出来的。
"""
from __future__ import annotations

import pytest
import yaml

from cadspec.kb import CONSTRAINTS_FILE, load_clauses
from cadspec.machine import (
    FIELD_UNITS,
    ConstraintError,
    coverage,
    load_constraints,
    merge_constraints,
    validate_clauses,
    value_in_verbatim,
)
from cadspec.model import Clause


def _clause(cid: str, verbatim: str, items: list[dict] | None = None) -> Clause:
    machine = {"checkable": "full"}
    if items is not None:
        machine["constraints"] = items
    return Clause(
        clause_id=cid,
        standard="GB55038-2025",
        standard_name="住宅项目规范",
        chapter="4.1 套内空间",
        verbatim=verbatim,
        machine=machine,
    )


def test_table_covers_40_to_60_clauses() -> None:
    table = load_constraints()
    items = sum(len(v["items"]) for v in table.values())
    assert 40 <= len(table) <= 60, f"{len(table)} 条条文，M2 目标 40~60"
    assert items >= 80, f"只有 {items} 项约束，平均每条纹不到 2 项"


def test_constraints_are_merged_into_clauses() -> None:
    clauses = load_clauses()
    constrained, items = coverage(clauses)
    assert constrained == len(load_constraints())
    assert items > 100

    clause = clauses["GB55038-2025/4.1.1"]
    got = (clause.machine or {}).get("constraints")
    assert got, "4.1.1 应有卧室面积/短边约束"
    fields = {(c["subject"], c["field"], c["value"]) for c in got}
    assert ("卧室", "min_area_m2", 5) in fields
    assert ("卧室", "min_area_m2", 9) in fields
    assert ("卧室", "min_short_side_mm", 1800) in fields


def test_every_constrained_clause_declares_checkable() -> None:
    """有数值约束就必须声明可判程度；否则 constrain 会给出没有依据的数。"""
    for cid, clause in load_clauses().items():
        items = (clause.machine or {}).get("constraints")
        if not items:
            continue
        level = (clause.machine or {}).get("checkable")
        assert level in ("full", "partial"), f"{cid}: checkable={level!r}"


def test_every_field_has_a_unit() -> None:
    for cid, entry in load_constraints().items():
        for item in entry["items"]:
            assert item["field"] in FIELD_UNITS, f"{cid}: 未知字段 {item['field']}"
            assert item["subject"].strip(), f"{cid}: subject 为空"


def test_table_itself_passes_validation() -> None:
    # kb verify 也走这条；这里单独跑一遍，定位到具体数据问题时更直接。
    assert validate_clauses(load_clauses()) == []


def test_shipped_yaml_is_utf8_without_bom() -> None:
    raw = CONSTRAINTS_FILE.read_bytes()
    assert not raw.startswith(b"\xef\xbb\xbf")
    assert yaml.safe_load(raw.decode("utf-8"))["version"] == 1


def test_mm_value_accepts_metre_spelling() -> None:
    """1800 ↔ 1.80m 是唯一允许的换算；不能把 0.9 和 900 当两个不相干的数。"""
    assert value_in_verbatim("短边净宽不应小于1.80m。", "min_short_side_mm", 1800)
    assert value_in_verbatim("短边净宽不应小于1800mm。", "min_short_side_mm", 1800)
    assert value_in_verbatim("踏步宽度不应小于0.26m。", "min_tread_mm", 260)
    assert not value_in_verbatim("踏步宽度不应小于0.26m。", "min_tread_mm", 300)


def test_ratio_must_look_like_one_to_n() -> None:
    assert value_in_verbatim("坡度不应大于1:12。", "max_slope", "1:12")
    assert not value_in_verbatim("坡度不应大于1:12。", "max_slope", "1:13")


def test_unknown_field_is_rejected() -> None:
    clause = _clause("X/1", "净宽不应小于900mm。",
                     [{"subject": "门", "field": "min_width", "value": 900}])
    problems = validate_clauses({"X/1": clause})
    assert any("未知字段" in p for p in problems)


def test_string_number_is_rejected() -> None:
    clause = _clause("X/1", "净宽不应小于900mm。",
                     [{"subject": "门", "field": "min_clear_width_mm", "value": "900"}])
    problems = validate_clauses({"X/1": clause})
    assert any("不能是字符串" in p for p in problems)


def test_number_not_in_text_needs_basis() -> None:
    items = [{"subject": "门", "field": "min_clear_width_mm", "value": 1200}]
    clause = _clause("X/1", "门洞净宽不应小于0.90m。", items)
    problems = validate_clauses({"X/1": clause})
    assert any("在条文里找不到" in p for p in problems)

    items[0]["basis"] = "按 0.90m 加两侧门套各 0.15m 推算"
    clause = _clause("X/1", "门洞净宽不应小于0.90m。", items)
    assert validate_clauses({"X/1": clause}) == []


def test_duplicate_constraint_is_rejected() -> None:
    items = [
        {"subject": "门", "field": "min_clear_width_mm", "value": 900},
        {"subject": "门", "field": "min_clear_width_mm", "value": 900},
    ]
    clause = _clause("X/1", "门洞净宽不应小于0.90m。", items)
    problems = validate_clauses({"X/1": clause})
    assert any("约束重复" in p for p in problems)


def test_merge_rejects_unknown_clause() -> None:
    with pytest.raises(ConstraintError, match="不存在的条文"):
        merge_constraints(
            {"X/1": _clause("X/1", "净宽不应小于900mm。")},
            {"X/404": {"items": [
                {"subject": "门", "field": "min_clear_width_mm", "value": 900}
            ]}},
        )


def test_load_constraints_keeps_condition_and_basis() -> None:
    table = load_constraints()
    items = [i for v in table.values() for i in v["items"]]
    assert any(i.get("condition") for i in items)
    assert any(i.get("basis") for i in items)
