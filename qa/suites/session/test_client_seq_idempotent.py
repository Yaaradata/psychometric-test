"""AC-05: offline save, answers saved once and in order (client_seq). Server side of the queue;
the browser half is qa/e2e/browser/offline_queue.spec.ts (written after FE6)."""

from __future__ import annotations

import pytest

from harness import Harness


@pytest.mark.ac("AC-05")
def test_in_order_sequence_is_accepted(harness: Harness) -> None:
    token, _ = harness.start()
    for seq in (1, 2, 3):
        r = harness.cont(token, seq)
        assert r.status_code == 200 and not r.json().get("replayed")
    assert harness.row.last_seq == 3


@pytest.mark.ac("AC-05")
def test_replayed_request_changes_nothing_and_is_marked_replayed(harness: Harness) -> None:
    token, _ = harness.start()
    harness.cont(token, 1)
    before = harness.row
    r = harness.cont(token, 1)
    assert r.status_code == 200 and r.json()["replayed"] is True
    assert harness.row.last_seq == before.last_seq == 1


@pytest.mark.ac("AC-05")
def test_a_gap_is_refused_with_the_expected_number(harness: Harness) -> None:
    token, _ = harness.start()
    r = harness.cont(token, 3)
    assert r.status_code == 409
    assert r.json()["error"]["code"] == "SEQ_GAP"
    assert r.json()["error"]["details"] == {"expected_seq": 1}
    assert harness.row.last_seq == 0


@pytest.mark.ac("AC-05")
def test_queue_flushed_twice_after_reconnect_is_applied_once(harness: Harness) -> None:
    token, _ = harness.start()
    queue = [1, 2, 3, 1, 2, 3]  # the phone resends everything after a dropped connection
    results = [harness.cont(token, s) for s in queue]
    assert all(r.status_code == 200 for r in results)
    assert harness.row.last_seq == 3
    assert [r.json().get("replayed", False) for r in results] == [False] * 3 + [True] * 3


@pytest.mark.ac("AC-05")
def test_zero_and_negative_sequence_numbers_are_rejected(harness: Harness) -> None:
    token, _ = harness.start()
    for bad in (0, -1):
        assert harness.cont(token, bad).status_code == 422
