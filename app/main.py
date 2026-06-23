from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from app.calendar.calendar_router import router as calendar_router
from app.todo.todo_router import router as todo_router
from app.teams.teams_router import router as teams_router
from app.scheduler.teams_schedule_job import start_teams_scheduler
from app.auth.auth_router import router as auth_router
from app.lists.lists_router import router as lists_router
from app.tab.tab_router import router as tab_router
from app.sales.sales_router import router as sales_router


app = FastAPI(
    title="O365 Calendar Assistant API",
    version="0.1.0",
    servers=[
        {
            "url": "https://a958-222-233-103-197.ngrok-free.app"
        }
    ],
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def log_requests(request: Request, call_next):
    print(f"[REQUEST] {request.method} {request.url}")
    
    try:
        response = await call_next(request)
        print(f"[RESPONSE] Status: {response.status_code}")
        return response
    except Exception as exc:
        print(f"[ERROR] Unhandled exception: {type(exc).__name__}: {str(exc)}")
        import traceback
        print(f"[ERROR] Traceback: {traceback.format_exc()}")
        return JSONResponse(
            status_code=500,
            content={
                "success": False,
                "code": "UNHANDLED_ERROR",
                "message": str(exc),
                "error_type": type(exc).__name__,
            }
        )


@app.on_event("startup")
async def startup_event():
    start_teams_scheduler()


@app.get("/")
def health_check():
    return {"status": "ok"}

@app.get("/test")
def test_endpoint():
    """GPT Actions 테스트용 간단한 엔드포인트"""
    print("[TEST] Test endpoint called!")
    return {
        "message": "테스트 성공!",
        "status": "working",
        "timestamp": "2026-06-18"
    }

app.include_router(calendar_router)
app.include_router(todo_router)
app.include_router(teams_router)
app.include_router(auth_router)
app.include_router(lists_router)
app.include_router(tab_router)
app.include_router(sales_router)