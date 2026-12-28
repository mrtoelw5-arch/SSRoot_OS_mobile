import asyncio
import os
import sqlite3
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

from telegram import Update
from telegram.ext import (
    Application, CommandHandler, MessageHandler, filters, ContextTypes
)

# --- Настройки ---
TOKEN = os.environ.get("BOT_TOKEN", "ВСТАВЬТЕ_ТОКЕН")
ADMIN_ID = int(os.environ.get("ADMIN_CHAT_ID", "0"))

# --- База данных ---
conn = sqlite3.connect("applications.db", check_same_thread=False)
cur = conn.cursor()
cur.execute("""CREATE TABLE IF NOT EXISTS apps (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER,
    username TEXT,
    phone TEXT,
    android TEXT,
    profile TEXT
)""")
cur.execute("""CREATE TABLE IF NOT EXISTS news (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    text TEXT
)""")
conn.commit()

# --- Пинг-сервер для Render ---
class PingHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"SSRoot bot is alive")

    def log_message(self, format, *args):
        pass

def run_ping_server():
    port = int(os.environ.get("PORT", "10000"))
    server = HTTPServer(("0.0.0.0", port), PingHandler)
    server.serve_forever()

# --- Команды ---
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "Привет! Это бот SSRoot.\n"
        "/apply — оставить заявку на тестирование\n"
        "/news — последние новости проекта\n"
        "/help — помощь"
    )

async def apply(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "Напиши в одном сообщении через запятую:\n"
        "Модель телефона, версия Android, профиль "
        "(минимальный/базовый/максимальный/разработчик)"
    )
    context.user_data["awaiting_apply"] = True

async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if context.user_data.get("awaiting_apply"):
        text = update.message.text
        user = update.message.from_user
        parts = [p.strip() for p in text.split(",")]
        phone = parts[0] if len(parts) > 0 else "?"
        android = parts[1] if len(parts) > 1 else "?"
        profile = parts[2] if len(parts) > 2 else "?"

        cur.execute(
            "INSERT INTO apps (user_id, username, phone, android, profile) "
            "VALUES (?, ?, ?, ?, ?)",
            (user.id, user.username or user.first_name, phone, android, profile)
        )
        conn.commit()
        app_id = cur.lastrowid

        await update.message.reply_text(
            f"Заявка #{app_id} принята. Мы свяжемся с тобой."
        )

        if ADMIN_ID:
            await context.bot.send_message(
                chat_id=ADMIN_ID,
                text=(
                    f"📥 Новая заявка #{app_id}\n"
                    f"От: @{user.username or user.first_name}\n"
                    f"Телефон: {phone}\n"
                    f"Android: {android}\n"
                    f"Профиль: {profile}"
                )
            )
        context.user_data["awaiting_apply"] = False
        return

    await update.message.reply_text(
        "Используй /apply для заявки или /news для новостей."
    )

async def news(update: Update, context: ContextTypes.DEFAULT_TYPE):
    cur.execute("SELECT text FROM news ORDER BY id DESC LIMIT 1")
    row = cur.fetchone()
    if row:
        await update.message.reply_text(f"📰 Последняя новость:\n\n{row[0]}")
    else:
        await update.message.reply_text("Новостей пока нет.")

async def addnews(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.message.from_user.id != ADMIN_ID:
        await update.message.reply_text("Эта команда только для админа.")
        return
    text = " ".join(context.args)
    if not text:
        await update.message.reply_text("Напиши: /addnews Текст новости")
        return
    cur.execute("INSERT INTO news (text) VALUES (?)", (text,))
    conn.commit()
    await update.message.reply_text("Новость сохранена.")

async def list_apps(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.message.from_user.id != ADMIN_ID:
        await update.message.reply_text("Только для админа.")
        return
    cur.execute(
        "SELECT id, username, phone, android, profile "
        "FROM apps ORDER BY id DESC LIMIT 20"
    )
    rows = cur.fetchall()
    if not rows:
        await update.message.reply_text("Заявок нет.")
        return
    lines = [f"#{r[0]} @{r[1]} | {r[2]} | Android {r[3]} | {r[4]}" for r in rows]
    await update.message.reply_text("\n".join(lines))

async def help_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "/apply — оставить заявку\n"
        "/news — последние новости\n"
        "/help — эта справка"
    )

# --- Запуск ---
def run_bot():
    # создаём свой event loop для потока бота
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)

    app = Application.builder().token(TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("apply", apply))
    app.add_handler(CommandHandler("news", news))
    app.add_handler(CommandHandler("addnews", addnews))
    app.add_handler(CommandHandler("list", list_apps))
    app.add_handler(CommandHandler("help", help_cmd))
    app.add_handler(
        MessageHandler(filters.TEXT & ~filters.COMMAND, handle_message)
    )
    app.run_polling()

def main():
    threading.Thread(target=run_ping_server, daemon=True).start()
    threading.Thread(target=run_bot, daemon=True).start()

    # главный поток просто спит, чтобы Render видел живой процесс
    while True:
        threading.Event().wait(3600)

if __name__ == "__main__":
    main()
