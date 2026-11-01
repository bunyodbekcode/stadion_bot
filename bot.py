import asyncio
import os
import sqlite3
from datetime import datetime, date, timedelta
from getpass import getpass

from aiogram import Bot, Dispatcher, F
from aiogram.filters import CommandStart
from aiogram.types import (
    Message,
    CallbackQuery,
    ReplyKeyboardMarkup,
    KeyboardButton,
    InlineKeyboardMarkup,
    InlineKeyboardButton,
)
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.context import FSMContext


TOKEN = os.getenv("BOT_TOKEN")

if not TOKEN:
    TOKEN = getpass().strip()

if not TOKEN:
    raise RuntimeError("Bot tokeni kiritilmadi!")
DB = "ittifoq_stadion.db"

GAME_MINUTES = 60
CANCEL_HOURS = 3
REMINDER_MINUTES = 20

# Stadion ish vaqti: 18:00 dan 23:00 gacha.
OPEN_MINUTES = 18 * 60
CLOSE_MINUTES = 23 * 60

bot = Bot(token=TOKEN)
dp = Dispatcher()


# ==================== BAZA ====================

def database():
    with sqlite3.connect(DB) as con:
        con.execute("""
            CREATE TABLE IF NOT EXISTS users (
                telegram_id INTEGER PRIMARY KEY,
                full_name TEXT NOT NULL,
                phone TEXT NOT NULL
            )
        """)
        con.execute("""
            CREATE TABLE IF NOT EXISTS bookings (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                telegram_id INTEGER NOT NULL,
                booking_date TEXT NOT NULL,
                booking_time TEXT NOT NULL,
                reminded INTEGER DEFAULT 0,
                UNIQUE(booking_date, booking_time)
            )
        """)

        con.execute("""
            CREATE INDEX IF NOT EXISTS idx_booking_user_date
            ON bookings(telegram_id, booking_date)
        """)


def get_user(user_id):
    with sqlite3.connect(DB) as con:
        return con.execute(
            """
            SELECT full_name, phone
            FROM users
            WHERE telegram_id = ?
            """,
            (user_id,)
        ).fetchone()
def get_members():
    with sqlite3.connect(DB) as con:
        return [
            row[0] for row in con.execute(
                "SELECT telegram_id FROM users"
            ).fetchall()
        ]


def format_date(day):
    return date.fromisoformat(day).strftime("%d.%m.%Y")


def booking_start(day, slot):
    return datetime.strptime(
        f"{day} {slot}", "%Y-%m-%d %H:%M"
    )


def booking_end(day, slot):
    return booking_start(day, slot) + timedelta(
        minutes=GAME_MINUTES
    )
def format_booking(day, slot):
    start = booking_start(day, slot)
    end = start + timedelta(minutes=GAME_MINUTES)
    return (
        f"{start.strftime('%d.%m.%Y')} "
        f"{start.strftime('%H:%M')}–{end.strftime('%H:%M')}"
    )


def available_dates():
    today = date.today()
    return [
        today,
        today + timedelta(days=1),
        today + timedelta(days=2),
    ]


def make_menu():
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="⚽ Bron qilish")],
            [KeyboardButton(text="📋 Bronlarim")],
            [KeyboardButton(text="👥 A'zo taklif qilish")],
        ],
        resize_keyboard=True,
    )
# ==================== RO'YXATDAN O'TISH ====================

class Register(StatesGroup):
    name = State()
    phone = State()


@dp.message(CommandStart())
async def start(message: Message, state: FSMContext):
    await state.clear()

    if get_user(message.from_user.id):
        await message.answer(
            "Assalomu alaykum! ⚽\n"
            "Ittifoq Stadion botiga xush kelibsiz!",
            reply_markup=make_menu(),
        )
        return

    keyboard = InlineKeyboardMarkup(
        inline_keyboard=[[
            InlineKeyboardButton(
                text="Roziman, ro'yxatdan o'tish",
                callback_data="consent",
            )
        ]]
    )
    await message.answer(
        "Assalomu alaykum! ⚽\n"
        "Ittifoq Stadion botiga xush kelibsiz!\n\n"
        "Ro'yxatdan o'tish uchun ism-familiya va "
        "telefon raqamingiz so'raladi.\n\n"
        "Bron ma'lumotlari, jumladan ism-familiyangiz "
        "boshqa bot a'zolariga ko'rsatilishi mumkin. "
        "Davom etish orqali bunga rozilik bildirasiz.",
        reply_markup=keyboard,
    )


@dp.callback_query(F.data == "consent")
async def consent(callback: CallbackQuery, state: FSMContext):
    await callback.answer()
    await state.set_state(Register.name)
    await callback.message.answer("Ism va familiyangizni yozing:")


@dp.message(Register.name)
async def save_name(message: Message, state: FSMContext):
    name = (message.text or "").strip()

    if len(name.split()) < 2:
        await message.answer(
            "Ism va familiyangizni to'liq yozing.\n"
            "Masalan: Ali Valiyev"
        )
        return
    await state.update_data(full_name=name)
    await state.set_state(Register.phone)

    keyboard = ReplyKeyboardMarkup(
        keyboard=[[
            KeyboardButton(
                text="📱 Telefon raqamni yuborish",
                request_contact=True,
            )
        ]],
        resize_keyboard=True,
        one_time_keyboard=True,
    )

    await message.answer(
        "Telefon raqamingizni tugma orqali yuboring:",
        reply_markup=keyboard,
    )


@dp.message(Register.phone, F.contact)
async def save_phone(message: Message, state: FSMContext):
    contact = message.contact

    if contact.user_id != message.from_user.id:
        await message.answer(
            "Iltimos, o'zingizning telefon raqamingizni yuboring."
        )
        return
    data = await state.get_data()

    with sqlite3.connect(DB) as con:
        con.execute(
            """
            INSERT OR REPLACE INTO users
            (telegram_id, full_name, phone)
            VALUES (?, ?, ?)
            """,
            (
                message.from_user.id,
                data["full_name"],
                contact.phone_number,
            ),
        )

    await state.clear()
    await message.answer(
        "Ro'yxatdan o'tdingiz! ✅",
        reply_markup=make_menu(),
    )


@dp.message(Register.phone)
async def phone_again(message: Message):
    await message.answer(
        "Telefon raqamingizni tugma orqali yuboring."
    )
# ==================== TAKLIF HAVOLASI ====================

@dp.message(F.text == "👥 A'zo taklif qilish")
async def invite_members(message: Message):
    me = await bot.get_me()
    link = f"https://t.me/{me.username}?start=invite"

    await message.answer(
        "👥 DO'STLARINGIZNI TAKLIF QILING!\n\n"
        "Quyidagi havolani ularga yuboring:\n\n"
        f"{link}\n\n"
        "Havolani ochib Start tugmasini bosgan odam "
        "botdan foydalanishi va ro'yxatdan o'tishi mumkin.",
        reply_markup=make_menu(),
    )


# ==================== BRON QILISH ====================

@dp.message(F.text == "⚽ Bron qilish")
async def choose_date(message: Message):
    if not get_user(message.from_user.id):
        await message.answer(
            "Avval /start orqali ro'yxatdan o'ting."
        )
        return
    today = date.today()
    buttons = []

    for offset, label in [
        (0, "Bugun"),
        (1, "Ertaga"),
        (2, "Indinga"),
    ]:
        day = today + timedelta(days=offset)
        buttons.append([InlineKeyboardButton(
            text=f"{label} — {day.strftime('%d.%m.%Y')}",
            callback_data=f"date:{day.isoformat()}",
        )])

    await message.answer(
        "📅 Qaysi kun uchun bron qilasiz?",
        reply_markup=InlineKeyboardMarkup(
            inline_keyboard=buttons
        ),
    )


# ==================== VAQT TANLASH ====================

@dp.callback_query(F.data.startswith("date:"))
async def choose_time(callback: CallbackQuery):
    await callback.answer()
    
    if not get_user(callback.from_user.id):
        await callback.message.answer(
            "Avval /start orqali ro'yxatdan o'ting."
        )
        return

    day = callback.data.split(":", 1)[1]

    try:
        chosen_day = date.fromisoformat(day)
    except ValueError:
        await callback.message.answer("Sana noto'g'ri.")
        return

    if chosen_day not in available_dates():
        await callback.message.answer(
            "Bu sana uchun bron qilib bo'lmaydi."
        )
        return

    with sqlite3.connect(DB) as con:
        existing = con.execute(
            """
            SELECT booking_time FROM bookings
            WHERE telegram_id = ? AND booking_date = ?
            """,
            (callback.from_user.id, day),
        ).fetchone()

        occupied = {
            row[0] for row in con.execute(
                """
                SELECT booking_time FROM bookings
                WHERE booking_date = ?
                """,
                (day,),
            ).fetchall()
        }

    if existing:
        await callback.message.answer(
            "❌ Siz bu kun uchun allaqachon bron qilgansiz.\n"
            f"Broningiz: {format_booking(day, existing[0])}\n\n"
            "Bir kunda faqat bitta bron qilish mumkin. "
            "'📋 Bronlarim' orqali broningizni ko'rishingiz mumkin.",
            reply_markup=make_menu(),
        )
        return

    buttons = []
    now = datetime.now()

    for minutes in range(
        OPEN_MINUTES, CLOSE_MINUTES, GAME_MINUTES
    ):
        hour, minute = divmod(minutes, 60)
        slot = f"{hour:02d}:{minute:02d}"

        start = booking_start(day, slot)

        if slot in occupied or start <= now:
            continue

        end = start + timedelta(minutes=GAME_MINUTES)

        if end > booking_start(day, "23:00"):
            continue

        buttons.append([InlineKeyboardButton(
            text=f"🟢 {slot}–{end.strftime('%H:%M')}",
            callback_data=f"time:{day}:{slot}",
        )])

    buttons.append([InlineKeyboardButton(
        text="❌ Menyuga qaytish",
        callback_data="cancel",
    )])

    if len(buttons) == 1:
        await callback.message.answer(
            "Bu kunda bo'sh vaqt qolmagan.",
            reply_markup=InlineKeyboardMarkup(
                inline_keyboard=buttons
            ),
        )
        return

    await callback.message.answer(
        f"📅 Sana: {format_date(day)}\n"
        "Bo'sh vaqtni tanlang.\n"
        "⚽ Har bir o'yin 1 soat davom etadi.",
        reply_markup=InlineKeyboardMarkup(
            inline_keyboard=buttons
        ),
    )
# ==================== BRONNI SAQLASH ====================

@dp.callback_query(F.data.startswith("time:"))
async def make_booking(callback: CallbackQuery):
    await callback.answer()

    user = get_user(callback.from_user.id)

    if not user:
        await callback.message.answer(
            "Avval /start orqali ro'yxatdan o'ting."
        )
        return

    try:
        _, day, slot = callback.data.split(":", 2)
        chosen_day = date.fromisoformat(day)
        start = booking_start(day, slot)
    except ValueError:
        await callback.message.answer(
            "Sana yoki vaqt noto'g'ri. Qaytadan tanlang."
        )
        return

    if chosen_day not in available_dates():
        await callback.message.answer(
            "Bu sana uchun bron qilib bo'lmaydi."
        )
        return

    if (
        start.minute != 0
        or start.hour < 18
        or start.hour >= 23
        or start + timedelta(minutes=GAME_MINUTES)
        > booking_start(day, "23:00")
        or start <= datetime.now()
    ):
        await callback.message.answer(
            "Tanlangan vaqt noto'g'ri yoki o'tib ketgan."
        )
        return

    name, phone = user

    try:
        with sqlite3.connect(DB, timeout=10) as con:
            con.execute("BEGIN IMMEDIATE")

            existing = con.execute(
                """
                SELECT booking_time FROM bookings
                WHERE telegram_id = ? AND booking_date = ?
                """,
                (callback.from_user.id, day),
            ).fetchone()

            if existing:
                con.rollback()
                await callback.message.answer(
                    "❌ Siz bu kun uchun allaqachon bron qilgansiz:\n"
                    f"{format_booking(day, existing[0])}",
                    reply_markup=make_menu(),
                )
                return

            con.execute(
                """
                INSERT INTO bookings
                (telegram_id, booking_date, booking_time)
                VALUES (?, ?, ?)
                """,
                (callback.from_user.id, day, slot),
            )
            con.commit()

    except sqlite3.IntegrityError:
        await callback.message.answer(
            "❌ Bu vaqtni boshqa foydalanuvchi band qildi "
            "yoki siz shu kunga bron qilib bo'lgansiz.\n"
            "Iltimos, boshqa vaqtni tanlang.",
            reply_markup=make_menu(),
        )
        return
    end = start + timedelta(minutes=GAME_MINUTES)

    await callback.message.answer(
        "✅ BRON MUVAFFAQIYATLI!\n\n"
        f"👤 Ism: {name}\n"
        f"📞 Telefon: {phone}\n"
        f"📅 Sana: {format_date(day)}\n"
        f"🕒 Vaqt: {slot}–{end.strftime('%H:%M')}\n"
        "⚽ Davomiyligi: 1 soat\n\n"
        "❗ Bekor qilish muddati o'yin boshlanishidan "
        "3 soat oldingacha.\n"
        "🔔 O'yindan 20 daqiqa oldin eslatma yuboriladi.",
        reply_markup=make_menu(),
    )

    for member_id in get_members():
        if member_id == callback.from_user.id:
            continue

        try:
            await bot.send_message(
                member_id,
                "⚽ YANGI BRON!\n\n"
                f"👤 Ism: {name}\n"
                f"📞 Telefon: {phone}\n"
                f"📅 Sana: {format_date(day)}\n"
                f"🕒 Vaqt: {slot}–{end.strftime('%H:%M')}",
            )
        except Exception:
            pass


# ==================== MENYUGA QAYTISH ====================

@dp.callback_query(F.data == "cancel")
async def cancel_menu(callback: CallbackQuery):
    await callback.answer("Menyu.")
    await callback.message.answer(
        "Asosiy menyu:", reply_markup=make_menu()
    )


# ==================== BRONLARIM ====================

@dp.message(F.text == "📋 Bronlarim")
async def my_bookings(message: Message):
    today = date.today()
    now = datetime.now()

    with sqlite3.connect(DB) as con:
        rows = con.execute(
            """
            SELECT id, booking_date, booking_time
            FROM bookings
            WHERE telegram_id = ?
            ORDER BY booking_date, booking_time
            """,
            (message.from_user.id,),
        ).fetchall()

    # O'tib ketgan kunlarni ko'rsatmaymiz.
    # Bugungi bronlar vaqtiga qarab ko'rsatiladi:
    # boshlanish vaqti o'tgan bronlar ham chiqarilmaydi.
    active_rows = []

    for booking_id, day, slot in rows:
        start = booking_start(day, slot)

        if start.date() > today or (
            start.date() == today and start > now
        ):
            active_rows.append((booking_id, day, slot))

    if not active_rows:
        await message.answer(
            "📋 Sizda kelgusi bronlar yo'q.",
            reply_markup=make_menu(),
        )
        return

    buttons = []
    lines = ["📋 SIZNING BRONLARINGIZ:\n"]

    for booking_id, day, slot in active_rows:
        start = booking_start(day, slot)
        end = start + timedelta(minutes=GAME_MINUTES)

        lines.append(
            f"⚽ {format_date(day)}\n"
            f"🕒 {slot}–{end.strftime('%H:%M')}"
        )

        cutoff = start - timedelta(hours=CANCEL_HOURS)

        if now < start and now <= cutoff:
            buttons.append([InlineKeyboardButton(
                text=f"❌ Bekor qilish: {format_date(day)} {slot}",
                callback_data=f"delete:{booking_id}",
            )])
        elif now < start:
            lines.append("🔒 Bekor qilish muddati tugagan.")

        lines.append("")

    markup = (
        InlineKeyboardMarkup(inline_keyboard=buttons)
        if buttons else None
    )

    await message.answer(
        "\n".join(lines),
        reply_markup=markup,
    )


# ==================== BRONNI BEKOR QILISH ====================

@dp.callback_query(F.data.startswith("delete:"))
async def delete_booking(callback: CallbackQuery):
    await callback.answer()

    try:
        booking_id = int(callback.data.split(":", 1)[1])
    except ValueError:
        await callback.message.answer("Bron raqami noto'g'ri.")
        return

    with sqlite3.connect(DB) as con:
        row = con.execute(
            """
            SELECT b.telegram_id, b.booking_date, b.booking_time,
                   u.full_name
            FROM bookings b
            JOIN users u ON u.telegram_id = b.telegram_id
            WHERE b.id = ?
            """,
            (booking_id,),
        ).fetchone()

        if not row:
            await callback.message.answer(
                "Bu bron topilmadi yoki allaqachon bekor qilingan."
            )
            return

        owner_id, day, slot, name = row

        if owner_id != callback.from_user.id:
            await callback.message.answer(
                "❌ Siz boshqa odamning bronini bekor qila olmaysiz."
            )
            return

        start = booking_start(day, slot)
        cutoff = start - timedelta(hours=CANCEL_HOURS)
        now = datetime.now()

        if now >= start:
            await callback.message.answer(
                "❌ O'yin vaqti o'tgan. Bronni bekor qilib bo'lmaydi."
            )
            return

        if now > cutoff:
            await callback.message.answer(
                "❌ Bekor qilish muddati tugagan!\n\n"
                f"🕒 O'yin boshlanishi: {slot}\n"
                f"⏰ Oxirgi muddat: {cutoff.strftime('%H:%M')}\n"
                "Bronni faqat o'yin boshlanishidan "
                "kamida 3 soat oldin bekor qilish mumkin."
            )
            return

        deleted = con.execute(
            """
            DELETE FROM bookings
            WHERE id = ? AND telegram_id = ?
            """,
            (booking_id, callback.from_user.id),
        ).rowcount

        if not deleted:
            await callback.message.answer(
                "Bron bekor qilinmadi. Qayta tekshirib ko'ring."
            )
            return

    await callback.message.answer(
        "✅ BRON BEKOR QILINDI!\n\n"
        f"📅 Sana: {format_date(day)}\n"
        f"🕒 Vaqt: {slot}\n"
        "Bo'shatilgan vaqtni boshqa a'zo bron qilishi mumkin.",
        reply_markup=make_menu(),
    )
    end = booking_end(day, slot)

    for member_id in get_members():
        try:
            await bot.send_message(
                member_id,
                "❌ BRON BEKOR QILINDI!\n\n"
                f"👤 {name}\n"
                f"📅 Sana: {format_date(day)}\n"
                f"🕒 O'yin vaqti: {slot}–{end.strftime('%H:%M')}\n"
                f"📢 {name} {format_date(day)} kuni soat "
                f"{slot} dagi o'yinni bekor qildi.",
            )
        except Exception:
            pass


# ==================== ESLATMA ====================

async def reminder_loop():
    while True:
        now = datetime.now()

        with sqlite3.connect(DB) as con:
            rows = con.execute(
                """
                SELECT id, telegram_id, booking_date, booking_time
                FROM bookings
                WHERE reminded = 0
                """
            ).fetchall()

        for booking_id, user_id, day, slot in rows:
            try:
                start = booking_start(day, slot)
            except ValueError:
                continue

            reminder_time = start - timedelta(
                minutes=REMINDER_MINUTES
            )

            if reminder_time <= now < start:
                try:
                    await bot.send_message(
                        user_id,
                        "🔔 ESLATMA!\n\n"
                        "Futbol o'yiningiz 20 daqiqadan keyin boshlanadi.\n"
                        f"📅 Sana: {format_date(day)}\n"
                        f"🕒 Vaqt: {slot}\n"
                        "⚽ Davomiyligi: 1 soat",
                    )

                    with sqlite3.connect(DB) as con:
                        con.execute(
                            """
                            UPDATE bookings
                            SET reminded = 1
                            WHERE id = ?
                            """,
                            (booking_id,),
                        )
                except Exception:
                    pass

            elif now >= start:
                with sqlite3.connect(DB) as con:
                    con.execute(
                        """
                        UPDATE bookings SET reminded = 1
                        WHERE id = ?
                        """,
                        (booking_id,),
                    )

        await asyncio.sleep(30)


# ==================== BOTNI ISHGA TUSHIRISH ====================

async def main():
    database()
    print("Ittifoq Stadion bot ishga tushmoqda...")

    asyncio.create_task(reminder_loop())

    try:
        await dp.start_polling(bot)
    finally:
        await bot.session.close()


if __name__ == "__main__":
    asyncio.run(main())


