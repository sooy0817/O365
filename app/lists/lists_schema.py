from pydantic import BaseModel
from typing import Any


class TeamInfo(BaseModel):
    id: str
    display_name: str
    description: str | None = None


class SharePointListInfo(BaseModel):
    id: str
    name: str
    display_name: str | None = None
    web_url: str | None = None


class ListItemInfo(BaseModel):
    id: str
    fields: dict[str, Any]


class TeamListsResponse(BaseModel):
    team_name: str
    site_id: str
    lists: list[SharePointListInfo]


class ListItemsResponse(BaseModel):
    team_name: str
    list_name: str
    site_id: str
    list_id: str
    items: list[ListItemInfo]