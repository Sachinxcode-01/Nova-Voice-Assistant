"""Unit tests for Tools.time_volume_bright.calculate_date_difference."""

from __future__ import annotations

import asyncio
import re
from datetime import datetime
from pathlib import Path

import pytest

from Tools import time_volume_bright


def test_june_2026_to_dec_25_2026() -> None:
    d1, is_mo = time_volume_bright._parse_flexible_date("June 2026", reference=datetime(2026, 12, 25))
    assert d1 == datetime(2026, 6, 1)
    assert is_mo is True

    # Exact days between 2026-06-01 and 2026-12-25 = 207
    assert (datetime(2026, 12, 25) - d1).days == 207
    # End of June 2026 (2026-06-30) to 2026-12-25 = 178
    assert (datetime(2026, 12, 25) - datetime(2026, 6, 30)).days == 178


def test_flexible_date_formats() -> None:
    ref = datetime(2026, 12, 25)
    assert time_volume_bright._parse_flexible_date("today", reference=ref) == (ref, False)
    assert time_volume_bright._parse_flexible_date("current date", reference=ref) == (ref, False)
    assert time_volume_bright._parse_flexible_date("15/06/2026", reference=ref) == (datetime(2026, 6, 15), False)
    assert time_volume_bright._parse_flexible_date("2026-06", reference=ref) == (datetime(2026, 6, 1), True)
    assert time_volume_bright._parse_flexible_date("June 15th, 2026", reference=ref) == (datetime(2026, 6, 15), False)
    with pytest.raises(ValueError):
        time_volume_bright._parse_flexible_date("not-a-date", reference=ref)


def test_calculate_date_difference_output_and_month_note() -> None:
    out = asyncio.run(time_volume_bright.calculate_date_difference("June 2026", "2026-12-25"))
    assert "207 days" in out
    assert "29 weeks, 4 days" in out
    assert "6 months, 24 days" in out
    assert "178 days" in out


def test_calculate_date_difference_registered_in_agent() -> None:
    src = Path("agent.py").read_text(encoding="utf-8")
    m = re.search(r"tool_list\s*=\s*\[(.*?)\n\s*\]", src, re.S)
    assert m is not None
    items = [
        line.strip().rstrip(",")
        for line in m.group(1).splitlines()
        if line.strip() and not line.strip().startswith("#")
    ]
    assert "calculate_date_difference" in items
    assert len(items) == len(set(items))
    assert len(items) == len(set(items))
