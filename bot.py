
import os
from aiogram import Bot, Dispatcher
from aiogram.filters import CommandStart
from aiogram.types import Message

TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")

dp = Dispatcher()

@dp.message(CommandStart())
async def start(message: Message):
    await message.answer(
        "Welcome to MMO – Maldives Meteorological Organization.\n\n"
        "We provide access to weather alerts from the "
        "Maldives Meteorological Service (MMS).\n\n"
        "This service is an information platform, not an "
        "official emergency warning authority."
    )

async def run_bot():
    if not TOKEN:
        raise RuntimeError("TELEGRAM_BOT_TOKEN is not configured")

    bot = Bot(token=TOKEN)

    try:
        await dp.start_polling(bot)
    finally:
        await bot.session.close()
        
        if __name__ == "__main__":
    import asyncio
    asyncio.run(run_bot())
