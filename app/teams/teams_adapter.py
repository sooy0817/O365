import os

from botbuilder.core import BotFrameworkAdapter, BotFrameworkAdapterSettings


BOT_APP_ID = os.getenv("BOT_APP_ID")
BOT_APP_PASSWORD = os.getenv("BOT_APP_PASSWORD")

adapter_settings = BotFrameworkAdapterSettings(BOT_APP_ID, BOT_APP_PASSWORD)
adapter = BotFrameworkAdapter(adapter_settings)
