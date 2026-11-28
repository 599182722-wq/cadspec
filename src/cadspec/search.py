# -*- coding: utf-8 -*-
"""L1 检索层：把一句人话查询落到条文上。

不引入向量检索——626 条条文的关键词与原文都在内存里，字符 n-gram +
IDF 足够快，也守住了「零依赖」这条线。打分字段的权重是：

1. 条文原文命中（verbatim，最高）
2. 解读命中（interpret）
3. 关键词/章节命中（关键词是章节级标签，权重低）

同义词表（data/synonyms.yaml）只做查询扩展，不改变条文本身。
"""

from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from .kb import DATA_DIR, load_clauses
from .machine import describe
from .model import Clause

_CJK = re.compile(r"[\u3400-\u9fff]+")
_LATIN = re.compile(r"[a-z0-9]+(?:\.[0-9]+)*(?:[a-z%]+)?")

# 字段权重：原文 > 解读 > 关键词 > 章节。
# 关键词是章节级标签（如「套内空间」），单独命中不代表条文切题，所以压低。
_W_KEYWORD = 1.0
_W_VERBATIM = 2.0
_W_INTERPRET = 1.0
_W_CHAPTER = 0.3

# 同义词命中的折扣：它不是查询原词，只用来补召回。
_SYNONYM_WEIGHT = 0.7

_UNIT_MAP = (
    ("平方米", "㎡"), ("平米", "㎡"), ("平方", "㎡"),
    ("m2", "㎡"), ("m²", "㎡"),
    ("毫米", "mm"), ("厘米", "cm"),
)


def normalize(text: str) -> str:
    """统一全角/半角、常见单位写法，供匹配用（展示仍用原文）。"""
    out = text.lower()
    for src, dst in _UNIT_MAP:
        out = out.replace(src, dst)
    # 全角数字/字母 → 半角
    out = "".join(
        chr(ord(ch) - 0xFEE0) if "\uff01" <= ch <= "\uff5e" else ch
        for ch in out
    )
    return out


def _terms(text: str, *, grams: bool = True) -> dict[str, float]:
    """把查询拆成词项：CJK 取 2~4 字 n-gram，拉丁/数字按 token。"""
    out: dict[str, float] = {}
    for run in _CJK.findall(text):
        if not grams or len(run) < 2:
            continue
        for n in (2, 3, 4):
            for i in range(len(run) - n + 1):
                out[run[i:i + n]] = 1.0
    for tok in _LATIN.findall(text):
        if len(tok) >= 2:
            out[tok] = 1.0
    return out


@lru_cache(maxsize=1)
def load_synonyms(path: str | None = None) -> tuple[tuple[str, ...], ...]:
    """同义词组。文件不存在时返回空表——检索仍然能跑，只是召回弱一点。"""
    p = Path(path) if path else DATA_DIR / "synonyms.yaml"
    if not p.is_file():
        return ()
    import yaml

    doc = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
    groups = []
    for raw in doc.get("groups") or []:
        words = tuple(normalize(str(w)) for w in raw if str(w).strip())
        if len(words) >= 2:
            groups.append(words)
    return tuple(groups)


def _expand(query: str, synonyms: tuple[tuple[str, ...], ...]) -> dict[str, float]:
    """查询词项 + 同义词扩展。扩展词带折扣权重。

    扩展词只加整词，不再拆 n-gram：像「不应小于」这种四字句式，拆开会把
    「不应」「小于」等碎片撒进所有含否定句的条文，反而盖过原查询。
    """
    q = normalize(query)
    terms = _terms(q)
    for group in synonyms:
        if any(word in q for word in group):
            for word in group:
                if len(word) >= 2:
                    terms.setdefault(word, _SYNONYM_WEIGHT)
    return terms


def _fields(clause: Clause) -> tuple[str, str, str, str]:
    kw = normalize(" ".join([clause.chapter, *(str(k) for k in clause.keywords)]))
    return (
        kw,
        normalize(clause.verbatim),
        normalize(clause.interpret),
        normalize(clause.chapter),
    )


@dataclass
class Hit:
    clause: Clause
    score: float
    matched: list[str]

    def as_dict(self) -> dict:
        c = self.clause
        machine = c.machine or {}
        return {
            "clause_id": c.clause_id,
            "standard": c.standard,
            "standard_name": c.standard_name,
            "chapter": c.chapter,
            "verbatim": c.verbatim,
            "interpret": c.interpret,
            "machine": c.machine,
            "checkable": machine.get("checkable"),
            "severity": c.severity_hint.value,
            "status": c.status.value,
            "score": round(self.score, 4),
            "matched": self.matched,
        }


# 只有「房间/构件」类主体才用解读开头判断话题；净宽、线宽这类属性词
# 在每条里都出现，拿它当主语会把真正对的长条文压下去。
_ENTITY = frozenset(
    {
        "厨房", "卫生间", "起居室", "卧室", "走廊", "户门",
        "楼梯", "阳台", "栏杆", "轴号", "坡道", "电梯", "层高",
    }
)


def _subject_terms(
    query: str, synonyms: tuple[tuple[str, ...], ...]
) -> set[str]:
    """查询里出现的主体名词（来自同义词组）。用于判断「这条到底在说谁」。"""
    q = normalize(query)
    found: set[str] = set()
    for group in synonyms:
        if group[0] in _ENTITY and any(word in q for word in group):
            found.update(group)
    return found


def _lead_boost(interpret: str, subjects: set[str]) -> float:
    """主体词出现在解读开头 → 这条更可能就是在讲它。

    用解读而不是原文：原文里「多层高密度」也会含「层高」，字面靠前不可靠；
    解读是人写的摘要，开头通常就是这条的主语。
    """
    if not subjects:
        return 1.0
    pos = min((interpret.find(s) for s in subjects if s in interpret), default=-1)
    if pos < 0:
        return 0.75
    if pos <= 4:
        return 1.5
    if pos <= 12:
        return 1.25
    return 1.05


# 住宅套内才有的主体词。查询里出现它们、又没提公共/无障碍时，优先住宅规范。
_RESIDENTIAL = ("卧室", "厨房", "卫生间", "起居室", "客厅", "户门", "阳台", "层高")
_OTHER_DOMAIN = ("公共", "无障碍", "办公", "商业", "旅馆", "宿舍", "学校", "医院", "厂房")


def _domain_factor(clause: Clause, query: str) -> float:
    """领域错配降权 + 住宅问题优先住宅规范。"""
    q = normalize(query)
    body = normalize(clause.verbatim) + normalize(clause.chapter) + normalize(
        clause.standard_name
    )
    factor = 1.0
    residential = any(w in q for w in _RESIDENTIAL) and not any(
        w in q for w in _OTHER_DOMAIN
    )
    if "无障碍" in body and "无障碍" not in q:
        factor *= 0.55
    if residential:
        if "公共" in body and "公共" not in q:
            factor *= 0.6
        if clause.standard == "GB55038-2025":
            factor *= 1.4
    return factor


def search(
    query: str,
    clauses: dict[str, Clause] | None = None,
    *,
    standard: str = "",
    section: str = "",
    limit: int = 5,
) -> list[Hit]:
    """返回按相关度降序的条文。查不到返回空列表，不猜。"""
    query = (query or "").strip()
    if not query:
        return []

    clauses = clauses or load_clauses()
    synonyms = load_synonyms()
    terms = _expand(query, synonyms)
    if not terms:
        return []
    subjects = _subject_terms(query, synonyms)

    fields = {cid: _fields(c) for cid, c in clauses.items()}
    total = len(fields)
    std = normalize(standard).replace(" ", "")
    sec = normalize(section)

    # 文档频率：某个词项出现在多少条里。分母 +1 防止除零。
    df: dict[str, int] = {t: 0 for t in terms}
    for blob in fields.values():
        joined = "\n".join(blob)
        for term in terms:
            if term in joined:
                df[term] += 1

    idf = {
        term: math.log((total + 1) / (df[term] + 1)) + 1.0
        for term in terms
    }

    # 原文长度归一化（BM25 的简化版）：同样命中一个词，短条文更聚焦。
    # 关键词字段是人工摘要，不按长度惩罚。
    avgdl = sum(len(v[1]) for v in fields.values()) / max(1, total)
    k1, b = 1.2, 0.6

    def verbatim_norm(dl: int) -> float:
        return (k1 + 1.0) / (1.0 + k1 * (1.0 - b + b * dl / max(1.0, avgdl)))

    hits: list[Hit] = []
    for cid, clause in clauses.items():
        if std:
            hay = normalize(clause.standard).replace(" ", "") + normalize(
                clause.clause_id
            ).replace(" ", "")
            if std not in hay:
                continue
        if sec and sec not in normalize(clause.chapter):
            continue

        kw, verbatim, interpret, chapter = fields[cid]
        norm = verbatim_norm(len(verbatim))
        score = 0.0
        matched: list[str] = []
        for term, base in terms.items():
            weight = 0.0
            if term in kw:
                weight += _W_KEYWORD
            if term in verbatim:
                weight += _W_VERBATIM * norm
            if term in interpret:
                weight += _W_INTERPRET * 0.5
            if term in chapter:
                weight += _W_CHAPTER
            if weight:
                score += weight * base * idf[term]
                matched.append(term)

        if score > 0:
            score *= _lead_boost(interpret, subjects) * _domain_factor(clause, query)
            hits.append(Hit(clause=clause, score=score, matched=matched))

    hits.sort(key=lambda h: (-h.score, h.clause.clause_id))
    return hits[:max(0, limit)]


def render_text(hits: list[Hit], query: str, limit_note: str = "") -> str:
    if not hits:
        return (
            f"没有找到与「{query}」匹配的条文。\n"
            "可以试试更短的关键词（如「厨房 面积」），或去掉 --standard / --section。"
        )
    out = [f"「{query}」的检索结果（{len(hits)} 条）", ""]
    for i, hit in enumerate(hits, 1):
        c = hit.clause
        mark = {"error": "!", "warning": "~", "info": "-"}[c.severity_hint.value]
        out.append(
            f"{i}. {mark} {c.clause_id}   相关度 {hit.score:.2f}   "
            f"{c.standard}《{c.standard_name}》 {c.chapter}"
        )
        out.append("   依据 " + (c.verbatim or "（无原文）").replace("\n", "\n   "))
        if c.interpret:
            out.append("   解读 " + c.interpret.replace("\n", "\n   "))
        machine = c.machine or {}
        constraints = machine.get("constraints") or []
        if constraints:
            out.append("   该取多少")
            for item in constraints:
                line = describe(item)
                basis = item.get("basis")
                out.append("     · " + line + (f"（推算：{basis}）" if basis else ""))
        rest = {k: v for k, v in machine.items() if k != "constraints"}
        if rest:
            out.append("   机器可读 " + json.dumps(rest, ensure_ascii=False))
        out.append("")
    if limit_note:
        out.append(limit_note)
    return "\n".join(out).rstrip() + "\n"
