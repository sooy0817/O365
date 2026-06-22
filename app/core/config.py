import os
from dotenv import load_dotenv

load_dotenv()

CLIENT_ID = os.getenv("CLIENT_ID")
AUTHORITY = "https://login.microsoftonline.com/common"
SCOPES = [
    "User.Read",
    "Calendars.ReadWrite",
    "Calendars.ReadWrite.Shared",
    "Mail.ReadWrite",
    "Mail.Send",
    "Tasks.ReadWrite",
    "Team.ReadBasic.All",
    "Sites.Read.All",
    "Sites.ReadWrite.All",
]
CACHE_FILE = "token_cache.bin"
