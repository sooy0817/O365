import os
import msal
from dotenv import load_dotenv

load_dotenv()


class GraphAuth:
    def __init__(self):
        self.client_id = os.getenv("CLIENT_ID")
        self.authority = "https://login.microsoftonline.com/common"

        self.scopes = [
            "User.Read",
            "Calendars.ReadWrite",
            "Calendars.ReadWrite.Shared",
            "Mail.Read",
            "Mail.Send",
            "Tasks.ReadWrite",
            "Tasks.ReadWrite.Shared",
            "Team.ReadBasic.All",
            "Sites.Read.All",
            "Sites.ReadWrite.All",
        ]

        self.cache_file = "token_cache.bin"

        if not self.client_id:
            raise RuntimeError("CLIENT_ID가 .env에서 읽히지 않음")

    def _load_cache(self):
        cache = msal.SerializableTokenCache()

        if os.path.exists(self.cache_file):
            with open(self.cache_file, "r", encoding="utf-8") as f:
                cache.deserialize(f.read())

        return cache

    def _save_cache(self, cache):
        if cache.has_state_changed:
            with open(self.cache_file, "w", encoding="utf-8") as f:
                f.write(cache.serialize())

    def get_access_token(self):
        cache = self._load_cache()

        app = msal.PublicClientApplication(
            client_id=self.client_id,
            authority=self.authority,
            token_cache=cache,
        )

        accounts = app.get_accounts()
        result = None

        if accounts:
            result = app.acquire_token_silent(
                scopes=self.scopes,
                account=accounts[0],
            )

        if not result:
            result = app.acquire_token_interactive(
                scopes=self.scopes,
                port=8400,
            )

        self._save_cache(cache)

        if not result or "access_token" not in result:
            raise RuntimeError(f"토큰 발급 실패: {result}")

        return result["access_token"]