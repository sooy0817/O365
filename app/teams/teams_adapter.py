import os

from botbuilder.core import BotFrameworkAdapter, BotFrameworkAdapterSettings
from dotenv import load_dotenv
load_dotenv()

BOT_APP_ID = os.getenv("BOT_APP_ID")
BOT_APP_PASSWORD = os.getenv("BOT_APP_PASSWORD")
BOT_APP_TENANT_ID = os.getenv("BOT_APP_TENANT_ID")

adapter_settings = BotFrameworkAdapterSettings(
    BOT_APP_ID,
    BOT_APP_PASSWORD,
    BOT_APP_TENANT_ID,
)
adapter = BotFrameworkAdapter(adapter_settings)
