# -*- coding: utf-8 -*-
"""DWG 识别：只提示，不解析。"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from cadspec.dwg import hint_for, is_dwg


def test_dwg_header_is_detected(tmp_path: Path) -> None:
    path = tmp_path / "屋顶.dwg"
    path.write_bytes(b"AC1032" + b"\x00" * 32)
    assert is_dwg(path)
    hint = hint_for(path)
    assert hint is not None
    assert "另存为" in hint and "DXF" in hint


def test_dxf_is_not_dwg(tmp_path: Path) -> None:
    path = tmp_path / "plan.dxf"
    path.write_text("0\nSECTION\n", encoding="ascii")
    assert not is_dwg(path)
    assert hint_for(path) is None


def test_missing_file_is_not_dwg(tmp_path: Path) -> None:
    assert not is_dwg(tmp_path / "nope.dwg")
    assert hint_for(tmp_path / "nope.dwg") is None


def test_cli_explains_dwg_instead_of_traceback(tmp_path: Path) -> None:
    path = tmp_path / "plan.dwg"
    path.write_bytes(b"AC1032" + b"\x00" * 32)
    proc = subprocess.run(
        [sys.executable, "-m", "cadspec.cli", "check", str(path)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    assert proc.returncode == 2
    assert "DWG 文件" in proc.stderr
    assert "另存为" in proc.stderr
    assert "读取 DXF 失败" not in proc.stderr
