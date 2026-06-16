from fastapi import FastAPI
from app.calendar.calendar_router import router as calendar_router

app = FastAPI(
    title="O365 Calendar Assistant API",
    version="0.1.0",
    servers=[
        {
            "url": "https://5ba9-221-153-6-129.ngrok-free.app"
        }
    ],
)

app.include_router(calendar_router)


@app.get("/")
def health_check():
    return {"status": "ok"}