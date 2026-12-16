"""Multi-account rotation and per-run quota tracking."""

from __future__ import annotations

from collections.abc import Sequence

from bulk_mailer.models import MailAccount


class AccountRotator:
    """Selects sender accounts via round-robin or single-account mode with quota caps."""

    def __init__(
        self,
        accounts: Sequence[MailAccount],
        selected_account_id: str = "",
    ) -> None:
        if selected_account_id:
            pool = [acc for acc in accounts if acc.id == selected_account_id and acc.enabled]
            if not pool:
                raise ValueError("Không tìm thấy tài khoản gửi đã chọn hoặc tài khoản đang tắt.")
        else:
            pool = [acc for acc in accounts if acc.enabled]
            if not pool:
                raise ValueError("Cần bật ít nhất 1 tài khoản email để gửi hàng loạt.")

        self._accounts: tuple[MailAccount, ...] = tuple(pool)
        self._sent_counts: dict[str, int] = {acc.id: 0 for acc in self._accounts}
        self._unavailable: set[str] = set()
        self._cursor: int = 0

    def next_account(self) -> MailAccount | None:
        """Return next available account within quota, or None if all exhausted."""
        total = len(self._accounts)
        for offset in range(total):
            idx = (self._cursor + offset) % total
            candidate = self._accounts[idx]
            if candidate.id in self._unavailable:
                continue
            if self._sent_counts[candidate.id] >= candidate.max_per_run:
                continue
            self._cursor = (idx + 1) % total
            return candidate
        return None

    def record_sent(self, account_id: str) -> None:
        """Increment sent counter for an account."""
        if account_id in self._sent_counts:
            self._sent_counts[account_id] += 1

    def mark_unavailable(self, account_id: str) -> None:
        """Remove a failing account from rotation for the remainder of the run."""
        self._unavailable.add(account_id)

    def sent_count(self, account_id: str) -> int:
        """Return how many emails an account has sent in the current run."""
        return self._sent_counts.get(account_id, 0)
