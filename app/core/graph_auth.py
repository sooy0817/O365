import os
import msal
from dotenv import load_dotenv

load_dotenv()


class GraphAuth:
    def __init__(self):
        self.client_id = os.getenv("CLIENT_ID")
        self.authority = "https://login.microsoftonline.com/common"
        self.scopes = ["User.Read", "Calendars.ReadWrite"]
        self.cache_file = "token_cache.bin"

        if not self.client_id:
            raise RuntimeError("CLIENT_ID가 .env에서 읽히지 않음")

    def _load_cache(self):
        cache = msal.SerializableTokenCache()

        if os.path.exists(self.cache_file):
            with open(self.cache_file, "r") as f:
                cache.deserialize(f.read())

        return cache

    def _save_cache(self, cache):
        if cache.has_state_changed:
            with open(self.cache_file, "w") as f:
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
                self.scopes,
                account=accounts[0],
            )

        if not result:
            result = app.acquire_token_interactive(
                scopes=self.scopes,
                redirect_uri="http://localhost",
            )

        self._save_cache(cache)

        if "access_token" not in result:
            raise RuntimeError(result)

        return result["access_token"]