
import os
import asyncio
import sqlite3
import logging

from aiogram import Bot, Dispatcher, F
from aiogram.filters import CommandStart, Command
from aiogram.types import (
    Message, CallbackQuery, LabeledPrice,
    PreCheckoutQuery, InlineKeyboardMarkup,
    InlineKeyboardButton, FSInputFile
)

logging.basicConfig(level=logging.INFO)

TOKEN = os.getenv("BOT_TOKEN")
ADMIN_ID = int(os.getenv("ADMIN_ID", "0"))
PRICE = 99
PRODUCT = "prompt_pack_v1"
PDF = "products/prompts.pdf"

if not TOKEN:
    raise RuntimeError("BOT_TOKEN is missing")

bot = Bot(TOKEN)
dp = Dispatcher()

os.makedirs("data", exist_ok=True)


def init_db():
    with sqlite3.connect("data/shop.db") as db:
        db.execute("""
        CREATE TABLE IF NOT EXISTS orders (
            charge_id TEXT PRIMARY KEY,
            user_id INTEGER,
            amount INTEGER,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
        """)


def keyboard():
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(
            text=f"Купить за ⭐ {PRICE}",
            callback_data="buy"
        )]
    ])


@dp.message(CommandStart())
async def start(message: Message):
    await message.answer(
        "🛍 Добро пожаловать в ProfitlitBox!\n\n"
        "📘 Набор промптов для нейросетей\n"
        f"Цена: ⭐ {PRICE}\n\n"
        "После оплаты PDF придёт автоматически.",
        reply_markup=keyboard()
    )


@dp.message(Command("catalog"))
async def catalog(message: Message):
    await start(message)


@dp.callback_query(F.data == "buy")
async def buy(callback: CallbackQuery):
    await callback.answer()

    await bot.send_invoice(
        chat_id=callback.from_user.id,
        title="Набор промптов",
        description="Цифровой PDF для работы с нейросетями",
        payload=PRODUCT,
        provider_token="",
        currency="XTR",
        prices=[
            LabeledPrice(label="Набор промптов", amount=PRICE)
        ]
    )


@dp.pre_checkout_query()
async def checkout(query: PreCheckoutQuery):
    if query.invoice_payload != PRODUCT:
        await query.answer(
            ok=False,
            error_message="Неизвестный товар"
        )
        return

    if query.currency != "XTR" or query.total_amount != PRICE:
        await query.answer(
            ok=False,
            error_message="Неверная сумма"
        )
        return

    await query.answer(ok=True)


@dp.message(F.successful_payment)
async def payment(message: Message):
    p = message.successful_payment

    if p.invoice_payload != PRODUCT or p.currency != "XTR" or p.total_amount != PRICE:
        await message.answer("Платёж требует проверки поддержки.")
        return

    charge_id = p.telegram_payment_charge_id

    with sqlite3.connect("data/shop.db") as db:
        cursor = db.execute(
            "INSERT OR IGNORE INTO orders "
            "(charge_id, user_id, amount) VALUES (?, ?, ?)",
            (charge_id, message.from_user.id, p.total_amount)
        )
        is_new = cursor.rowcount == 1

    if not is_new:
        await message.answer("Этот заказ уже обработан.")
        return

    if os.path.isfile(PDF):
        await message.answer_document(
            FSInputFile(PDF),
            caption="✅ Спасибо за покупку! Ваш товар."
        )
    else:
        await message.answer(
            "Оплата получена, но PDF пока не загружен. "
            "Обратитесь в поддержку."
        )

        if ADMIN_ID:
            await bot.send_message(
                ADMIN_ID,
                f"Нет PDF! Заказ от пользователя {message.from_user.id}"
            )


@dp.message(Command("terms"))
async def terms(message: Message):
    await message.answer(
        "Условия: цифровой товар выдаётся после успешной оплаты. "
        "Поддержка по вопросам покупки доступна через /paysupport."
    )


@dp.message(Command("paysupport"))
async def paysupport(message: Message):
    await message.answer(
        "По вопросам оплаты обратитесь к владельцу магазина."
    )


@dp.message(Command("stats"))
async def stats(message: Message):
    if not ADMIN_ID or message.from_user.id != ADMIN_ID:
        return

    with sqlite3.connect("data/shop.db") as db:
        count, total = db.execute(
            "SELECT COUNT(*), COALESCE(SUM(amount), 0) FROM orders"
        ).fetchone()

    await message.answer(
        f"📊 Продажи: {count}\nПолучено: ⭐ {total}"
    )


from aiohttp import web


async def health(request):
    return web.Response(text="Bot is running")


@dp.message(Command("testpdf"))
async def test_pdf(message: Message):
    if not ADMIN_ID or message.from_user.id != ADMIN_ID:
        return

    if not os.path.isfile(PDF):
        await message.answer("PDF не найден")
        return

    await message.answer_document(
        FSInputFile(PDF),
        caption="Тестовая выдача товара"
    )


 async def main():
    init_db()

    app = web.Application()
    app.router.add_get("/", health)

    runner = web.AppRunner(app)
    await runner.setup()

    site = web.TCPSite(
        runner,
        "0.0.0.0",
        int(os.getenv("PORT", "10000"))
    )
    await site.start()

    try:
        await dp.start_polling(bot)
    finally:
        await runner.cleanup()


if __name__ == "__main__":
    asyncio.run(main())
