import os
import asyncio
import logging
import psycopg

from aiogram import Bot, Dispatcher, F
from aiogram.filters import CommandStart, Command
from aiogram.types import (
    Message, CallbackQuery, LabeledPrice,
    PreCheckoutQuery, InlineKeyboardMarkup,
    InlineKeyboardButton, FSInputFile
)
from aiohttp import web

logging.basicConfig(level=logging.INFO)

TOKEN = os.getenv("BOT_TOKEN")
ADMIN_ID = int(os.getenv("ADMIN_ID", "0"))
DB = os.getenv("DATABASE_URL")

PRICE = 99
PRODUCT = "prompt_pack_v1"
PDF = "products/prompts.pdf"
FREE_PDF = "products/profitbox_free.pdf"
BANNER = "products/FDC660D3-3DCE-417A-849A-466962474070.png"

if not TOKEN:
    raise RuntimeError("BOT_TOKEN is missing")

if not DB:
    raise RuntimeError("DATABASE_URL is missing")

bot = Bot(TOKEN)
dp = Dispatcher()


async def query(sql, params=(), fetch=None):
    async with await psycopg.AsyncConnection.connect(
        DB, sslmode="require", connect_timeout=10
    ) as db:
        cursor = await db.execute(sql, params)
        if fetch == "one":
            return await cursor.fetchone()
        if fetch == "all":
            return await cursor.fetchall()


async def init_db():
    await query("""
        CREATE TABLE IF NOT EXISTS orders (
            charge_id TEXT PRIMARY KEY,
            user_id BIGINT NOT NULL,
            amount INTEGER NOT NULL,
            created_at TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP,
            delivered INTEGER DEFAULT 0
        )
    """)

    await query("""
        CREATE TABLE IF NOT EXISTS analytics (
            id BIGSERIAL PRIMARY KEY,
            user_id BIGINT NOT NULL,
            event TEXT NOT NULL,
            created_at TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP
        )
    """)

    await query("ALTER TABLE orders ENABLE ROW LEVEL SECURITY")
    await query("ALTER TABLE analytics ENABLE ROW LEVEL SECURITY")

    logging.info("PostgreSQL connected successfully")


async def track(user_id, event):
    try:
        await query(
            "INSERT INTO analytics (user_id, event) VALUES (%s, %s)",
            (user_id, event)
        )
    except Exception:
        logging.exception("Analytics error")


def keys(*rows):
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text=text, callback_data=data)
                for text, data in row
            ]
            for row in rows
        ]
    )


HOME = keys(
    [("🛍 Каталог товаров", "catalog")],
    [("🔥 Популярные товары", "product")],
    [("💳 Как купить", "help"), ("💬 Поддержка", "support")],
    [("📦 Мои покупки", "orders")]
)

BACK = keys(
    [("⬅️ Главное меню", "home")]
)

CARD = keys(
    [(f"Купить за ⭐ {PRICE}", "buy")],
    [("⬅️ Назад в каталог", "catalog")]
)

WELCOME = (
    "⚡ <b>ProfitBox | AI Store</b>\n\n"
    "Твой магазин цифровых возможностей.\n\n"
    "🧠 Промпты для нейросетей\n\n"
    "Выбери нужный раздел:"
)

DESCRIPTION = (
    "📘 <b>Набор промптов для нейросетей</b>\n\n"
    "Готовые запросы для работы с искусственным интеллектом.\n\n"
    "📄 Формат: PDF\n"
    "🇷🇺 Язык: русский\n"
    f"💎 Цена: {PRICE} Stars\n\n"
    "После оплаты файл придёт в этот чат."
)

TERMS = (
    "Цифровой товар выдаётся после успешной оплаты. "
    "Поддержка по вопросам покупки: /paysupport."
)


async def show(chat_id, text, markup, banner=False):
    if banner and os.path.isfile(BANNER):
        await bot.send_photo(
            chat_id,
            FSInputFile(BANNER),
            caption=text,
            parse_mode="HTML",
            reply_markup=markup
        )
    else:
        await bot.send_message(
            chat_id,
            text,
            parse_mode="HTML",
            reply_markup=markup
        )


@dp.message(CommandStart())
async def start(message: Message):
    await track(message.from_user.id, "start")
    await show(message.chat.id, WELCOME, HOME, True)


async def show_catalog(chat_id):
    await show(
        chat_id,
        "🛍 <b>Каталог товаров</b>\n\nВыбери товар:",
        keys(
            [("🎁 Бесплатный набор", "free")],
            [(f"📘 Набор промптов · ⭐ {PRICE}", "product")],
            [("⬅️ Главное меню", "home")]
        )
    )


@dp.message(Command("catalog"))
async def catalog(message: Message):
    await show_catalog(message.chat.id)


@dp.callback_query(
    F.data.in_({
        "home", "catalog", "product",
        "help", "support", "orders"
    })
)
async def navigate(callback: CallbackQuery):
    await callback.answer()
    uid = callback.from_user.id

    if callback.data == "home":
        await show(uid, WELCOME, HOME, True)

    elif callback.data == "catalog":
        await show_catalog(uid)

    elif callback.data == "product":
        await track(uid, "product")
        await show(uid, DESCRIPTION, CARD, True)

    elif callback.data == "help":
        await show(
            uid,
            "💳 <b>Как купить</b>\n\n"
            "Открой каталог, выбери товар и оплати "
            "счёт в Telegram Stars. PDF придёт автоматически.\n\n"
            + TERMS,
            BACK
        )

    elif callback.data == "support":
        await support_info(uid)

    else:
        await purchases(uid)


@dp.callback_query(F.data == "free")
async def free_product(callback: CallbackQuery):
    await callback.answer()
    uid = callback.from_user.id

    await track(uid, "free")

    if not os.path.isfile(FREE_PDF):
        await bot.send_message(
            uid, "Бесплатный набор временно недоступен."
        )
        return

    await bot.send_document(
        uid,
        FSInputFile(FREE_PDF),
        caption=(
            "🎁 Твой бесплатный набор готов!\n\n"
            "Понравились промпты?\n"
            f"Полная коллекция доступна за {PRICE} Stars."
        ),
        reply_markup=keys(
            [(f"⭐ Полная версия — {PRICE} Stars", "product")],
            [("⬅️ Назад в каталог", "catalog")]
        )
    )


@dp.callback_query(F.data == "buy")
async def buy(callback: CallbackQuery):
    await callback.answer()
    uid = callback.from_user.id

    await track(uid, "buy")

    if not os.path.isfile(PDF):
        await bot.send_message(uid, "Товар временно недоступен.")
        return

    await bot.send_invoice(
        chat_id=uid,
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
async def checkout(checkout_query: PreCheckoutQuery):
    if (
        checkout_query.invoice_payload != PRODUCT
        or checkout_query.currency != "XTR"
        or checkout_query.total_amount != PRICE
    ):
        await checkout_query.answer(
            ok=False,
            error_message="Неверный товар или сумма"
        )
        return

    if not os.path.isfile(PDF):
        await checkout_query.answer(
            ok=False,
            error_message="Товар временно недоступен"
        )
        return

    try:
        await asyncio.wait_for(
            query("SELECT 1", fetch="one"),
            timeout=5
        )
    except Exception:
        await checkout_query.answer(
            ok=False,
            error_message="Магазин временно недоступен"
        )
        return

    await checkout_query.answer(ok=True)


async def deliver(uid, charge_id):
    try:
        await bot.send_document(
            uid,
            FSInputFile(PDF),
            caption="✅ Спасибо за покупку! Ваш товар."
        )

        await query(
            "UPDATE orders SET delivered=1 "
            "WHERE charge_id=%s AND user_id=%s",
            (charge_id, uid)
        )

    except Exception:
        logging.exception("Delivery failed")
        await bot.send_message(
            uid,
            "Возникла ошибка выдачи. "
            "Попробуй раздел «Мои покупки» или /paysupport."
        )


@dp.message(F.successful_payment)
async def payment(message: Message):
    p = message.successful_payment
    uid = message.from_user.id
    charge = p.telegram_payment_charge_id

    if (
        p.invoice_payload != PRODUCT
        or p.currency != "XTR"
        or p.total_amount != PRICE
    ):
        await message.answer(
            "Платёж требует проверки: /paysupport"
        )
        return

    try:
        await query(
            """
            INSERT INTO orders (charge_id, user_id, amount)
            VALUES (%s, %s, %s)
            ON CONFLICT (charge_id) DO NOTHING
            """,
            (charge, uid, p.total_amount)
        )

        row = await query(
            "SELECT user_id, delivered FROM orders "
            "WHERE charge_id=%s",
            (charge,),
            fetch="one"
        )

    except Exception:
        logging.exception("Payment recording failed")
        await message.answer(
            "Оплата получена, но возникла ошибка сохранения. "
            "Обратись в /paysupport. Не оплачивай повторно."
        )

        if ADMIN_ID:
            await bot.send_message(
                ADMIN_ID,
                f"Ошибка сохранения платежа\n"
                f"User: {uid}\n"
                f"Charge: {charge}\n"
                f"Amount: {p.total_amount}"
            )
        return

    if row and row[0] == uid and not row[1]:
        await deliver(uid, charge)


async def purchases(uid):
    row = await query(
        "SELECT charge_id FROM orders WHERE user_id=%s "
        "ORDER BY created_at DESC LIMIT 1",
        (uid,),
        fetch="one"
    )

    if row:
        await deliver(uid, row[0])
    else:
        await show(
            uid,
            "Покупки не найдены. Если ты уже оплатил "
            "товар, обратись в /paysupport.",
            BACK
        )


@dp.message(Command("terms"))
async def terms(message: Message):
    await message.answer(TERMS, reply_markup=BACK)


async def support_info(uid):
    await bot.send_message(
        uid,
        "💬 Для связи с поддержкой отправь /support "
        "и текст обращения одним сообщением.\n\n"
        "Не отправляй пароли или платёжные данные.",
        reply_markup=BACK
    )


@dp.message(Command("paysupport"))
async def paysupport(message: Message):
    await support_info(message.chat.id)


@dp.message(Command("support"))
async def support(message: Message):
    parts = (message.text or "").split(maxsplit=1)

    if len(parts) < 2:
        await support_info(message.chat.id)
        return

    if not ADMIN_ID:
        await message.answer("Поддержка пока недоступна.")
        return

    try:
        await bot.send_message(
            ADMIN_ID,
            f"Обращение от {message.from_user.id}\n"
            f"{parts[1][:3000]}\n\n"
            f"Ответ: /reply {message.from_user.id} текст"
        )
    except Exception:
        await message.answer("Не удалось отправить обращение.")
        return

    await message.answer("Обращение отправлено.")


@dp.message(Command("reply"))
async def reply(message: Message):
    if not ADMIN_ID or message.from_user.id != ADMIN_ID:
        return

    parts = (message.text or "").split(maxsplit=2)

    if len(parts) != 3 or not parts[1].isdigit():
        await message.answer("Формат: /reply ID текст")
        return

    try:
        await bot.send_message(
            int(parts[1]),
            "💬 ProfitBox: " + parts[2]
        )
        await message.answer("Ответ отправлен.")
    except Exception:
        await message.answer("Не удалось отправить ответ.")


@dp.message(Command("stats"))
async def stats(message: Message):
    if not ADMIN_ID or message.from_user.id != ADMIN_ID:
        return

    count, total, delivered = await query(
        """
        SELECT COUNT(*),
               COALESCE(SUM(amount), 0),
               COALESCE(SUM(delivered), 0)
        FROM orders
        """,
        fetch="one"
    )

    visitors = (
        await query(
            "SELECT COUNT(DISTINCT user_id) FROM analytics "
            "WHERE event='start'",
            fetch="one"
        )
    )[0]

    events = dict(
        await query(
            "SELECT event, COUNT(*) FROM analytics GROUP BY event",
            fetch="all"
        )
    )

    conversion = count / visitors * 100 if visitors else 0

    await message.answer(
        f"📊 СТАТИСТИКА PROFITBOX\n\n"
        f"👥 Посетители: {visitors}\n"
        f"🎁 Запросы бесплатного набора: {events.get('free', 0)}\n"
        f"📘 Просмотры товара: {events.get('product', 0)}\n"
        f"🛒 Нажатия покупки: {events.get('buy', 0)}\n"
        f"💳 Продажи: {count}\n"
        f"📦 Доставлено: {delivered}\n"
        f"📈 Продаж на посетителя: {conversion:.1f}%\n"
        f"⭐ Выручка: {total} Stars"
    )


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


async def health(request):
    return web.Response(text="Bot is running")


async def main():
    await init_db()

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
