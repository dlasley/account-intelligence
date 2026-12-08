"""Shared mock builders for simulator executor tests.

The executor prices every narrative by its model id, so a mocked config or
mocked narrative must carry a real id rather than a bare MagicMock attribute.
"""

from __future__ import annotations

from unittest.mock import MagicMock

PRICED_MODEL = "claude-opus-4-6"


def priced_config(model: str = PRICED_MODEL) -> MagicMock:
    """Stand-in for ``load_config`` output whose narrative model is ``model``."""
    cfg = MagicMock()
    cfg.narrative_generation.model = model
    return cfg


def priced_narrative(model: str = PRICED_MODEL) -> MagicMock:
    """Stand-in for a generated Narrative whose ``model`` is ``model``."""
    narr = MagicMock()
    narr.model = model
    narr.engagement = 70
    narr.sentiment = 65
    narr.signals_considered = []
    return narr
