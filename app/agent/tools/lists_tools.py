from langchain.tools import tool

from app.agent.o365_response import build_tool_response
from app.lists.lists_service import ListsService


def create_lists_tools(access_token: str) -> dict[str, object]:
    lists_service = ListsService(access_token)

    @tool
    def get_joined_teams():
        """
        사용자가 속한 Microsoft Teams 팀 목록을 조회한다.
        """
        teams = lists_service.get_joined_teams()

        return build_tool_response(
            type_="teams_list",
            title="참여 중인 Teams 목록",
            data={
                "teams": teams,
            },
        )

    @tool
    def get_team_lists(team_name: str):
        """
        특정 Teams 팀에 연결된 Microsoft Lists/SharePoint 목록들을 조회한다.
        예: team_name='금융AI팀'
        """
        result = lists_service.get_team_lists(team_name)

        return build_tool_response(
            type_="team_lists",
            title=f"{team_name} Lists 목록",
            data=result,
        )

    @tool
    def get_site_lists_by_path(hostname: str, site_path: str):
        """
        특정 SharePoint site_path에 있는 Microsoft Lists 목록들을 조회한다.
        예: hostname='iam1004-my.sharepoint.com', site_path='/personal/user_name'
        """
        result = lists_service.get_site_lists_by_path(hostname=hostname, site_path=site_path)

        return build_tool_response(
            type_="site_lists",
            title="사이트 목록",
            data=result,
        )

    @tool
    def get_list_items(team_name: str, list_name: str, top: int = 20):
        """
        특정 Teams 팀의 Microsoft Lists 목록 항목들을 조회한다.
        예: team_name='금융AI팀', list_name='목록'
        """
        result = lists_service.get_list_items(
            team_name=team_name,
            list_name=list_name,
            top=top,
        )

        return build_tool_response(
            type_="list_items",
            title=f"{team_name} - {list_name} 항목",
            data=result,
        )

    return {
        "get_joined_teams": get_joined_teams,
        "get_team_lists": get_team_lists,
        "get_site_lists_by_path": get_site_lists_by_path,
        "get_list_items": get_list_items,
    }


def get_lists_tools(access_token: str) -> list[object]:
    tools = create_lists_tools(access_token)
    return [
        tools["get_joined_teams"],
        tools["get_team_lists"],
        tools["get_site_lists_by_path"],
        tools["get_list_items"],
    ]
