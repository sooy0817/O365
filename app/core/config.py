import os
from dotenv import load_dotenv

load_dotenv()

CLIENT_ID = os.getenv("CLIENT_ID")
AUTHORITY = "https://login.microsoftonline.com/common"
SCOPES = ["User.Read", "Calendars.ReadWrite", "Tasks.ReadWrite", "Mail.ReadWrite"]
CACHE_FILE = "token_cache.bin"
