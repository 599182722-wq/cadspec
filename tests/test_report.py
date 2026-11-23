# -*- coding: utf-8 -*-
"""报告渲染的边界条件。

窗口化的 exe（PyInstaller --windowed）里 sys.stdout / sys.stderr 是 None。
`report` 在 import 时探测终端是否支持颜色，早期实现直接写 sys.stdout.isatty()，
于是 exe 里点「检查」只会得到一句 `'NoneType' object has no attribute 'isatty'`。
"""
from __future__ import annotations

import os
import subprocess
import sys


def _env_without_no_color() -> dict[str, str]:
    env = dict(os.environ)
    env.pop("NO_COLOR", None)
    return env


def test_report_imports_when_stdout_is_none() -> None:
    """sys.stdout 为 None 时必须能 import，且颜色关闭。"""
    code = (
        "import sys; sys.stdout = None; import cadspec.report as r; "
        "assert r.USE_COLOR is False"
    )
    proc = subprocess.run(
        [sys.executable, "-c", code],
        env=_env_without_no_color(),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    assert proc.returncode == 0, proc.stderr


def test_set_color_false_strips_ansi() -> None:
    """GUI 把报告贴进 Text 控件，必须能显式关掉 ANSI 转义序列。"""
    from cadspec import report

    old = report.USE_COLOR
    try:
        report.set_color(False)
        assert report._c("文字", "red") == "文字"
    finally:
        report.set_color(old)
