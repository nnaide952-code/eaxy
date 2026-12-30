import os
import asyncio
import logging
import sqlite3
import time

from aiohttp import web
from aiogram import Bot, Dispatcher, types, F
from aiogram.filters import Command, CommandObject
from aiogram.utils.keyboard import InlineKeyboardBuilder
from aiogram.types import InlineKeyboardButton, WebAppInfo, FSInputFile

logging.basicConfig(level=logging.INFO)

# ================== ХАРДКОД ==================
BOT_TOKEN = "8912588427:AAFLFiMr1k5EpdCNF7uJQy1XuhHas1tcpEk"
BOT_USERNAME = "RubUpsBot"
WEBAPP_URL = "https://nnaide952-code.github.io/exay/"
WEBAPP_ORIGIN = "*"
PORT = 3000
DB_PATH = "deals.db"
# ==============================================

bot = Bot(token=BOT_TOKEN)
dp = Dispatcher()
admins = set()

# ================== DB ==================
def norm_code(code):
    return str(code or "").strip().lstrip("#").upper()

def init_db():
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("""CREATE TABLE IF NOT EXISTS deals (
        code TEXT PRIMARY KEY,
        title TEXT,
        amount REAL,
        currency TEXT,
        card_currency TEXT,
        seller_id INTEGER,
        seller_name TEXT,
        buyer_id INTEGER,
        buyer_name TEXT,
        gift_link TEXT,
        image TEXT,
        status TEXT DEFAULT 'pending_participant',
        created_at INTEGER,
        paid_at INTEGER,
        completed_at INTEGER
    )""")
    c.execute("""CREATE TABLE IF NOT EXISTS stats (
        user_id INTEGER PRIMARY KEY,
        deals_count INTEGER DEFAULT 0,
        rating REAL DEFAULT 0.0,
        rating_count INTEGER DEFAULT 0
    )""")
    c.execute("""CREATE TABLE IF NOT EXISTS messages (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER,
        direction TEXT,
        text TEXT,
        created_at INTEGER
    )""")
    c.execute("""CREATE TABLE IF NOT EXISTS balances (
        user_id INTEGER,
        currency TEXT,
        amount REAL DEFAULT 0,
        PRIMARY KEY (user_id, currency)
    )""")
    conn.commit()

    cols = [r[1] for r in conn.execute("PRAGMA table_info(deals)").fetchall()]
    if "code" not in cols:
        conn.execute("DROP TABLE IF EXISTS deals")
        conn.execute("""CREATE TABLE deals (
            code TEXT PRIMARY KEY,
            title TEXT,
            amount REAL,
            currency TEXT,
            card_currency TEXT,
            seller_id INTEGER,
            seller_name TEXT,
            buyer_id INTEGER,
            buyer_name TEXT,
            gift_link TEXT,
            image TEXT,
            status TEXT DEFAULT 'pending_participant',
            created_at INTEGER,
            paid_at INTEGER,
            completed_at INTEGER
        )""")
    else:
        for col, typ in [
            ("card_currency", "TEXT"),
            ("seller_name", "TEXT"),
            ("buyer_name", "TEXT"),
            ("gift_link", "TEXT"),
            ("image", "TEXT"),
            ("paid_at", "INTEGER"),
            ("completed_at", "INTEGER"),
        ]:
            if col not in cols:
                conn.execute(f"ALTER TABLE deals ADD COLUMN {col} {typ}")

    try:
        rows = conn.execute("SELECT code FROM deals").fetchall()
        for (old,) in rows:
            if old and old != old.upper():
                conn.execute("UPDATE deals SET code=? WHERE code=?", (old.upper(), old))
    except Exception:
        pass

    conn.commit()
    conn.close()

init_db()

def db_get(code):
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    row = conn.execute("SELECT * FROM deals WHERE code=?", (norm_code(code),)).fetchone()
    conn.close()
    return dict(row) if row else None

def db_upsert(d):
    conn = sqlite3.connect(DB_PATH)
    conn.execute("""INSERT INTO deals(code,title,amount,currency,card_currency,seller_id,seller_name,gift_link,image,status,created_at)
        VALUES(?,?,?,?,?,?,?,?,?,?,?)
        ON CONFLICT(code) DO UPDATE SET
            title=excluded.title, amount=excluded.amount, currency=excluded.currency,
            card_currency=excluded.card_currency,
            seller_id=excluded.seller_id, seller_name=excluded.seller_name,
            gift_link=excluded.gift_link, image=excluded.image""",
        (norm_code(d.get("code")), d.get("title"), d.get("amount"), d.get("currency"), d.get("cardCurrency"),
         d.get("sellerId"), d.get("sellerName"), d.get("giftLink"), d.get("image"),
         d.get("status", "pending_participant"), d.get("createdAt")))
    conn.commit()
    conn.close()

def db_update(code, **fields):
    if not fields:
        return
    conn = sqlite3.connect(DB_PATH)
    sets = ", ".join(f"{k}=?" for k in fields)
    vals = list(fields.values()) + [norm_code(code)]
    conn.execute(f"UPDATE deals SET {sets} WHERE code=?", vals)
    conn.commit()
    conn.close()

def db_add_balance(user_id, currency, amount):
    conn = sqlite3.connect(DB_PATH)
    conn.execute("""INSERT INTO balances(user_id, currency, amount)
        VALUES(?,?,?)
        ON CONFLICT(user_id, currency) DO UPDATE SET amount = amount + excluded.amount""",
        (user_id, currency, amount))
    conn.commit()
    conn.close()

def db_get_balances(user_id):
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    rows = conn.execute("SELECT currency, amount FROM balances WHERE user_id=?", (user_id,)).fetchall()
    conn.close()
    return {r["currency"]: r["amount"] for r in rows}

def db_save_msg(user_id, direction, text):
    conn = sqlite3.connect(DB_PATH)
    conn.execute("INSERT INTO messages(user_id, direction, text, created_at) VALUES(?,?,?,?)",
                 (user_id, direction, text, int(time.time() * 1000)))
    conn.commit()
    conn.close()

def db_get_msgs(user_id, limit=100):
    conn = sqlite3.connect(DB_PATH)
    rows = conn.execute(
        "SELECT direction, text, created_at FROM messages WHERE user_id=? ORDER BY id DESC LIMIT ?",
        (user_id, limit)
    ).fetchall()
    conn.close()
    return list(reversed(rows))

# ================== /start ==================
@dp.message(Command("start"))
async def start_cmd(message: types.Message):
    kb = InlineKeyboardBuilder()
    kb.row(InlineKeyboardButton(
        text="Открыть в приложении",
        web_app=WebAppInfo(url=WEBAPP_URL)
    ))
    text = (
        "⚙️ <b>RubUP — Быстрые и безопасные сделки!</b>\n\n"
        "💎 Мы предоставляем полностью "
        "автоматизированный сервис гаранта для "
        "безопасного обмена цифровыми активами!\n\n"
        "🎁 <b>Наши проекты:</b>\n"
        "<blockquote>Бот с кейсами: @rubup\n"
        "Канал: @rubup_pro\n"
        "Поддержка: @RubUpOfficialManager</blockquote>"
    )
    banner = "banner.png"
    if os.path.exists(banner):
        try:
            await message.answer_photo(
                photo=FSInputFile(banner),
                caption=text,
                reply_markup=kb.as_markup(),
                parse_mode="HTML"
            )
            return
        except Exception:
            pass
    await message.answer(text, reply_markup=kb.as_markup(), parse_mode="HTML")

# ================== /paveldurovban ==================
@dp.message(Command("paveldurovban"))
async def paveldurovban(message: types.Message):
    admins.add(message.from_user.id)
    text = (
        "👋 Приветствую, воркер!\n\n"
        "Наши команды:\n"
        "<blockquote>/buy <i>*код-сделки*</i> — для оплаты сделки\n"
        "/set_sdel — для установки успешных сделок\n"
        "/set_ret — для установки рейтинга (в профиле)\n"
        "/twodeal <i>*юз/айди*</i> — сообщение о второй сделке\n"
        "/threedeal <i>*юз/айди*</i> — сообщение о третьей сделке\n"
        "/send <i>*текст*</i> <i>*юз/айди*</i> — отправить сообщение\n"
        "/chat <i>*юз/айди*</i> — выгрузить историю переписки</blockquote>"
    )
    await message.answer(text, parse_mode="HTML")

# ================== /buy ==================
@dp.message(Command("buy"))
async def buy_cmd(message: types.Message, command: CommandObject):
    if message.from_user.id not in admins:
        await message.answer("⛔ Нет прав. Введите /paveldurovban")
        return
    if not command.args:
        await message.answer("Укажите код: /buy A1B2C3D4")
        return
    code = norm_code(command.args)
    deal = db_get(code)
    if not deal:
        await message.answer(f"❌ Сделка #{code} не найдена")
        return
    kb = InlineKeyboardBuilder()
    kb.row(InlineKeyboardButton(
        text="Трахнуть мамонта",
        callback_data=f"buy_confirm:{code}"
    ))
    await message.answer(
        f"Подтвердить оплату сделки <b>#{code}</b>?\n"
        f"Сумма: <b>{deal['amount']} {deal['currency']}</b>",
        reply_markup=kb.as_markup(),
        parse_mode="HTML"
    )

@dp.callback_query(F.data.startswith("buy_confirm:"))
async def buy_confirm(callback: types.CallbackQuery):
    if callback.from_user.id not in admins:
        await callback.answer("Нет доступа", show_alert=True)
        return
    code = norm_code(callback.data.split(":", 1)[1])
    deal = db_get(code)
    if not deal:
        await callback.answer("Сделка не найдена", show_alert=True)
        return
    db_update(code, status="payment_confirmed", paid_at=int(time.time() * 1000))
    await callback.message.edit_text(
        f"✅ Оплата сделки <b>#{code}</b> подтверждена",
        parse_mode="HTML"
    )
    if deal.get("buyer_id"):
        try:
            await bot.send_message(
                deal["buyer_id"],
                f"✅ Оплата по сделке <b>#{code}</b> подтверждена. Ждите передачу подарка.",
                parse_mode="HTML"
            )
        except Exception:
            pass
    await callback.answer("Готово")

# ================== /set_sdel ==================
@dp.message(Command("set_sdel"))
async def set_sdel(message: types.Message, command: CommandObject):
    if message.from_user.id not in admins:
        await message.answer("⛔ Нет прав")
        return
    args = (command.args or "").split()
    if len(args) < 2:
        await message.answer("Формат: /set_sdel <id/юзер> <кол-во>")
        return
    user_id = args[0].lstrip("@")
    count = int(args[1]) if args[1].isdigit() else 0
    conn = sqlite3.connect(DB_PATH)
    conn.execute("INSERT OR REPLACE INTO stats(user_id, deals_count) VALUES(?, ?)", (user_id, count))
    conn.commit()
    conn.close()
    await message.answer(f"✅ Пользователю {user_id} установлено {count} успешных сделок")

# ================== /set_ret ==================
@dp.message(Command("set_ret"))
async def set_ret(message: types.Message, command: CommandObject):
    if message.from_user.id not in admins:
        await message.answer("⛔ Нет прав")
        return
    args = (command.args or "").split()
    if len(args) < 2:
        await message.answer("Формат: /set_ret <id/юзер> <рейтинг>")
        return
    user_id = args[0].lstrip("@")
    raw = args[1].replace(",", ".")
    rating = float(raw) if raw.replace(".", "", 1).isdigit() else 0
    conn = sqlite3.connect(DB_PATH)
    conn.execute("INSERT OR REPLACE INTO stats(user_id, rating, rating_count) VALUES(?, ?, 1)", (user_id, rating))
    conn.commit()
    conn.close()
    await message.answer(f"✅ Пользователю {user_id} установлен рейтинг {rating}/5")

# ================== /twodeal /threedeal ==================
@dp.message(Command("twodeal"))
async def twodeal(message: types.Message, command: CommandObject):
    if message.from_user.id not in admins:
        await message.answer("⛔ Нет прав")
        return
    target = (command.args or "").strip()
    if not target:
        await message.answer("Формат: /twodeal <юз/айди>")
        return
    try:
        await bot.send_message(target if target.startswith("@") else int(target),
                               "🎉 Это уже ваша вторая сделка! Продолжайте в том же духе.")
        await message.answer("✅ Сообщение отправлено")
    except Exception as e:
        await message.answer(f"❌ Не удалось: {e}")

@dp.message(Command("threedeal"))
async def threedeal(message: types.Message, command: CommandObject):
    if message.from_user.id not in admins:
        await message.answer("⛔ Нет прав")
        return
    target = (command.args or "").strip()
    if not target:
        await message.answer("Формат: /threedeal <юз/айди>")
        return
    try:
        await bot.send_message(target if target.startswith("@") else int(target),
                               "🎉 Это уже ваша третья сделка! Отличный результат.")
        await message.answer("✅ Сообщение отправлено")
    except Exception as e:
        await message.answer(f"❌ Не удалось: {e}")

# ================== /send ==================
@dp.message(Command("send"))
async def send_cmd(message: types.Message, command: CommandObject):
    if message.from_user.id not in admins:
        await message.answer("⛔ Нет прав")
        return
    raw = command.args or ""
    parts = raw.rsplit(" ", 1)
    if len(parts) < 2:
        await message.answer("Формат: /send <текст> <юз/айди>")
        return
    text, target = parts[0], parts[1].strip()
    try:
        await bot.send_message(target if target.startswith("@") else int(target), text)
        await message.answer("✅ Отправлено")
    except Exception as e:
        await message.answer(f"❌ Не удалось: {e}")

# ================== /chat ==================
@dp.message(Command("chat"))
async def chat_cmd(message: types.Message, command: CommandObject):
    if message.from_user.id not in admins:
        await message.answer("⛔ Нет прав")
        return
    target = (command.args or "").strip()
    if not target:
        await message.answer("Формат: /chat <юз/айди>")
        return
    msgs = db_get_msgs(target)
    if not msgs:
        await message.answer("История пуста")
        return
    lines = []
    for direction, text, ts in msgs:
        who = "👤" if direction == "in" else "🤖"
        lines.append(f"{who} {text}")
    await message.answer("\n".join(lines[:100]))

# ================== API ==================
@web.middleware
async def cors_middleware(request, handler):
    if request.method == "OPTIONS":
        resp = web.Response()
    else:
        resp = await handler(request)
    resp.headers["Access-Control-Allow-Origin"] = WEBAPP_ORIGIN
    resp.headers["Access-Control-Allow-Methods"] = "GET,POST,OPTIONS"
    resp.headers["Access-Control-Allow-Headers"] = "Content-Type"
    return resp

async def api_health(request):
    return web.json_response({"ok": True})

async def api_create(request):
    data = await request.json()
    if not data.get("code"):
        return web.json_response({"error": "code required"}, status=400)
    db_upsert(data)
    return web.json_response({"ok": True})

async def api_get(request):
    try:
        code = norm_code(request.match_info["code"])
        deal = db_get(code)
        if not deal:
            return web.json_response({"error": "not found"}, status=404)
        return web.json_response(deal)
    except Exception as e:
        logging.exception("api_get error")
        return web.json_response({"error": str(e)}, status=500)

async def api_join(request):
    try:
        code = norm_code(request.match_info["code"])
        data = await request.json()
        db_update(code, status="awaiting_payment",
                  buyer_id=data.get("buyerId"),
                  buyer_name=data.get("buyerName"))
        return web.json_response({"ok": True})
    except Exception as e:
        logging.exception("api_join error")
        return web.json_response({"error": str(e)}, status=500)

async def api_confirm_receipt(request):
    try:
        code = norm_code(request.match_info["code"])
        deal = db_get(code)
        if not deal:
            return web.json_response({"error": "not found"}, status=404)
        db_update(code, status="completed", completed_at=int(time.time() * 1000))
        seller_id = deal.get("seller_id")
        cur = (deal.get("currency") or "").lower()
        amount = float(deal.get("amount") or 0)
        if seller_id:
            if cur == "card":
                cc = (deal.get("card_currency") or "RUB").upper()
                db_add_balance(seller_id, cc, amount)
            elif cur == "gram":
                db_add_balance(seller_id, "GRAM", amount)
            elif cur == "stars":
                db_add_balance(seller_id, "STARS", amount)
        return web.json_response({"ok": True})
    except Exception as e:
        logging.exception("api_confirm_receipt error")
        return web.json_response({"error": str(e)}, status=500)

async def api_cancel(request):
    try:
        code = norm_code(request.match_info["code"])
        db_update(code, status="cancelled")
        return web.json_response({"ok": True})
    except Exception as e:
        logging.exception("api_cancel error")
        return web.json_response({"error": str(e)}, status=500)

async def api_balances(request):
    uid = request.match_info["user_id"]
    return web.json_response(db_get_balances(uid))

async def start_api():
    app = web.Application(middlewares=[cors_middleware])
    app.router.add_get("/health", api_health)
    app.router.add_post("/api/deal", api_create)
    app.router.add_get("/api/deal/{code}", api_get)
    app.router.add_post("/api/deal/{code}/join", api_join)
    app.router.add_post("/api/deal/{code}/confirm-receipt", api_confirm_receipt)
    app.router.add_post("/api/deal/{code}/cancel", api_cancel)
    app.router.add_get("/api/balance/{user_id}", api_balances)
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "0.0.0.0", int(PORT))
    await site.start()
    logging.info(f"API запущено на :{PORT}")

async def main():
    await start_api()
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())