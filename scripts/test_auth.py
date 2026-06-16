"""Test authentication with Microsoft Graph API"""

from datetime import datetime, timedelta
import sys
sys.path.insert(0, '.')

from app.core.graph_auth import get_access_token
import requests


def test_auth():
    """Test basic authentication and user info retrieval"""
    try:
        token = get_access_token()
        print("✓ 인증 성공")
        
        headers = {
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
        }
        
        # Get user info
        res = requests.get(
            "https://graph.microsoft.com/v1.0/me",
            headers=headers
        )
        
        if res.status_code == 200:
            user = res.json()
            print(f"✓ 사용자: {user.get('displayName')} ({user.get('mail')})")
        else:
            print(f"✗ 사용자 정보 가져오기 실패: {res.status_code}")
            
    except Exception as e:
        print(f"✗ 인증 실패: {str(e)}")


if __name__ == "__main__":
    test_auth()
