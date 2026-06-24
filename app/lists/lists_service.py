import requests


GRAPH_BASE_URL = "https://graph.microsoft.com/v1.0"


class ListsService:
    def __init__(self, access_token: str):
        self.access_token = access_token

    def _headers(self):
        return {
            "Authorization": f"Bearer {self.access_token}",
            "Content-Type": "application/json",
        }

    def _get(self, path: str, params: dict | None = None):
        url = f"{GRAPH_BASE_URL}{path}"
        response = requests.get(
            url,
            headers=self._headers(),
            params=params,
            timeout=30,
        )

        if response.status_code >= 400:
            raise Exception(
                f"Graph API 오류: {response.status_code} / {response.text}"
            )

        return response.json()

    def get_joined_teams(self):
        data = self._get("/me/joinedTeams")
        return [
            {
                "id": item["id"],
                "display_name": item.get("displayName"),
                "description": item.get("description"),
            }
            for item in data.get("value", [])
        ]

    def find_team_by_name(self, team_name: str):
        teams = self.get_joined_teams()

        for team in teams:
            if team["display_name"] == team_name:
                return team

        for team in teams:
            if team_name.lower() in team["display_name"].lower():
                return team

        raise Exception(f"'{team_name}' 팀을 찾지 못했습니다.")

    def get_team_site(self, team_name: str):
        team = self.find_team_by_name(team_name)
        group_id = team["id"]

        site = self._get(f"/groups/{group_id}/sites/root")

        return {
            "team_id": group_id,
            "team_name": team["display_name"],
            "site_id": site["id"],
            "site_name": site.get("name"),
            "web_url": site.get("webUrl"),
        }

    def get_team_lists(self, team_name: str):
        site = self.get_team_site(team_name)
        site_id = site["site_id"]

        data = self._get(f"/sites/{site_id}/lists")

        lists = []
        for item in data.get("value", []):
            if item.get("list", {}).get("hidden"):
                continue

            lists.append(
                {
                    "id": item["id"],
                    "name": item.get("name"),
                    "display_name": item.get("displayName"),
                    "web_url": item.get("webUrl"),
                }
            )

        return {
            "team_name": site["team_name"],
            "site_id": site_id,
            "lists": lists,
        }

    def find_list_by_name(self, team_name: str, list_name: str):
        result = self.get_team_lists(team_name)

        # 사용자가 Teams/SharePoint UI에서 보는 표시 이름을 가장 먼저 찾는다.
        for list_item in result["lists"]:
            if list_item.get("display_name") == list_name:
                return result["site_id"], list_item

        # 표시 이름이 없을 때만 Graph 내부 이름을 사용한다.
        for list_item in result["lists"]:
            if list_item.get("name") == list_name:
                return result["site_id"], list_item

        for list_item in result["lists"]:
            display_name = list_item.get("display_name") or ""
            name = list_item.get("name") or ""

            if list_name.lower() in display_name.lower() or list_name.lower() in name.lower():
                return result["site_id"], list_item

        raise Exception(f"'{team_name}' 팀에서 '{list_name}' 목록을 찾지 못했습니다.")

    def get_list_items(self, team_name: str, list_name: str, top: int = 20):
        site_id, list_info = self.find_list_by_name(team_name, list_name)
        list_id = list_info["id"]

        data = self._get(
            f"/sites/{site_id}/lists/{list_id}/items",
            params={
                "$expand": "fields",
                "$top": top,
            },
        )

        items = []
        for item in data.get("value", []):
            fields = item.get("fields", {})
            fields.pop("@odata.etag", None)

            items.append(
                {
                    "id": item["id"],
                    "fields": fields,
                }
            )

        return {
            "team_name": team_name,
            "list_name": list_info.get("display_name") or list_info.get("name"),
            "site_id": site_id,
            "list_id": list_id,
            "items": items,
        }

    def get_site_by_path(self, hostname: str, site_path: str):
        """
        예:
        hostname = "iam1004.sharepoint.com"
        site_path = "/sites/AI"
        """
        return self._get(f"/sites/{hostname}:{site_path}")

    def get_site_lists_by_path(self, hostname: str, site_path: str):
        site = self.get_site_by_path(hostname, site_path)
        site_id = site["id"]

        data = self._get(f"/sites/{site_id}/lists")

        lists = []
        for item in data.get("value", []):
            if item.get("list", {}).get("hidden"):
                continue

            lists.append(
                {
                    "id": item["id"],
                    "name": item.get("name"),
                    "display_name": item.get("displayName"),
                    "web_url": item.get("webUrl"),
                }
            )

        return {
            "site_id": site_id,
            "site_name": site.get("name"),
            "web_url": site.get("webUrl"),
            "lists": lists,
        }

    def find_list_by_site_path(self, hostname: str, site_path: str, list_name: str):
        result = self.get_site_lists_by_path(hostname, site_path)

        # 동일 문자열이 기존 List의 내부 이름과 새 List의 표시 이름에 동시에
        # 존재할 수 있으므로 표시 이름 정확 일치를 우선한다.
        for list_item in result["lists"]:
            if list_item.get("display_name") == list_name:
                return result["site_id"], list_item

        for list_item in result["lists"]:
            if list_item.get("name") == list_name:
                return result["site_id"], list_item

        for list_item in result["lists"]:
            display_name = list_item.get("display_name") or ""
            name = list_item.get("name") or ""

            if list_name.lower() in display_name.lower() or list_name.lower() in name.lower():
                return result["site_id"], list_item

        raise Exception(f"'{site_path}' 사이트에서 '{list_name}' 목록을 찾지 못했습니다.")

    def get_list_items_by_site_path(
        self,
        hostname: str,
        site_path: str,
        list_name: str,
        top: int = 100,
    ):
        site_id, list_info = self.find_list_by_site_path(
            hostname=hostname,
            site_path=site_path,
            list_name=list_name,
        )
        list_id = list_info["id"]

        data = self._get(
            f"/sites/{site_id}/lists/{list_id}/items",
            params={
                "$expand": "fields",
                "$top": top,
            },
        )

        items = []
        for item in data.get("value", []):
            fields = item.get("fields", {})
            fields.pop("@odata.etag", None)

            items.append(
                {
                    "id": item["id"],
                    "fields": fields,
                }
            )

        return {
            "site_id": site_id,
            "list_id": list_id,
            "site_path": site_path,
            "list_name": list_info.get("display_name") or list_info.get("name"),
            "items": items,
        }

    def get_list_columns_by_site_path(
        self,
        hostname: str,
        site_path: str,
        list_name: str,
    ):
        site_id, list_info = self.find_list_by_site_path(
            hostname=hostname,
            site_path=site_path,
            list_name=list_name,
        )
        list_id = list_info["id"]

        data = self._get(f"/sites/{site_id}/lists/{list_id}/columns")

        columns = []
        for col in data.get("value", []):
            if col.get("hidden"):
                continue

            name = col.get("name")
            display_name = col.get("displayName")

            if name and display_name:
                columns.append({
                    "name": name,
                    "display_name": display_name,
                })

        return {
            "site_id": site_id,
            "list_id": list_id,
            "list_name": list_info.get("display_name") or list_info.get("name"),
            "columns": columns,
        }
