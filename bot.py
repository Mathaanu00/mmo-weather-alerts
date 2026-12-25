
from aiogram import Dispatcher
from aiogram.filters import CommandStart
from aiogram.types import Message

# Telegram bot dispatcher
dp = Dispatcher()


@dp.message(CommandStart())
async def start(message: Message):
    await message.answer(
        "Welcome to MMO — Maldives Meteorological Organization!\n\n"
        "We provide access to weather alerts and information "
        "from the Maldives Meteorological Service (MMS).\n\n"
        "This is an information platform, not an official "
        "emergency warning authority.\n\n"
        "Official website: https://www.meteorology.gov.mv/\n"
        "Official MMO channel: https://t.me/maldivesweatheragent"
    )
