"""Tests for src/integrations/shapes.py: shape-based vendor classification."""

import json
import random
from datetime import UTC, datetime
from pathlib import Path

import pytest

from src.domain.signal import SourceType
from src.integrations.shapes import classify_structured_payload
from src.synthetic.generators.meeting_note import generate_meeting_note_payload
from src.synthetic.generators.ticket_plain import generate_ticket_payload
from src.synthetic.generators.ticket_pylon import generate_pylon_ticket_payload
from src.synthetic.orchestrator import load_scenario
from src.synthetic.scenario import AxesSpec, SignalSpec

_NOW = datetime(2026, 2, 1, 12, 0, 0, tzinfo=UTC)
_SCENARIO = "shapes-test"


def _spec(source_type: str) -> SignalSpec:
    return SignalSpec(
        source_type=source_type,
        account_slug="acme",
        count=1,
        axes=AxesSpec(),
    )


def _common_kwargs(source_type: str, seed: int, within: int) -> dict:
    return {
        "spec": _spec(source_type),
        "rng": random.Random(seed),
        "now": _NOW,
        "signal_index": within,
        "scenario_name": _SCENARIO,
        "account_name": "Acme Corp",
        "primary_domain": "acme.com",
        "signal_index_within_spec": within,
    }


class TestGeneratorOutputClassifies:
    """Every event type each generator can emit classifies to its own vendor."""

    _SEEDS = range(40)
    _POSITIONS = range(4)

    def test_plain_generator_output(self):
        types_seen = set()
        for seed in self._SEEDS:
            for within in self._POSITIONS:
                payload = generate_ticket_payload(**_common_kwargs("plain_ticket", seed, within))
                types_seen.add(payload["type"])
                assert classify_structured_payload(payload) == SourceType.PLAIN_TICKET
        assert types_seen == {"thread.created", "email.received", "email.sent"}

    def test_pylon_generator_output(self):
        types_seen = set()
        for seed in self._SEEDS:
            for within in self._POSITIONS:
                payload = generate_pylon_ticket_payload(
                    **_common_kwargs("pylon_ticket", seed, within)
                )
                types_seen.add(payload["data"]["type"])
                assert classify_structured_payload(payload) == SourceType.PYLON_TICKET
        assert types_seen == {"issue.created", "issue.message_added", "issue.status_changed"}

    def test_granola_generator_output(self):
        for seed in range(10):
            payload = generate_meeting_note_payload(**_common_kwargs("granola_note", seed, 0))
            assert classify_structured_payload(payload) == SourceType.GRANOLA_NOTE


_REPO_ROOT = Path(__file__).resolve().parents[2]
_SYNTHETIC_DIR = _REPO_ROOT / "fixtures" / "synthetic"
_SCENARIO_DIR = _REPO_ROOT / "fixtures" / "synthetic-scenarios"
_EXPECTED_BY_SPEC_TYPE = {
    "plain_ticket": SourceType.PLAIN_TICKET,
    "pylon_ticket": SourceType.PYLON_TICKET,
    "granola_note": SourceType.GRANOLA_NOTE,
}


def _expected_classifications() -> dict[Path, SourceType | None]:
    """Expected classification per committed signal file, derived from the scenario spec.

    Within an account directory, files are numbered in the order the scenario lists that
    account's signal specs, each spec contributing ``count`` consecutive files.
    """
    expected: dict[Path, SourceType | None] = {}
    for scenario_dir in sorted(p for p in _SYNTHETIC_DIR.iterdir() if p.is_dir()):
        scenario = load_scenario(_SCENARIO_DIR / f"{scenario_dir.name}.yaml")
        per_account: dict[str, list[SourceType | None]] = {}
        for spec in scenario.signals:
            per_account.setdefault(spec.account_slug, []).extend(
                [_EXPECTED_BY_SPEC_TYPE.get(spec.source_type)] * spec.count
            )
        for account_dir in sorted((scenario_dir / "signals").glob("*")):
            files = sorted(account_dir.glob("*.json"))
            sources = per_account[account_dir.name]
            assert len(files) == len(sources), f"{account_dir}: file count differs from spec"
            expected.update(zip(files, sources, strict=True))
    return expected


_EXPECTED = _expected_classifications()


class TestCommittedFixtures:
    @pytest.mark.parametrize(
        "path",
        sorted(_EXPECTED),
        ids=lambda p: f"{p.parent.parent.parent.name}/{p.parent.name}/{p.name}",
    )
    def test_committed_signal_file_classification(self, path):
        payload = json.loads(path.read_text())
        assert classify_structured_payload(payload) == _EXPECTED[path]


class TestNonStructuredPayloads:
    def test_email_shaped_returns_none(self):
        assert classify_structured_payload({"from_email": "a@b.com", "subject": "hi"}) is None

    def test_product_shaped_returns_none(self):
        assert classify_structured_payload({"event_name": "login", "account_slug": "acme"}) is None

    def test_empty_dict_returns_none(self):
        assert classify_structured_payload({}) is None

    def test_email_with_plain_like_keys_returns_none(self):
        payload = {"type": "thread.created", "workspaceId": "w", "from_email": "a@b.com"}
        assert classify_structured_payload(payload) is None

    def test_product_with_plain_like_keys_returns_none(self):
        payload = {"type": "thread.created", "workspaceId": "w", "event_name": "login"}
        assert classify_structured_payload(payload) is None

    def test_plain_like_without_workspace_id_returns_none(self):
        assert classify_structured_payload({"type": "thread.created", "id": "evt_1"}) is None


class TestMalformedFieldTypes:
    @pytest.mark.parametrize("bad_id", [None, 123, ["not_x"], {"a": 1}])
    def test_non_string_id_does_not_crash(self, bad_id):
        assert classify_structured_payload({"id": bad_id}) is None

    @pytest.mark.parametrize("bad_data", [None, "x", 5, ["type"]])
    def test_non_dict_data_does_not_crash(self, bad_data):
        assert classify_structured_payload({"data": bad_data}) is None

    def test_pylon_data_with_non_string_type_returns_none(self):
        assert classify_structured_payload({"data": {"type": 7}}) is None

    def test_plain_like_with_non_string_type_returns_none(self):
        assert classify_structured_payload({"type": 7, "workspaceId": "w"}) is None


class TestAmbiguousPayloads:
    def test_plain_and_pylon_shapes_raise(self):
        payload = {"type": "thread.created", "workspaceId": "w", "data": {"type": "issue.created"}}
        with pytest.raises(ValueError, match="Ambiguous"):
            classify_structured_payload(payload)

    def test_granola_and_pylon_shapes_raise(self):
        payload = {"id": "not_abc", "data": {"type": "issue.created"}}
        with pytest.raises(ValueError, match="Ambiguous"):
            classify_structured_payload(payload)

    def test_granola_and_plain_shapes_raise(self):
        payload = {"id": "not_abc", "type": "thread.created", "workspaceId": "w"}
        with pytest.raises(ValueError, match="Ambiguous"):
            classify_structured_payload(payload)

    def test_error_names_the_matching_sources(self):
        payload = {"id": "not_abc", "data": {"type": "issue.created"}}
        with pytest.raises(ValueError) as exc:
            classify_structured_payload(payload)
        assert SourceType.GRANOLA_NOTE.value in str(exc.value)
        assert SourceType.PYLON_TICKET.value in str(exc.value)

    @pytest.mark.parametrize(
        ("payload", "expected"),
        [
            (
                {"type": "thread.created", "workspaceId": "w", "data": {"type": "issue.created"}},
                {SourceType.PLAIN_TICKET, SourceType.PYLON_TICKET},
            ),
            (
                {"id": "not_abc", "type": "thread.created", "workspaceId": "w"},
                {SourceType.GRANOLA_NOTE, SourceType.PLAIN_TICKET},
            ),
        ],
    )
    def test_error_names_sources_for_every_overlapping_pair(self, payload, expected):
        with pytest.raises(ValueError) as exc:
            classify_structured_payload(payload)
        for source in expected:
            assert source.value in str(exc.value)

    def test_three_way_overlap_names_all_sources(self):
        payload = {
            "id": "not_abc",
            "type": "thread.created",
            "workspaceId": "w",
            "data": {"type": "issue.created"},
        }
        with pytest.raises(ValueError) as exc:
            classify_structured_payload(payload)
        for source in (SourceType.GRANOLA_NOTE, SourceType.PYLON_TICKET, SourceType.PLAIN_TICKET):
            assert source.value in str(exc.value)


class TestMinimalEnvelopes:
    """Hand-written envelopes, independent of the generators."""

    def test_granola_minimal(self):
        assert classify_structured_payload({"id": "not_abc"}) == SourceType.GRANOLA_NOTE

    def test_pylon_minimal(self):
        payload = {"data": {"type": "issue.created"}}
        assert classify_structured_payload(payload) == SourceType.PYLON_TICKET

    def test_plain_minimal(self):
        payload = {"type": "thread.created", "workspaceId": "w"}
        assert classify_structured_payload(payload) == SourceType.PLAIN_TICKET

    @pytest.mark.parametrize("bad_id", ["", "not", "note_1", "NOT_abc", "xnot_abc"])
    def test_granola_id_prefix_is_exactly_not_underscore(self, bad_id):
        assert classify_structured_payload({"id": bad_id}) is None
