"""Narrative-model pricing in the simulator executor.

Cost must follow the model that generated each narrative, and a model with no
price must fail before any generation spends money.
"""

from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

import pytest

from src.simulator.executor import ExecutorConfig, narrative_cost_usd, run
from src.simulator.spec import save_spec
from tests.simulator.helpers import priced_narrative
from tests.simulator.test_executor import (
    _WS_SLUG,
    _make_entry,
    _make_spec,
    _make_supabase_client,
    _patch_executor_deps,
)


def test_known_model_cost_is_hand_computed_dollars() -> None:
    # claude-opus-4-6: $5/M input, $25/M output, $0.50/M cache read.
    # 2,000,000 in * $5/M = $10.00; 100,000 out * $25/M = $2.50;
    # 4,000,000 cached * $0.50/M = $2.00; total $14.50.
    cost = narrative_cost_usd("claude-opus-4-6", 2_000_000, 100_000, 4_000_000)

    assert cost == pytest.approx(14.50)


def test_unknown_model_raises_key_error() -> None:
    with pytest.raises(KeyError, match="no pricing for narrative model"):
        narrative_cost_usd("claude-not-a-model", 1, 1, 1)


def test_run_with_unpriced_model_raises_before_any_generation(tmp_path: Path) -> None:
    spec_path = tmp_path / f"trajectory.{_WS_SLUG}.yaml"
    save_spec(_make_spec(entries=[_make_entry()]), spec_path)
    config = ExecutorConfig(
        workspace_slug=_WS_SLUG,
        spec_path=spec_path,
        model="claude-not-a-model",
        dry_run=False,
    )
    patches = _patch_executor_deps()

    with patches[0], patches[1], patches[2], patches[3] as mock_gen, patches[4], patches[5]:
        with pytest.raises(KeyError, match="claude-not-a-model"):
            run(config, _make_supabase_client())

    mock_gen.assert_not_called()


def test_run_accumulates_cost_at_the_narratives_model_rates(tmp_path: Path) -> None:
    spec_path = tmp_path / f"trajectory.{_WS_SLUG}.yaml"
    save_spec(_make_spec(entries=[_make_entry()]), spec_path)
    config = ExecutorConfig(workspace_slug=_WS_SLUG, spec_path=spec_path, dry_run=False)
    sonnet_narrative = priced_narrative(model="claude-sonnet-5-5")
    patches = _patch_executor_deps()

    with (
        patches[0],
        patches[1],
        patches[2],
        patch(
            "src.simulator.executor._generate_narrative_for_week",
            return_value=(sonnet_narrative, 1_000_000, 100_000, 500_000),
        ),
        patches[4],
        patches[5],
    ):
        result = run(config, _make_supabase_client())

    # claude-sonnet-5-5 per narrative: 1M in * $2/M = $2.00; 100k out * $10/M = $1.00;
    # 500k cached * $0.10/M = $0.05; $3.05. Opus 4.6 rates would give $10.25 each.
    assert result.narratives_generated >= 1
    assert result.cost_usd == pytest.approx(3.05 * result.narratives_generated)
