import os
import asyncio
import sqlite3
import logging
from aiogram import Bot, Dispatcher, F
from aiogram.filters import CommandStart, Command
from aiogram.types import (Message, CallbackQuery, LabeledPrice, PreCheckoutQuery,
                           InlineKeyboardMarkup, InlineKeyboardButton, FSInputFile)
from aiohttp import web

logging.basicConfig(level=logging.INFO)
TOKEN = os.getenv('BOT_TOKEN')
ADMIN_ID = int(os.getenv('ADMIN_ID', '0'))
PRICE = 99
PRODUCT = 'prompt_pack_v1'
PDF = 'products/prompts.pdf'
BANNER = "products/FDC660D3-3DCE-417A-849A-466962474070.png"
PRODUCT_IMAGE = BANNER 
DB = 'data/shop.db'
if not TOKEN:
    raise RuntimeError('BOT_TOKEN is missing')
bot = Bot(TOKEN)
dp = Dispatcher()
os.makedirs('data', exist_ok=True)


def init_db():
    with sqlite3.connect(DB) as db:
        db.execute('''CREATE TABLE IF NOT EXISTS orders (
            charge_id TEXT PRIMARY KEY, user_id INTEGER, amount INTEGER,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            delivered INTEGER DEFAULT 0)''')
        if 'delivered' not in [r[1] for r in db.execute('PRAGMA table_info(orders)')]:
            db.execute('ALTER TABLE orders ADD COLUMN delivered INTEGER DEFAULT 0')   
        db.execute('''CREATE TABLE IF NOT EXISTS analytics (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            event TEXT NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )''')
def track(user_id, event):
    with sqlite3.connect(DB) as db:
        db.execute(
            "INSERT INTO analytics (user_id, event) VALUES (?, ?)",
            (user_id, event)
        )
def keys(*rows):
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=text, callback_data=data) for text, data in row]
        for row in rows])


HOME = keys([('🛍 Каталог товаров', 'catalog')],
            [('🔥 Популярные товары', 'product')],
            [('💳 Как купить', 'help'), ('💬 Поддержка', 'support')],
            [('📦 Мои покупки', 'orders')])
BACK = keys([('⬅️ Главное меню', 'home')])
CARD = keys([(f'Купить за ⭐ {PRICE}', 'buy')], [('⬅️ Назад в каталог', 'catalog')])
WELCOME = '⚡ <b>ProfitBox | AI Store</b>\n\nТвой магазин цифровых возможностей.\n\n🧠 Промпты для нейросетей\n\nВыбери нужный раздел:'
DESCRIPTION = ('📘 <b>Набор промптов для нейросетей</b>\n\n'
               'Готовые запросы для работы с искусственным интеллектом.\n\n'
               '📄 Формат: PDF\n🇷🇺 Язык: русский\n'
               f'💎 Цена: {PRICE} Stars\n\nПосле оплаты файл придёт в этот чат.')
TERMS = 'Цифровой товар выдаётся после успешной оплаты. Поддержка по вопросам покупки: /paysupport.'


async def show(chat_id, text, markup, banner=False):
    if banner and os.path.isfile(BANNER):
        await bot.send_photo(chat_id, FSInputFile(BANNER), caption=text,
                             parse_mode='HTML', reply_markup=markup)
    else:
        await bot.send_message(chat_id, text, parse_mode='HTML', reply_markup=markup)


@dp.message(CommandStart())
async def start(message: Message):
    track(message.from_user.id, 'start')
    await show(message.chat.id, WELCOME, HOME, True)


async def show_catalog(chat_id):
    await show(
        chat_id,
        '🛍 <b>Каталог товаров</b>\n\nВыбери товар:',
        keys(
            [('🎁 Бесплатный набор', 'free')],
            [(f'📘 Набор промптов · ⭐ {PRICE}', 'product')],
            [('⬅️ Главное меню', 'home')]
        )
    )
    

@dp.message(Command('catalog'))
async def catalog(message: Message):
    await show_catalog(message.chat.id)


@dp.callback_query(F.data.in_({'home', 'catalog', 'product', 'help', 'support', 'orders'}))
async def navigate(callback: CallbackQuery):
    await callback.answer()
    uid = callback.from_user.id
    if callback.data == 'home':
        await show(uid, WELCOME, HOME, True)
    elif callback.data == 'catalog':
        await show_catalog(uid)
    elif callback.data == 'product':
        track(uid, 'product')
        if os.path.isfile(PRODUCT_IMAGE):
            await bot.send_photo(
                uid,
                FSInputFile(PRODUCT_IMAGE),
                caption=DESCRIPTION,
                parse_mode="HTML",
                reply_markup=CARD
            )
        else:
            await show(uid, DESCRIPTION, CARD)
    elif callback.data == 'help':
        await show(uid, '💳 <b>Как купить</b>\n\nОткрой каталог, выбери товар и оплати счёт в Telegram Stars. PDF придёт автоматически.\n\n' + TERMS, BACK)
    elif callback.data == 'support':
        await support_info(uid)
    else:
        await purchases(uid)



@dp.callback_query(F.data == 'free')
async def free_product(callback: CallbackQuery):
    track(callback.from_user.id, 'free')
    await callback.answer()
    await bot.send_document(
        callback.from_user.id,
        FSInputFile("products/profitbox_free.pdf"),
        caption=(
            "🎁 Твой бесплатный набор готов!\n\n"
            "Понравились промпты?\n"
            "Получить полную коллекцию можно за 99 Stars."
        ),
        reply_markup=keys(
            [(f'⭐ Полная версия — {PRICE} Stars', 'product')],
            [('⬅️ Назад в каталог', 'catalog')]
        )
    )


@dp.callback_query(F.data == 'buy')
async def buy(callback: CallbackQuery):
    track(callback.from_user.id, 'buy')
    await callback.answer()
    if not os.path.isfile(PDF):
        await bot.send_message(callback.from_user.id, 'Товар временно недоступен.')
        return
    await bot.send_invoice(chat_id=callback.from_user.id, title='Набор промптов',
                           description='Цифровой PDF для работы с нейросетями',
                           payload=PRODUCT, provider_token='', currency='XTR',
                           prices=[LabeledPrice(label='Набор промптов', amount=PRICE)])


@dp.pre_checkout_query()
async def checkout(query: PreCheckoutQuery):
    if query.invoice_payload != PRODUCT or query.currency != 'XTR' or query.total_amount != PRICE:
        await query.answer(ok=False, error_message='Неверный товар или сумма')
    elif not os.path.isfile(PDF):
        await query.answer(ok=False, error_message='Товар временно недоступен')
    else:
        await query.answer(ok=True)


async def deliver(uid, charge_id):
    try:
        await bot.send_document(uid, FSInputFile(PDF), caption='✅ Спасибо за покупку! Ваш товар.')
    except Exception:
        logging.exception('Delivery failed')
        await bot.send_message(uid, 'Не удалось отправить PDF. Попробуй раздел «Мои покупки» или /paysupport.')
        return
    with sqlite3.connect(DB) as db:
        db.execute('UPDATE orders SET delivered=1 WHERE charge_id=? AND user_id=?', (charge_id, uid))


@dp.message(F.successful_payment)
async def payment(message: Message):
    p = message.successful_payment
    if p.invoice_payload != PRODUCT or p.currency != 'XTR' or p.total_amount != PRICE:
        await message.answer('Платёж требует проверки поддержки: /paysupport')
        return
    uid = message.from_user.id
    charge = p.telegram_payment_charge_id
    with sqlite3.connect(DB) as db:
        db.execute('INSERT OR IGNORE INTO orders (charge_id,user_id,amount) VALUES (?,?,?)', (charge,uid,p.total_amount))
        row = db.execute('SELECT user_id, delivered FROM orders WHERE charge_id=?', (charge,)).fetchone()
    if row[0] == uid and not row[1]:
        await deliver(uid, charge)


async def purchases(uid):
    with sqlite3.connect(DB) as db:
        row = db.execute('SELECT charge_id FROM orders WHERE user_id=? ORDER BY created_at DESC LIMIT 1', (uid,)).fetchone()
    if row:
        await deliver(uid, row[0])
    else:
        await show(uid, 'Покупки не найдены. Если ты уже оплатил товар, обратись в /paysupport.', BACK)


@dp.message(Command('terms'))
async def terms(message: Message):
    await message.answer(TERMS, reply_markup=BACK)


async def support_info(uid):
    await bot.send_message(uid, '💬 Для связи с поддержкой отправь /support и текст обращения одним сообщением. Не отправляй пароли или платёжные данные.', reply_markup=BACK)


@dp.message(Command('paysupport'))
async def paysupport(message: Message):
    await support_info(message.chat.id)


@dp.message(Command('support'))
async def support(message: Message):
    parts = (message.text or '').split(maxsplit=1)
    if len(parts) < 2:
        await support_info(message.chat.id)
        return
    if not ADMIN_ID:
        await message.answer('Поддержка пока недоступна.')
        return
    try:
        await bot.send_message(ADMIN_ID, f'Обращение от {message.from_user.id}\n{parts[1][:3000]}\n\nОтвет: /reply {message.from_user.id} текст')
    except Exception:
        await message.answer('Не удалось отправить обращение. Попробуй позже.')
        return
    await message.answer('Обращение отправлено.')


@dp.message(Command('reply'))
async def reply(message: Message):
    if not ADMIN_ID or message.from_user.id != ADMIN_ID:
        return
    parts = (message.text or '').split(maxsplit=2)
    if len(parts) != 3 or not parts[1].isdigit():
        await message.answer('Формат: /reply ID текст')
        return
    try:
        await bot.send_message(int(parts[1]), '💬 ProfitBox: ' + parts[2])
        await message.answer('Ответ отправлен.')
    except Exception:
        await message.answer('Не удалось отправить ответ.')


@dp.message(Command('stats'))
async def stats(message: Message):
    if not ADMIN_ID or message.from_user.id != ADMIN_ID:
        return
    with sqlite3.connect(DB) as db:
        count,total,delivered = db.execute('SELECT COUNT(*), COALESCE(SUM(amount),0), COALESCE(SUM(delivered),0) FROM orders').fetchone()
        visitors = db.execute("SELECT COUNT(DISTINCT user_id) FROM analytics WHERE event='start'").fetchone()[0]
        events = dict(db.execute("SELECT event, COUNT(*) FROM analytics GROUP BY event").fetchall())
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
        f"⭐ Выручка: {total or 0} Stars"
    )

@dp.message(Command('testpdf'))
async def test_pdf(message: Message):
    if not ADMIN_ID or message.from_user.id != ADMIN_ID:
        return
    if not os.path.isfile(PDF):
        await message.answer('PDF не найден')
        return
    await message.answer_document(FSInputFile(PDF), caption='Тестовая выдача товара')


async def health(request):
    return web.Response(text='Bot is running')


async def main():
    init_db()
    app = web.Application()
    app.router.add_get('/', health)
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, '0.0.0.0', int(os.getenv('PORT','10000')))
    await site.start()
    try:
        await dp.start_polling(bot)
    finally:
        await runner.cleanup()


if __name__ == '__main__':
    asyncio.run(main())
