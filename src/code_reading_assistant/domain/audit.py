"""監査役の答えの形。どの入口からも届かない関数と、決まった手順で付けた手がかり。"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, order=True)
class Unreached:
    node_id: str
    hint: str  # external_decorator・no_inbound・only_from_unreached
