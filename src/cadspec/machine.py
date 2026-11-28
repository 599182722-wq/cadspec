# -*- coding: utf-8 -*-
"""机器可读约束（M2）：把「画图时该取多少」单独存一层。

条文原文适合人读，`machine.checkable` 只回答「能不能自动判」。但 agent 画图前
要的是数值：卧室至少 5㎡、户门净宽至少 0.9m。这些值收在 `data/constraints.yaml`，
加载时合并进 `Clause.machine["constraints"]`，检索结果里就能直接带出来。

字段名自带单位（`_mm`、`_m2`），`max_slope` 用 "1:12" 这种字符串。之所以不让每条
约束自己写 `unit`，是因为单位写错比字段名写错更难发现；字段名只有一个来源。
"""
from __future__ import annotations

import re
import unicodedata
from pathlib import Path
from typing import Any

import yaml

from .model import Clause

# 字段 → 单位类别。新增字段必须同时进这张表，否则校验器会拒。
FIELD_UNITS: dict[str, str] = {
    "min_area_m2": "m2",
    "max_area_m2": "m2",
    "min_short_side_mm": "mm",
    "min_width_mm": "mm",
    "max_width_mm": "mm",
    "min_clear_width_mm": "mm",
    "min_depth_mm": "mm",
    "min_height_mm": "mm",
    "max_height_mm": "mm",
    "min_tread_mm": "mm",
    "max_riser_mm": "mm",
    "min_handrail_height_mm": "mm",
    "max_handrail_height_mm": "mm",
    "min_railing_height_mm": "mm",
    "max_gap_mm": "mm",
    "min_clearance_mm": "mm",
    "max_rise_mm": "mm",
    "max_level_difference_mm": "mm",
    "max_distance_mm": "mm",
    "min_steps": "count",
    "max_steps": "count",
    "min_count": "count",
    "max_slope": "ratio",
    "max_angle_deg": "deg",
    "min_cof": "cof",
}

UNIT_LABELS = {
    "mm": "mm",
    "m2": "m²",
    "count": "个",
    "ratio": "坡度",
    "deg": "°",
    "cof": "静摩擦系数",
}

_FIELD_LABELS = {
    "min_area_m2": "使用面积",
    "max_area_m2": "面积",
    "min_short_side_mm": "短边净宽",
    "min_width_mm": "宽度",
    "max_width_mm": "宽度",
    "min_clear_width_mm": "净宽",
    "min_depth_mm": "进深",
    "min_height_mm": "高度",
    "max_height_mm": "高度",
    "min_tread_mm": "踏步宽度",
    "max_riser_mm": "踏步高度",
    "min_handrail_height_mm": "扶手高度",
    "max_handrail_height_mm": "扶手高度",
    "min_railing_height_mm": "栏杆高度",
    "max_gap_mm": "杆件净距",
    "min_clearance_mm": "净距",
    "max_rise_mm": "提升高度",
    "max_level_difference_mm": "高差",
    "max_distance_mm": "距离",
    "min_steps": "踏步数",
    "max_steps": "踏步数",
    "min_count": "数量",
    "max_slope": "坡度",
    "max_angle_deg": "角度",
    "min_cof": "静摩擦系数",
}

_RATIO_RE = re.compile(r"^1:\d+(?:\.\d+)?$")
_NUM_RE = re.compile(r"\d+(?:\.\d+)?")


class ConstraintError(ValueError):
    """constraints.yaml 的数据不合约定。"""


def _norm(text: str) -> str:
    text = unicodedata.normalize("NFKC", text)
    return text.replace("∶", ":").replace("：", ":")


def _numbers(text: str) -> list[float]:
    return [float(t) for t in _NUM_RE.findall(_norm(text))]


def value_in_verbatim(verbatim: str, field: str, value: Any) -> bool:
    """数值是否真的在条文里出现过。

    mm 字段同时接受米制写法（1800 ↔ 1.80m）；这是唯一允许的换算，避免把
    0.9 和 900 当成两个不相干的数。
    """
    unit = FIELD_UNITS[field]
    text = _norm(verbatim)
    if unit == "ratio":
        return str(value) in text
    if not isinstance(value, (int, float)):
        return False
    candidates = [float(value)]
    if unit == "mm":
        candidates.append(float(value) / 1000.0)
    nums = _numbers(verbatim)
    return any(abs(n - c) < 1e-9 for n in nums for c in candidates)


def _item_problems(
    cid: str, idx: int, item: dict[str, Any], clause: Clause | None
) -> list[str]:
    where = f"{cid} 第 {idx + 1} 条约束"
    problems: list[str] = []
    if not isinstance(item, dict):
        return [f"{where}: 不是映射（应为 subject/field/value）"]
    subject = item.get("subject")
    field = item.get("field")
    if not isinstance(subject, str) or not subject.strip():
        problems.append(f"{where}: subject 不能为空")
    elif subject != subject.strip():
        problems.append(f"{where}: subject 首尾有空白")
    if field not in FIELD_UNITS:
        problems.append(f"{where}: 未知字段 {field!r}，允许的字段见 machine.FIELD_UNITS")
        return problems

    value = item.get("value")
    unit = FIELD_UNITS[field]
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        problems.append(f"{where}: value 必须是数字或字符串")
        return problems
    if unit == "ratio":
        if not isinstance(value, str) or not _RATIO_RE.match(value):
            problems.append(f"{where}: {field} 应为 '1:12' 形式的字符串")
    elif isinstance(value, str):
        problems.append(f"{where}: {field} 是数值字段，不能是字符串 {value!r}")
    elif unit == "count":
        if int(value) != value or value < 1:
            problems.append(f"{where}: {field} 必须是正整数")
    elif unit == "cof":
        if not 0 < value <= 1:
            problems.append(f"{where}: {field} 应在 (0, 1] 之间")
    elif unit == "deg":
        if not 0 < value < 90:
            problems.append(f"{where}: {field} 应在 (0, 90) 度之间")
    elif value <= 0:
        problems.append(f"{where}: {field} 必须大于 0")

    for key in ("condition", "basis", "note"):
        if key in item and not isinstance(item[key], str):
            problems.append(f"{where}: {key} 必须是字符串")
    if clause is not None and not item.get("basis") and not value_in_verbatim(
        clause.verbatim, field, value
    ):
        problems.append(
            f"{where}: 数值 {value!r} 在条文里找不到"
            "（原文没有这个数就写 basis 说明推算依据）"
        )
    return problems


def _load_yaml(path: Path) -> dict:
    with path.open("r", encoding="utf-8") as fh:
        return yaml.safe_load(fh) or {}


def load_constraints(path: Path | None = None) -> dict[str, dict[str, Any]]:
    """读 data/constraints.yaml → {clause_id: {"checkable": ..., "items": [...]}}。

    checkable 允许写在约束表里：一条条文能填出数值，本身就说明了它能判到什么
    程度。kb yaml 里已经声明过的，以 kb 为准（merge 时只补缺，不覆盖）。
    """
    if path is None:
        from .kb import CONSTRAINTS_FILE  # 延迟导入，避免 kb ↔ machine 循环

        path = CONSTRAINTS_FILE
    if not path.exists():
        return {}
    doc = _load_yaml(path)
    if doc.get("version") != 1:
        raise ConstraintError(f"{path}: version 应为 1")
    table: dict[str, dict[str, Any]] = {}
    for entry in doc.get("constraints") or []:
        if not isinstance(entry, dict) or not entry.get("clause"):
            raise ConstraintError(f"{path}: 每条约束都要有 clause")
        cid = entry["clause"]
        items = entry.get("items")
        if not isinstance(items, list) or not items:
            raise ConstraintError(f"{cid}: items 必须是非空列表")
        level = entry.get("checkable")
        if level is not None and level not in ("full", "partial", "none"):
            raise ConstraintError(
                f"{cid}: checkable={level!r} 不是 full / partial / none"
            )
        dst = table.setdefault(cid, {"checkable": None, "items": []})
        if level:
            if dst["checkable"] and dst["checkable"] != level:
                raise ConstraintError(f"{cid}: 同一句出现了两个 checkable")
            dst["checkable"] = level
        for item in items:
            if not isinstance(item, dict):
                raise ConstraintError(f"{cid}: items 里的条目必须是映射")
            dst["items"].append(dict(item))
    return table


def merge_constraints(
    clauses: dict[str, Clause], table: dict[str, dict[str, Any]]
) -> None:
    """把约束合并进 Clause.machine。未知 clause_id 直接报错，不静默丢。"""
    unknown = sorted(set(table) - set(clauses))
    if unknown:
        raise ConstraintError(
            "constraints.yaml 引用了不存在的条文: " + "、".join(unknown[:5])
        )
    for cid, entry in table.items():
        machine = dict(clauses[cid].machine or {})
        if entry.get("checkable"):
            machine.setdefault("checkable", entry["checkable"])
        existing = machine.get("constraints") or []
        machine["constraints"] = list(existing) + list(entry["items"])
        clauses[cid].machine = machine


def validate_clauses(clauses: dict[str, Clause]) -> list[str]:
    """校验已合并到 Clause 上的约束；`kb verify` 与测试共用。"""
    problems: list[str] = []
    seen: dict[tuple[str, str, str, str, str], str] = {}
    for cid in sorted(clauses):
        clause = clauses[cid]
        machine = clause.machine or {}
        items = machine.get("constraints")
        if items is None:
            continue
        if not isinstance(items, list) or not items:
            problems.append(f"{cid}: machine.constraints 必须是非空列表")
            continue
        level = machine.get("checkable")
        if level not in ("full", "partial"):
            problems.append(
                f"{cid}: 有数值约束，但 checkable={level!r}"
                "（约束表或 kb yaml 要声明 full / partial）"
            )
        for idx, item in enumerate(items):
            problems.extend(_item_problems(cid, idx, item, clause))
            if not isinstance(item, dict):
                continue
            key = (
                cid,
                str(item.get("subject")),
                str(item.get("field")),
                str(item.get("value")),
                str(item.get("condition", "")),
            )
            if key in seen:
                problems.append(f"{cid}: 约束重复（{key[1]} / {key[2]} / {key[3]}）")
            seen[key] = cid
    return problems


def describe(item: dict[str, Any]) -> str:
    """一条约束的人话写法，给 ask / constrain 共用。

    `卧室 使用面积 ≥ 5 m²（兼起居室的卧室）`——先说对象，再说取多少，
    条件放括号里，agent 一眼能看出要往图上放什么。
    """
    field = item["field"]
    unit = FIELD_UNITS[field]
    value = item["value"]
    op = "≤" if field.startswith("max") else "≥"
    label = _FIELD_LABELS.get(field, field)
    if unit == "mm" and isinstance(value, (int, float)) and value >= 1000:
        shown = f"{value / 1000:g} m"
    elif unit == "ratio":
        shown = f"1:{str(value).split(':')[-1]}"
    elif unit == "cof":
        shown = f"{value:g}"
    else:
        shown = f"{value} {UNIT_LABELS[unit]}"
    text = f"{item['subject']} {label} {op} {shown}"
    if item.get("condition"):
        text += f"（{item['condition']}）"
    return text


def coverage(clauses: dict[str, Clause]) -> tuple[int, int]:
    """(有条文约束的条数, 约束总条数)。"""
    clause_count = 0
    item_count = 0
    for clause in clauses.values():
        items = (clause.machine or {}).get("constraints")
        if items:
            clause_count += 1
            item_count += len(items)
    return clause_count, item_count
