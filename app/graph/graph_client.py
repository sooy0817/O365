import requests
from urllib.parse import quote
from app.core.graph_auth import GraphAuth


class GraphClient:
    def __init__(self):
        self.base_url = "https://graph.microsoft.com/v1.0"
        self.auth = GraphAuth()

    def _headers(self):
        token = self.auth.get_access_token()
        return {
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
        }

    def get(self, path: str, params: dict | None = None):
        return requests.get(
            f"{self.base_url}{path}",
            headers=self._headers(),
            params=params,
        )

    def post(self, path: str, json: dict):
        return requests.post(
            f"{self.base_url}{path}",
            headers=self._headers(),
            json=json,
        )

    def patch(self, path: str, json: dict):
        return requests.patch(
            f"{self.base_url}{path}",
            headers=self._headers(),
            json=json,
        )

    def delete(self, path: str):
        return requests.delete(
            f"{self.base_url}{path}",
            headers=self._headers(),
        )

    @staticmethod
    def encode_id(value: str):
        return quote(value, safe="")