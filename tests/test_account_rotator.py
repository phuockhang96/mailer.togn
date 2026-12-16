import pytest

from bulk_mailer.account_rotator import AccountRotator
from bulk_mailer.models import MailAccount


def _make_account(acc_id: str, enabled: bool = True, max_per_run: int = 100) -> MailAccount:
    return MailAccount(
        id=acc_id,
        email=f"{acc_id}@gmail.com",
        display_name=acc_id,
        smtp_host="smtp.gmail.com",
        smtp_port=587,
        security="STARTTLS",
        enabled=enabled,
        max_per_run=max_per_run,
    )


class TestAccountRotator:
    def test_round_robin_rotates_evenly_across_enabled_accounts(self) -> None:
        accounts = [
            _make_account("a1", enabled=True),
            _make_account("a2", enabled=False),
            _make_account("a3", enabled=True),
        ]
        rotator = AccountRotator(accounts)

        picked = [rotator.next_account().id for _ in range(4)]

        assert picked == ["a1", "a3", "a1", "a3"]

    def test_respects_max_per_run_quota_and_skips_exhausted_accounts(self) -> None:
        accounts = [
            _make_account("a1", max_per_run=1),
            _make_account("a2", max_per_run=2),
        ]
        rotator = AccountRotator(accounts)

        first = rotator.next_account()
        rotator.record_sent(first.id)
        second = rotator.next_account()
        rotator.record_sent(second.id)
        third = rotator.next_account()
        rotator.record_sent(third.id)

        assert [first.id, second.id, third.id] == ["a1", "a2", "a2"]
        assert rotator.next_account() is None

    def test_single_account_mode_always_returns_selected_account(self) -> None:
        accounts = [_make_account("a1"), _make_account("a2")]
        rotator = AccountRotator(accounts, selected_account_id="a2")

        assert rotator.next_account().id == "a2"
        assert rotator.next_account().id == "a2"

    def test_raises_when_no_enabled_accounts_available(self) -> None:
        with pytest.raises(ValueError, match="tài khoản"):
            AccountRotator([_make_account("a1", enabled=False)])

    def test_mark_disabled_for_run_removes_failing_account_from_rotation(self) -> None:
        accounts = [_make_account("a1"), _make_account("a2")]
        rotator = AccountRotator(accounts)

        first = rotator.next_account()
        rotator.mark_unavailable(first.id)

        assert rotator.next_account().id == "a2"
        assert rotator.next_account().id == "a2"
