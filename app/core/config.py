import os
from dotenv import load_dotenv

load_dotenv()

CLIENT_ID = os.getenv("CLIENT_ID")
AUTHORITY = "https://login.microsoftonline.com/common"
SCOPES = [
    "User.Read",
    "Calendars.ReadWrite",
    "Calendars.ReadWrite.Shared",
    "Mail.Read",
    "Mail.Send",
    "Tasks.ReadWrite",
    "Tasks.ReadWrite.Shared",
]
CACHE_FILE = "token_cache.bin"
