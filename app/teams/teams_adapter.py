import os

from botbuilder.core import BotFrameworkAdapter, BotFrameworkAdapterSettings
from dotenv import load_dotenv
load_dotenv()

BOT_APP_ID = os.getenv("BOT_APP_ID")
BOT_APP_PASSWORD = os.getenv("BOT_APP_PASSWORD")
print("BOT_APP_ID =", BOT_APP_ID)
print("BOT_APP_PASSWORD =", BOT_APP_PASSWORD[:5] if BOT_APP_PASSWORD else None)
adapter_settings = BotFrameworkAdapterSettings(
    BOT_APP_ID,
    BOT_APP_PASSWORD,
)
adapter = BotFrameworkAdapter(adapter_settings)


settings = BotFrameworkAdapterSettings(
    app_id=BOT_APP_ID,
    app_password=BOT_APP_PASSWORD,
)

print(settings.app_id)
print(settings.app_password[:5])