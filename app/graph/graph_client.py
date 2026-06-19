import requests
from urllib.parse import quote
from app.core.graph_auth import GraphAuth


class GraphClient:
    def __init__(self, access_token: str | None = None):
        self.base_url = "https://graph.microsoft.com/v1.0"
        self.access_token = access_token
        self.auth = None if access_token else GraphAuth()

    def _headers(self):
        token = self.access_token or self.auth.get_access_token()
        return {
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
        }

    def get(self, path: str, params: dict | None = None):
        return requests.get(
            f"{self.base_url}{path}",
            headers=self._headers(),
            params=params,
            timeout=30,
        )

    def post(self, path: str, json: dict | None = None):
        return requests.post(
            f"{self.base_url}{path}",
            headers=self._headers(),
            json=json,
            timeout=30,
        )

    def patch(self, path: str, json: dict):
        return requests.patch(
            f"{self.base_url}{path}",
            headers=self._headers(),
            json=json,
            timeout=30,
        )

    def delete(self, path: str):
        return requests.delete(
            f"{self.base_url}{path}",
            headers=self._headers(),
            timeout=30,
        )

    @staticmethod
    def encode_id(value: str):
        return quote(value, safe="")
