"""Execution results, not the optimistic first draft, determine the reply."""
import asyncio
from unittest.mock import AsyncMock

import chief_of_staff as chief


def test_failed_email_report_replaces_optimistic_draft(monkeypatch):
    """A failed action's reply is the receipts' own report. Until 2026-11-30 the model was asked for a
    rewrite first and the report then replaced it (chief_truth._finalize_reply), so the rewrite was never
    said; it is no longer asked for (test_chief_no_wasted_rewrite)."""
    rewrite = AsyncMock(return_value='The email could not be sent. Nothing was sent.')
    monkeypatch.setattr(chief, '_call_claude', rewrite)
    taken = [{'type': 'draft_and_send', 'result': 'Failed: provider unavailable',
              'failed': True, 'label': 'Email failed'}]
    result = asyncio.run(chief._compose_post_action_reply(
        None, 'Send Ada the email', "I've sent the email to Ada.", taken, 'fixture'))
    assert result == chief._deterministic_fallback_reply(taken)
    assert "didn't go through" in result and 'provider unavailable' in result
    assert "I've sent the email" not in result
    rewrite.assert_not_awaited()


def test_action_only_correction_cannot_restore_false_success(monkeypatch):
    monkeypatch.setattr(chief, '_call_claude', AsyncMock(
        return_value='[ACTION:{"type":"send_sms"}]'))
    result = asyncio.run(chief._compose_post_action_reply(
        None, 'Send the message', 'Your message has been sent.',
        [{'type': 'send_sms', 'failed': True, 'result': 'Failed: offline',
          'label': 'Message failed'}], 'fixture'))
    assert result != 'Your message has been sent.'
    assert '[ACTION:' not in result
