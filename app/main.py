from fastapi import FastAPI
from app.calendar.calendar_router import router as calendar_router
from app.todo.todo_router import router as todo_router
from app.teams.teams_router import router as teams_router
from app.auth.auth_router import router as auth_router

app = FastAPI(
    title="O365 Calendar Assistant API",
    version="0.1.0",
    servers=[
        {
            "url": "https://e783-221-153-6-129.ngrok-free.app"
        }
    ],
)

app.include_router(calendar_router)
app.include_router(todo_router)
app.include_router(teams_router)
app.include_router(auth_router)

@app.get("/")
def health_check():
    return {"status": "ok"}