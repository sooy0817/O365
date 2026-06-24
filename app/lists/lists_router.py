from fastapi import APIRouter, Header, HTTPException

from app.auth.ms_graph_token_service import acquire_access_token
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

@router.get("/sites/columns")
def get_site_list_columns(
    hostname: str,
    site_path: str,
    list_name: str,
    link_code: str,
):
    access_token, error = acquire_access_token(link_code=link_code)

    if error:
        return error

    service = ListsService(access_token)

    return service.get_list_columns_by_site_path(
        hostname=hostname,
        site_path=site_path,
        list_name=list_name,
    )


@router.get("/sites/lists")
def get_site_lists(
    hostname: str,
    site_path: str,
    link_code: str,
):
    access_token, error = acquire_access_token(link_code=link_code)

    if error:
        return error

    service = ListsService(access_token)

    return service.get_site_lists_by_path(
        hostname=hostname,
        site_path=site_path,
    )


@router.get("/sites/items")
def get_site_list_items(
    hostname: str,
    site_path: str,
    list_name: str,
    link_code: str,
    top: int = 100,
):
    access_token, error = acquire_access_token(link_code=link_code)

    if error:
        return error

    service = ListsService(access_token)

    return service.get_list_items_by_site_path(
        hostname=hostname,
        site_path=site_path,
        list_name=list_name,
        top=top,
    )
