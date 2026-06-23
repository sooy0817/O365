from fastapi import APIRouter, Header, HTTPException
from app.lists.lists_service import ListsService


router = APIRouter(prefix="/lists", tags=["lists"])


def get_access_token_from_header(authorization: str | None):
    if not authorization:
        raise HTTPException(status_code=401, detail="Authorization 헤더가 없습니다.")

    if not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Bearer 토큰 형식이 아닙니다.")

    return authorization.replace("Bearer ", "")


@router.get("/teams")
def get_joined_teams(authorization: str | None = Header(default=None)):
    access_token = get_access_token_from_header(authorization)
    service = ListsService(access_token)
    return service.get_joined_teams()


@router.get("/teams/{team_name}")
def get_team_site(team_name: str, authorization: str | None = Header(default=None)):
    access_token = get_access_token_from_header(authorization)
    service = ListsService(access_token)
    return service.get_team_site(team_name)


@router.get("/teams/{team_name}/lists")
def get_team_lists(team_name: str, authorization: str | None = Header(default=None)):
    access_token = get_access_token_from_header(authorization)
    service = ListsService(access_token)
    return service.get_team_lists(team_name)


@router.get("/teams/{team_name}/lists/{list_name}/items")
def get_list_items(
    team_name: str,
    list_name: str,
    top: int = 20,
    authorization: str | None = Header(default=None),
):
    access_token = get_access_token_from_header(authorization)
    service = ListsService(access_token)
    return service.get_list_items(
        team_name=team_name,
        list_name=list_name,
        top=top,
    )