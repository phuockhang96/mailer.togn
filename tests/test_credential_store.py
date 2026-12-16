from bulk_mailer.credential_store import InMemoryCredentialStore


class TestInMemoryCredentialStore:
    def test_stores_retrieves_and_deletes_password(self) -> None:
        store = InMemoryCredentialStore()

        assert store.get_password("acc-1") is None
        store.set_password("acc-1", "app-pass-1234")
        assert store.get_password("acc-1") == "app-pass-1234"
        assert store.has_password("acc-1") is True

        store.delete_password("acc-1")
        assert store.get_password("acc-1") is None
        assert store.has_password("acc-1") is False

    def test_deleting_missing_account_is_safe(self) -> None:
        store = InMemoryCredentialStore()
        store.delete_password("does-not-exist")
        assert store.has_password("does-not-exist") is False
