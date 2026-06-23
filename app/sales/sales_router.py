from fastapi import APIRouter, HTTPException

from app.auth.ms_graph_token_service import acquire_access_token
from app.sales.sales_service import SalesService


router = APIRouter(prefix="/sales", tags=["sales"])


@router.get("/summary")
def get_sales_summary(
    hostname: str,
    site_path: str,
    list_name: str,
    link_code: str,
    top: int = 500,
):
    access_token, error = acquire_access_token(link_code=link_code)

    if error:
        return error

    try:
        service = SalesService(access_token)

        return service.get_sales_summary(
            hostname=hostname,
            site_path=site_path,
            list_name=list_name,
            top=top,
        )

    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/pipeline")
def get_sales_pipeline(
    hostname: str,
    site_path: str,
    list_name: str,
    link_code: str,
    top: int = 500,
):
    access_token, error = acquire_access_token(link_code=link_code)

    if error:
        return error

    try:
        service = SalesService(access_token)
        return service.get_sales_pipeline_by_stage(
            hostname=hostname,
            site_path=site_path,
            list_name=list_name,
            top=top,
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/recommendations")
def get_sales_recommendations(
    hostname: str,
    site_path: str,
    list_name: str,
    link_code: str,
    period: str = "this_month",
    top: int = 500,
):
    access_token, error = acquire_access_token(link_code=link_code)

    if error:
        return error

    try:
        service = SalesService(access_token)
        return service.get_sales_recommendations(
            hostname=hostname,
            site_path=site_path,
            list_name=list_name,
            period=period,
            top=top,
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/owners")
def get_owner_dashboard(
    hostname: str,
    site_path: str,
    list_name: str,
    link_code: str,
    top: int = 500,
):
    access_token, error = acquire_access_token(link_code=link_code)

    if error:
        return error

    try:
        service = SalesService(access_token)
        return service.get_owner_dashboard(
            hostname=hostname,
            site_path=site_path,
            list_name=list_name,
            top=top,
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
