"""DWG 文件识别。

引擎 ezdxf 只读 DXF；DWG 是封闭的二进制格式（R13…R2018 各版本结构不同），
本工具不自行解析。这里只负责在用户拿 DWG 来检查时说清楚该怎么办，而不是
把一句 "DXFStructureError" 直接丢给用户。
"""

from __future__ import annotations

from pathlib import Path

# DWG 文件头固定是 AC10 加两位版本号：AC1015=2000、AC1018=2004、AC1032=2018。
_MAGIC = b"AC10"

HINT = (
    "这是 DWG 文件，cadspec 只读 DXF。\n\n"
    "请在 CAD 里「另存为」DXF（建议选 AutoCAD 2018 DXF），再检查一次。\n"
    "如果手上 DWG 很多，可以先用 ODA File Converter 批量转成 DXF。\n"
)


def is_dwg(path: str | Path) -> bool:
    """按文件头判断，不看扩展名：DXF 改名成 .dwg 也能正常读。"""
    try:
        with Path(path).open("rb") as fh:
            head = fh.read(6)
    except OSError:
        return False
    return head.startswith(_MAGIC)


def hint_for(path: str | Path) -> str | None:
    return HINT if is_dwg(path) else None
