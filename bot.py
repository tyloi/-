import csv
import logging
import os
import random
import re
import sqlite3
from datetime import datetime, timedelta
from pathlib import Path

from dotenv import load_dotenv
from telegram import Update
from telegram.constants import ChatAction
from telegram.ext import Application, CommandHandler, ContextTypes, MessageHandler, filters

load_dotenv()

BOT_TOKEN = os.getenv("BOT_TOKEN", "")
ALLOWED_CHAT_ID = os.getenv("ALLOWED_CHAT_ID", "").strip()
DB_PATH = os.getenv("DB_PATH", "people.db")
CSV_PATH = os.getenv("CSV_PATH", "people_export.csv")
EXPORT_DIR = os.getenv("EXPORT_DIR", "exports")

Path(EXPORT_DIR).mkdir(parents=True, exist_ok=True)

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger(__name__)

FIELD_ALIASES = {
    "full_name": ["фио", "ф.и.о", "имя", "полное имя", "name", "full name"],
    "birth_date": ["дата рождения", "др", "день рождения", "birth date", "birthday"],
    "phone": ["телефон", "номер", "номер телефона", "phone", "mobile"],
    "address": ["адрес", "адрес проживания", "проживает", "address"],
    "city": ["город", "city"],
    "gender": ["пол", "gender"],
    "iin": ["иин", "iin"],
    "email": ["email", "e-mail", "почта", "емайл", "эл почта"],
    "comment": ["комментарий", "примечание", "comment", "note"],
}

DISPLAY_NAMES = {
    "birth_date": "Дата рождения",
    "phone": "Телефон",
    "address": "Адрес",
    "city": "Город",
    "gender": "Пол",
    "iin": "ИИН",
    "email": "Email",
    "comment": "Комментарий",
}

CSV_HEADERS = [
    "id",
    "full_name",
    "birth_date",
    "phone",
    "address",
    "city",
    "gender",
    "iin",
    "email",
    "comment",
    "created_at",
]


def normalize_key(text: str) -> str:
    return re.sub(r"\s+", " ", text.strip().lower())


def is_allowed_chat(update: Update) -> bool:
    if not ALLOWED_CHAT_ID:
        return True
    return str(update.effective_chat.id) == ALLOWED_CHAT_ID


def init_db() -> None:
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS people (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            full_name TEXT,
            birth_date TEXT,
            phone TEXT,
            address TEXT,
            city TEXT,
            gender TEXT,
            iin TEXT,
            email TEXT,
            comment TEXT,
            created_at TEXT NOT NULL
        )
        """
    )
    conn.commit()
    conn.close()

    if not os.path.exists(CSV_PATH):
        with open(CSV_PATH, "w", newline="", encoding="utf-8-sig") as f:
            writer = csv.writer(f)
            writer.writerow(CSV_HEADERS)


def random_date_2024_2026() -> str:
    start = datetime(2024, 1, 1)
    end = datetime(2026, 12, 31)
    delta = (end - start).days
    return (start + timedelta(days=random.randint(0, delta))).strftime("%d.%m.%Y")


def slugify_filename(text: str) -> str:
    text = (text or "без_имени").strip()
    text = re.sub(r"[\\/:*?\"<>|]+", "_", text)
    text = re.sub(r"\s+", "_", text)
    return text[:80] or "без_имени"


def looks_like_phone(text: str) -> bool:
    digits = re.sub(r"\D", "", text)
    return len(digits) >= 6 and any(ch.isdigit() for ch in text)


def looks_like_email(text: str) -> bool:
    return bool(re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", text.strip(), re.IGNORECASE))


def looks_like_birth_date(text: str) -> bool:
    text = text.strip()
    patterns = [
        r"\d{2}\.\d{2}\.\d{4}",
        r"\d{2}-\d{2}-\d{4}",
        r"\d{4}-\d{2}-\d{2}",
        r"\d{2}/\d{2}/\d{4}",
    ]
    return any(re.fullmatch(p, text) for p in patterns)


def looks_like_iin(text: str) -> bool:
    return bool(re.fullmatch(r"\d{12}", re.sub(r"\s", "", text)))


def looks_like_full_name(text: str) -> bool:
    stripped = text.strip()
    if ":" in stripped:
        return False
    words = [w for w in stripped.split() if w]
    if len(words) < 2 or len(words) > 5:
        return False
    return all(re.fullmatch(r"[A-Za-zА-Яа-яӘәІіҢңҒғҮүҰұҚқӨөҺһЁё\-]+", w) for w in words)


def parse_message(text: str) -> dict:
    data = {
        "full_name": "",
        "birth_date": "",
        "phone": "",
        "address": "",
        "city": "",
        "gender": "",
        "iin": "",
        "email": "",
        "comment": "",
    }

    lines = [line.strip() for line in text.splitlines() if line.strip()]

    for line in lines:
        if ":" in line:
            key, value = line.split(":", 1)
            nkey = normalize_key(key)
            value = value.strip()
            matched = False
            for field, aliases in FIELD_ALIASES.items():
                if nkey in aliases:
                    data[field] = value
                    matched = True
                    break
            if matched:
                continue

        # Автоопределение, если поле не подписано
        if not data["email"] and looks_like_email(line):
            data["email"] = line
        elif not data["iin"] and looks_like_iin(line):
            data["iin"] = line
        elif not data["birth_date"] and looks_like_birth_date(line):
            data["birth_date"] = line
        elif not data["phone"] and looks_like_phone(line):
            data["phone"] = line
        elif not data["full_name"] and looks_like_full_name(line):
            data["full_name"] = line
        elif not data["comment"]:
            # Если строка не распознана, кладем в комментарий
            data["comment"] = line
        else:
            data["comment"] += ("; " if data["comment"] else "") + line

    return data


def save_record(data: dict) -> tuple[int, str, str]:
    created_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute(
        """
        INSERT INTO people (
            full_name, birth_date, phone, address, city, gender, iin, email, comment, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            data["full_name"],
            data["birth_date"],
            data["phone"],
            data["address"],
            data["city"],
            data["gender"],
            data["iin"],
            data["email"],
            data["comment"],
            created_at,
        ),
    )
    record_id = cur.lastrowid
    conn.commit()
    conn.close()

    with open(CSV_PATH, "a", newline="", encoding="utf-8-sig") as f:
        writer = csv.writer(f)
        writer.writerow(
            [
                record_id,
                data["full_name"],
                data["birth_date"],
                data["phone"],
                data["address"],
                data["city"],
                data["gender"],
                data["iin"],
                data["email"],
                data["comment"],
                created_at,
            ]
        )

    fake_date = random_date_2024_2026()
    title = data["full_name"] or data["phone"] or f"запись_{record_id}"
    filename = f"{record_id}_{slugify_filename(title)}.txt"
    file_path = os.path.join(EXPORT_DIR, filename)

    lines = ["База", fake_date, "", title]
    for key in ["birth_date", "phone", "address", "city", "gender", "iin", "email", "comment"]:
        value = data.get(key, "").strip()
        if value:
            lines.append(f"{DISPLAY_NAMES[key]}: {value}")

    content = "\n".join(lines).strip() + "\n"
    with open(file_path, "w", encoding="utf-8") as f:
        f.write(content)

    return record_id, file_path, title


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not is_allowed_chat(update):
        return
    text = (
        "Отправь данные одним сообщением. Можно все поля, а можно только часть.\n\n"
        "Примеры:\n"
        "1) Только номер:\n"
        "+7 777 123 45 67\n\n"
        "2) ФИО, дата и номер:\n"
        "Иванов Иван Иванович\n"
        "15.04.2001\n"
        "+7 777 123 45 67\n\n"
        "3) Подписанные поля:\n"
        "ФИО: Иванов Иван Иванович\n"
        "Телефон: +7 777 123 45 67"
    )
    await update.message.reply_text(text)


async def example(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not is_allowed_chat(update):
        return
    await update.message.reply_text(
        "ФИО: Иванов Иван Иванович\n"
        "Дата рождения: 15.04.2001\n"
        "Телефон: +7 777 123 45 67\n"
        "Адрес: г. Астана, ул. Абая 10, кв. 5\n"
        "Город: Астана\n"
        "Пол: мужской\n"
        "ИИН: 010415500123\n"
        "Email: test@example.com"
    )


async def count_records(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not is_allowed_chat(update):
        return
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute("SELECT COUNT(*) FROM people")
    total = cur.fetchone()[0]
    conn.close()
    await update.message.reply_text(f"Записей в базе: {total}")


async def export_csv(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not is_allowed_chat(update):
        return
    if not os.path.exists(CSV_PATH):
        await update.message.reply_text("CSV-файл пока не создан.")
        return
    await update.message.reply_document(document=open(CSV_PATH, "rb"))


async def export_db(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not is_allowed_chat(update):
        return
    if not os.path.exists(DB_PATH):
        await update.message.reply_text("База данных пока не создана.")
        return
    await update.message.reply_document(document=open(DB_PATH, "rb"))


async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not is_allowed_chat(update):
        return
    if not update.message or not update.message.text:
        return

    raw_text = update.message.text.strip()
    if not raw_text:
        await update.message.reply_text("Отправь текст с данными.")
        return

    data = parse_message(raw_text)

    has_any = any(v.strip() for v in data.values())
    if not has_any:
        await update.message.reply_text("Не получилось распознать данные. Отправь номер, ФИО или поля вида Телефон: ...")
        return

    await context.bot.send_chat_action(chat_id=update.effective_chat.id, action=ChatAction.UPLOAD_DOCUMENT)
    record_id, file_path, title = save_record(data)

    found = []
    if data["full_name"]:
        found.append("ФИО")
    if data["birth_date"]:
        found.append("дата рождения")
    if data["phone"]:
        found.append("телефон")
    if data["address"]:
        found.append("адрес")
    if data["city"]:
        found.append("город")
    if data["gender"]:
        found.append("пол")
    if data["iin"]:
        found.append("ИИН")
    if data["email"]:
        found.append("email")
    if data["comment"]:
        found.append("комментарий")

    caption = f"Готово. Запись сохранена. Распознано: {', '.join(found)}."
    await update.message.reply_document(document=open(file_path, "rb"), caption=caption)


async def error_handler(update: object, context: ContextTypes.DEFAULT_TYPE) -> None:
    logger.exception("Exception while handling an update:", exc_info=context.error)


def main() -> None:
    if not BOT_TOKEN:
        raise RuntimeError("BOT_TOKEN не найден. Добавь его в .env")

    init_db()
    app = Application.builder().token(BOT_TOKEN).build()

    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("example", example))
    app.add_handler(CommandHandler("count", count_records))
    app.add_handler(CommandHandler("exportcsv", export_csv))
    app.add_handler(CommandHandler("exportdb", export_db))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_message))
    app.add_error_handler(error_handler)

    print("Бот запущен...")
    app.run_polling()


if __name__ == "__main__":
    main()
