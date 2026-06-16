"""Todo operations using Microsoft Graph API"""

import requests
from app.core.graph_auth import get_access_token


def get_headers():
    token = get_access_token()
    return {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
    }
