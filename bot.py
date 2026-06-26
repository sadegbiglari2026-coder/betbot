import logging
import asyncio
import random
import sqlite3
import re
import os
import shutil
from datetime import datetime, timedelta

# 📚 کتابخانه‌های اصلی ربات (Aiogram 3.x & Telethon)
from aiogram import Bot, Dispatcher, types, BaseMiddleware
from aiogram.enums import ParseMode
from aiogram.filters import Command
from aiogram.utils.keyboard import ReplyKeyboardBuilder, InlineKeyboardBuilder
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup

from telethon import TelegramClient, events

# 🚦 تنظیمات لاگ سیستم برای عیب‌یابی سریع در ترمینال و فایل امنیتی
logging.basicConfig(
    level=logging.INFO, 
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler("bot.log", encoding="utf-8"),
        logging.StreamHandler()
    ]
)

# ⚙️ --- توکن‌ها و اطلاعات متغیر ربات شرط‌بندی داگز ---
BOT_TOKEN = "8898759864:AAHOLElGQ6J0g63PBy2ZCqsji3NE42W6b3g"
ADMIN_ID = 7212982702
CHANNEL_LINK = "https://t.me/WinDogs_Channel"
GROUP_LINK = "https://t.me/WinDogs_Chat"
MANUAL_GROUP_LINK = "https://t.me/+kuUt_B_5qxQyYzU8"

# 🔑 اطلاعات API اکانت جهت اتصال یوزربات ادمین
API_ID = 36975525
API_HASH = "162688c501ae349c56c85984e5ed6257"

bot = Bot(token=BOT_TOKEN)
dp = Dispatcher(storage=MemoryStorage())

SESSION_NAME = 'windogs_permanent_session_v3'
client = TelegramClient(SESSION_NAME, API_ID, API_HASH, connection_retries=None, auto_reconnect=True)

# 🚦 وضعیت‌های ماشین حالت ربات (FSM)
class BotStates(StatesGroup):
    deposit_amount = State()
    withdraw_amount = State()
    waiting_for_content = State()
    donation_create_type = State()
    donation_create_photo = State()
    donation_create_text = State()
    donation_create_amounts = State()
    donation_edit_text = State()
    donation_edit_amounts = State()
    donation_wait_delete_confirm = State()
    waiting_for_broadcast = State()

# 🗄️ --- ساختار پایدار دیتابیس (SQLite) ---
DB_NAME = 'windogs_v2.db'
BACKUP_DIR = 'backup'
db_lock = asyncio.Lock()

def init_db():
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()
    
    cursor.execute('''CREATE TABLE IF NOT EXISTS users (
        user_id INTEGER PRIMARY KEY, 
        username TEXT, 
        balance REAL DEFAULT 0.0,
        wins INTEGER DEFAULT 0, 
        losses INTEGER DEFAULT 0, 
        join_date TEXT,
        win_rate_boost INTEGER DEFAULT 50,
        tournament_wins INTEGER DEFAULT 0,
        referred_by INTEGER DEFAULT NULL,
        is_banned INTEGER DEFAULT 0
    )''')
    
    cursor.execute('''CREATE TABLE IF NOT EXISTS games (
        game_id INTEGER PRIMARY KEY AUTOINCREMENT, 
        creator_id INTEGER, 
        amount REAL, 
        msg_id INTEGER, 
        status TEXT DEFAULT 'open'
    )''')
    
    cursor.execute('''CREATE TABLE IF NOT EXISTS used_receipts (
        receipt_key TEXT PRIMARY KEY,
        timestamp TEXT
    )''')
    
    cursor.execute('''CREATE TABLE IF NOT EXISTS settings (
        key TEXT PRIMARY KEY, 
        value TEXT
    )''')
    
    cursor.execute('''CREATE TABLE IF NOT EXISTS forced_channels (
        channel_id TEXT PRIMARY KEY, 
        button_name TEXT
    )''')

    cursor.execute('''CREATE TABLE IF NOT EXISTS system_admins (
        user_id INTEGER PRIMARY KEY
    )''')

    cursor.execute('''CREATE TABLE IF NOT EXISTS locked_buttons (
        button_name TEXT PRIMARY KEY
    )''')

    cursor.execute('''CREATE TABLE IF NOT EXISTS donations (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        photo_id TEXT DEFAULT NULL,
        text TEXT,
        amounts TEXT,
        status TEXT DEFAULT 'active',
        collected REAL DEFAULT 0.0
    )''')

    cursor.execute('''CREATE TABLE IF NOT EXISTS donation_history (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        donation_id INTEGER,
        user_id INTEGER,
        amount REAL,
        timestamp TEXT
    )''')

    cursor.execute('''CREATE TABLE IF NOT EXISTS logs (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER,
        action TEXT,
        amount REAL,
        target_id INTEGER,
        timestamp TEXT
    )''')
    
    cursor.execute('''CREATE TABLE IF NOT EXISTS user_cooldowns (
        user_id INTEGER PRIMARY KEY,
        last_deposit TEXT,
        last_withdraw TEXT
    )''')
    
    defaults = [
        ('tax_percent', '15'),
        ('transfer_tax', '10.0'),
        ('maintenance', 'off'),
        ('deposit_status', 'on'),
        ('total_tax_earned', '0.0'),
        ('test_mode', 'off'),
        ('min_withdraw', '50.0'),
        ('start_text', '💎🐶 به WinDogs خوش آمدید!\n\n🎮 بازی کنید، رقابت کنید و DOGS برنده شوید.\n\n👇 از منوی زیر گزینه موردنظر خود را انتخاب کنید.'),
        ('start_photo', ''),
        ('betting_status', 'on'),
        ('min_bet', '50.0'),
        ('referral_status', 'on'),
        ('referral_reward', '50.0'),
        ('referral_text', '🎁 دوستان خود را دعوت کنید و جایزه بگیرید!'),
        ('referral_photo', ''),
        ('referral_notif', '🎉 تبریک!\n\n👥 یک زیرمجموعه جدید با موفقیت به مجموعه شما اضافه شد.\n\n🎁 پاداش دعوت به حساب شما واریز شد.\n\n💰 برای مشاهده آمار دعوت‌ها به بخش «👥 زیرمجموعه گیری» مراجعه کنید.'),
        ('support_text', '🎧💎 پشتیبانی WinDogs\n\n❓ نیاز به راهنمایی داری?\n\n💰 واریز و برداشت\n🎮 بازی‌ها و مسابقات\n⚙️ مشکلات و گزارش‌ها\n\n⚡ پاسخگویی سریع و پیگیری تا حل کامل مشکل.'),
        ('support_photo', ''),
        ('help_text', '📚 راهنمای استفاده از WinDogs\n\n━━━━━━━━━━━━━━\n\n🎮 شروع شرط‌بندی\n\nوارد گروه شوید و دستور زیر را ارسال کنید:\n\n🔹 شرطبندی 100\n\n💰 عدد وارد شده مبلغ شرط شماست. پس از ورود نفر دوم، برنده به صورت خودکار مشخص می‌شود.\n\n━━━━━━━━━━━━━━\n\n💎 افزایش موجودی\n\nروی «📥 افزایش موجودی» بزنید، مبلغ موردنظر را وارد کرده و پس از انتقال DOGS روی «✅ تایید انتقال» کلیک کنید.\n\n━━━━━━━━━━━━━━\n\n📤 برداشت موجودی\n\nروی «📤 برداشت موجودی» بزنید و مقدار موردنظر را وارد کنید تا DOGS به کیف پول شما ارسال شود.\n\n⚠️ حداقل برداشت توسط مدیریت تعیین می‌شود.\n\n━━━━━━━━━━━━━━\n\n🎲 نحوه تعیین برنده\n\nتمامی بازی‌ها کاملاً سیستمی و عادلانه انجام می‌شوند و همه کاربران شانس یکسانی برای برنده شدن دارند.\n\n━━━━━━━━━━━━━━\n\n📞 پشتیبانی\n\nدر صورت بروز هرگونه مشکل یا سوال، از بخش «📞 پشتیبانی» با تیم پشتیبانی در ارتباط باشید.\n\n💎 آرزوی موفقیت و بردهای بزرگ برای شما!\n━━━━━━━━━━━━━━\n🐶 WinDogs'),
        ('help_photo', ''),
        ('betpage_text', '🎮 شروع بازی\n\n🔹 شرطبندی [مبلغ]\n\n💰 مبلغ شرط را به دلخواه وارد کنید.\n\n🔥 منتظر پیوستن حریف بمانید.\n🏆 برنده به صورت خودکار مشخص می‌شود.'),
        ('betpage_photo', ''),
        ('tourbanner_photo', ''),
        ('depositbanner_photo', ''),
        ('walletbanner_photo', ''),
        ('withdrawbanner_photo', ''),
        ('tournament_status', 'off'),
        ('tournament_btn_name', '🏆 تورنومنت'),
        ('tournament_off_msg', '🏆 تورنومنت فعلاً غیرفعال است.'),
        ('tournament_desc', '🎁 جوایز حداکثر 24 ساعت پس از پایان تورنومنت واریز می‌شوند.'),
        ('tournament_winners_count', '10'),
        ('tournament_prizes', '1000 700 500 300 250 200 150 100 100 100'),
        ('tournament_end_time', '2026-07-01 00:00'),
        ('tournament_paid_status', 'no'),
        ('withdraw_limit_count', '0'),
        ('withdraw_limit_amount', '0'),
        ('withdraw_mode', 'auto'),
        ('deposit_cooldown_min', '0'),
        ('withdraw_cooldown_min', '0')
    ]
    for key, val in defaults:
        cursor.execute("INSERT OR IGNORE INTO settings (key, value) VALUES (?, ?)", (key, val))
    
    cursor.execute("INSERT OR IGNORE INTO forced_channels (channel_id, button_name) VALUES ('https://t.me/WinDogs_Channel', '📢 کانال رسمی ما')")
    cursor.execute("INSERT OR IGNORE INTO forced_channels (channel_id, button_name) VALUES ('https://t.me/WinDogs_Chat', '👥 گروه رسمی ما')")
    
    conn.commit()
    conn.close()

def db_query(query, params=(), fetchone=False, fetchall=False, commit=False):
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()
    cursor.execute(query, params)
    res = None
    if fetchone: res = cursor.fetchone()
    if fetchall: res = cursor.fetchall()
    if commit: conn.commit()
    conn.close()
    return res

init_db()

# 🔁 --- سیستم بکاپ‌گیری چرخشی اختصاصی ---
async def cron_backup_system():
    if not os.path.exists(BACKUP_DIR):
        os.makedirs(BACKUP_DIR)
    while True:
        try:
            async with db_lock:
                backups = [os.path.join(BACKUP_DIR, f"backup_{i}.db") for i in range(1, 4)]
                if os.path.exists(backups[2]):
                    os.remove(backups[0])
                    os.rename(backups[1], backups[0])
                    os.rename(backups[2], backups[1])
                elif os.path.exists(backups[1]):
                    os.rename(backups[1], backups[0])
                    os.rename(backups[0], backups[1])
                
                target_backup = backups[2] if os.path.exists(backups[0]) and os.path.exists(backups[1]) else (backups[1] if os.path.exists(backups[0]) else backups[0])
                shutil.copy2(DB_NAME, target_backup)
                logging.info(f"[BACKUP] Safe rotation backup created: {target_backup}")
        except Exception as e:
            logging.error(f"[BACKUP ERROR] Rotation failed: {e}")
        await asyncio.sleep(1800)

def add_system_log(user_id, action, amount=0.0, target_id=None):
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    db_query("INSERT INTO logs (user_id, action, amount, target_id, timestamp) VALUES (?, ?, ?, ?, ?)",
             (user_id, action, amount, target_id, now), commit=True)
    logging.info(f"[LOG] {action} | User: {user_id} | Amount: {amount} | Target: {target_id}")

def is_user_admin(user_id: int) -> bool:
    if user_id == ADMIN_ID:
        return True
    res = db_query("SELECT user_id FROM system_admins WHERE user_id=?", (user_id,), fetchone=True)
    return True if res else False

def main_keyboard():
    btn_name_res = db_query("SELECT value FROM settings WHERE key='tournament_btn_name'", fetchone=True)
    btn_name = btn_name_res[0] if btn_name_res else "🏆 تورنومنت"
    locked_res = db_query("SELECT button_name FROM locked_buttons", fetchall=True)
    locked_buttons = [row[0] for row in locked_res]
    
    builder = ReplyKeyboardBuilder()
    if "🎮 شروع شرط‌بندی" not in locked_buttons:
        builder.row(types.KeyboardButton(text="🎮 شروع شرط‌بندی"))
        
    row_buttons = []
    if "📥 افزایش موجودی" not in locked_buttons:
        row_buttons.append(types.KeyboardButton(text="📥 افزایش موجودی"))
    if "📤 برداشت موجودی" not in locked_buttons:
        row_buttons.append(types.KeyboardButton(text="📤 برداشت موجودی"))
    if row_buttons:
        builder.row(*row_buttons)
        
    row_buttons2 = []
    if f"{btn_name}" not in locked_buttons:
        row_buttons2.append(types.KeyboardButton(text=f"{btn_name}"))
    if "🏦 کیف پول ربات" not in locked_buttons:
        row_buttons2.append(types.KeyboardButton(text="🏦 کیف پول ربات"))
    if row_buttons2:
        builder.row(*row_buttons2)
        
    row_buttons3 = []
    if "💡 نحوه استفاده" not in locked_buttons:
        row_buttons3.append(types.KeyboardButton(text="💡 نحوه استفاده"))
    if "📞 پشتیبانی" not in locked_buttons:
        row_buttons3.append(types.KeyboardButton(text="📞 پشتیبانی"))
    if row_buttons3:
        builder.row(*row_buttons3)
        
    return builder.as_markup(resize_keyboard=True)

async def check_forced_join(user_id: int) -> bool:
    test_mode = db_query("SELECT value FROM settings WHERE key='test_mode'", fetchone=True)[0]
    if test_mode == "on" and is_user_admin(user_id):
        return True
    if is_user_admin(user_id):
        return True
        
    channels = db_query("SELECT channel_id FROM forced_channels", fetchall=True)
    if not channels:
        return True
        
    for ch in channels:
        ch_id = ch[0]
        try:
            if ch_id.startswith("https://t.me/"):
                ch_id = "@" + ch_id.split("/")[-1]
            member = await bot.get_chat_member(chat_id=ch_id, user_id=user_id)
            if member.status in ['left', 'kicked', 'restricted']:
                return False
        except Exception:
            return False
    return True

def build_join_keyboard():
    builder = InlineKeyboardBuilder()
    channels = db_query("SELECT channel_id, button_name FROM forced_channels", fetchall=True)
    for ch in channels:
        url_format = ch[0]
        builder.row(types.InlineKeyboardButton(text=ch[1], url=url_format))
    builder.row(types.InlineKeyboardButton(text="✅ بررسی عضویت", callback_data="check_membership"))
    return builder.as_markup()

class ForcedJoinMiddleware(BaseMiddleware):
    async def __call__(self, handler, event: types.Update, data: dict):
        if isinstance(event, types.Message):
            user_id = event.from_user.id
            ban_check = db_query("SELECT is_banned FROM users WHERE user_id=?", (user_id,), fetchone=True)
            if ban_check and ban_check[0] == 1:
                if event.chat.type in ['private']:
                    await event.answer("🚫 حساب کاربری شما در ربات مسدود شده است و دسترسی به بخش‌های ربات را ندارید.")
                return
            if event.chat.type in ['group', 'supergroup']:
                return await handler(event, data)
                
            text = event.text or ""
            if text.startswith("/start") or is_user_admin(user_id):
                return await handler(event, data)
                
            if not await check_forced_join(user_id):
                await event.answer(
                    "⚠️ شما از کانال یا گروه رسمی ما خارج شده‌اید یا هنوز عضو نشده‌اید!\n\n"
                    "📢 برای استفاده از امکانات ربات و کارکرد دکمه‌ها، حتماً باید عضو کانال‌های زیر باشید.\n\n"
                    "👇 پس از عضویت کامل، روی دکمه «✅ بررسی عضویت» کلیک کنید.", reply_markup=build_join_keyboard()
                )
                return
        return await handler(event, data)

dp.message.outer_middleware(ForcedJoinMiddleware())

def get_tournament_countdown_string():
    end_time_str = db_query("SELECT value FROM settings WHERE key='tournament_end_time'", fetchone=True)[0]
    try:
        end_dt = datetime.strptime(end_time_str, "%Y-%m-%d %H:%M")
        now = datetime.now()
        if now >= end_dt:
            return "🏁 تورنومنت به پایان رسیده است!"
        diff = end_dt - now
        days = diff.days
        hours, remainder = divmod(diff.seconds, 3600)
        minutes, seconds = divmod(remainder, 60)
        return f"{days} روز {hours} ساعت {minutes} دقیقه {seconds} ثانیه"
    except Exception:
        return "تنظیم نشده یا نامعتبر"

# 🤖 --- هندلرهای دستورات و دکمه‌ها ---

@dp.message(Command("start"))
async def start_command_handler(message: types.Message, state: FSMContext):
    await state.clear()
    user_id = message.from_user.id
    username = f"@{message.from_user.username}" if message.from_user.username else "بدون آیدی"
    now_str = datetime.now().strftime("%Y/%m/%d")
    
    start_args = message.text.split()
    referred_by = None
    if len(start_args) > 1 and start_args[1].isdigit():
        referred_by = int(start_args[1])
        if referred_by == user_id:
            referred_by = None

    async with db_lock:
        user_exists = db_query("SELECT user_id FROM users WHERE user_id=?", (user_id,), fetchone=True)
        if not user_exists:
            db_query("INSERT INTO users (user_id, username, join_date, referred_by) VALUES (?, ?, ?, ?)", (user_id, username, now_str, referred_by), commit=True)
            add_system_log(user_id, "REGISTER", 0.0, referred_by)
            if referred_by:
                ref_status = db_query("SELECT value FROM settings WHERE key='referral_status'", fetchone=True)[0]
                if ref_status == "on":
                    reward = float(db_query("SELECT value FROM settings WHERE key='referral_reward'", fetchone=True)[0])
                    db_query("UPDATE users SET balance = balance + ? WHERE user_id=?", (reward, referred_by), commit=True)
                    add_system_log(referred_by, "REFERRAL_REWARD", reward, user_id)
                    notif_text = db_query("SELECT value FROM settings WHERE key='referral_notif'", fetchone=True)[0]
                    try: await bot.send_message(referred_by, notif_text)
                    except Exception: pass
        else:
            db_query("UPDATE users SET username=? WHERE user_id=?", (username, user_id), commit=True)
    
    m_status = db_query("SELECT value FROM settings WHERE key='maintenance'", fetchone=True)[0]
    if m_status == "on" and not is_user_admin(user_id):
        await message.answer("🛠️ ربات در حال حاضر در دست تعمیر و بروزرسانی می‌باشد. لطفاً بعداً تلاش کنید.")
        return

    start_msg_text = db_query("SELECT value FROM settings WHERE key='start_text'", fetchone=True)[0]
    start_photo = db_query("SELECT value FROM settings WHERE key='start_photo'", fetchone=True)[0]
   
    if await check_forced_join(user_id):
        if start_photo:
            await message.answer_photo(photo=start_photo, caption=start_msg_text, reply_markup=main_keyboard())
        else:
            await message.answer(start_msg_text, reply_markup=main_keyboard())
    else:
        await message.answer(
            "💎💎 به WinDogs خوش آمدید! 💎💎\n\n"
            "📢 برای استفاده از امکانات ربات، ابتدا در کانال و گروه رسمی ما عضو شوید.\n\n"
            "👇 پس از عضویت، روی دکمه «✅ بررسی عضویت» کلیک کنید تا وارد ربات شوید.", reply_markup=build_join_keyboard()
        )

@dp.callback_query(lambda c: c.data == "check_membership")
async def check_membership_callback(callback: types.CallbackQuery):
    if await check_forced_join(callback.from_user.id):
        await callback.message.delete()
        start_msg_text = db_query("SELECT value FROM settings WHERE key='start_text'", fetchone=True)[0]
        start_photo = db_query("SELECT value FROM settings WHERE key='start_photo'", fetchone=True)[0]
        if start_photo:
            await callback.message.answer_photo(photo=start_photo, caption=start_msg_text, reply_markup=main_keyboard())
        else:
            await callback.message.answer(start_msg_text, reply_markup=main_keyboard())
    else:
        await callback.answer("❌ شما هنوز در تمام کانال‌ها یا گروه رسمی ما عضو نشده‌اید!", show_alert=True)

@dp.message(lambda message: message.text and message.text == (db_query("SELECT value FROM settings WHERE key='tournament_btn_name'", fetchone=True) or ["🏆 تورنومنت"])[0])
async def user_tournament_display_handler(message: types.Message):
    t_status = db_query("SELECT value FROM settings WHERE key='tournament_status'", fetchone=True)[0]
    if t_status == "off" and not is_user_admin(message.from_user.id):
        off_msg = db_query("SELECT value FROM settings WHERE key='tournament_off_msg'", fetchone=True)[0]
        await message.answer(off_msg)
        return

    btn_name = db_query("SELECT value FROM settings WHERE key='tournament_btn_name'", fetchone=True)[0]
    desc = db_query("SELECT value FROM settings WHERE key='tournament_desc'", fetchone=True)[0]
    winners_count = int(db_query("SELECT value FROM settings WHERE key='tournament_winners_count'", fetchone=True)[0])
    prizes_str = db_query("SELECT value FROM settings WHERE key='tournament_prizes'", fetchone=True)[0].split()
    tour_photo = db_query("SELECT value FROM settings WHERE key='tourbanner_photo'", fetchone=True)[0]
    
    top_users = db_query("SELECT user_id, username, tournament_wins FROM users ORDER BY tournament_wins DESC, user_id ASC", fetchall=True)
    total_participants = len(top_users)
    
    medals = ["🥇", "🥈", "🥉", "4️⃣", "5️⃣", "6️⃣", "7️⃣", "8️⃣", "9️⃣", "🔟"]
    leaderboard_text = ""
    for i, user in enumerate(top_users[:10]):
        medal = medals[i] if i < len(medals) else f"{i+1}️"
        u_name = user[1].replace("@", "") if user[1] and user[1] != "بدون آیدی" else f"کاربر {user[0]}"
        leaderboard_text += f"{medal} {u_name} — {user[2]} برد\n"
        
    user_rank = 0
    user_t_wins = 0
    for idx, user in enumerate(top_users):
        if user[0] == message.from_user.id:
            user_rank = idx + 1
            user_t_wins = user[2]
            break
            
    prizes_text = ""
    medal_titles = ["اول", "دوم", "سوم", "چهارم", "پنجم", "ششم", "هفتم", "هشتم", "نهم", "دهم"]
    medal_icons = ["🥇", "🥈", "🥉", "🔹", "🔹", "🔹", "🔹", "🔹", "🔹", "🔹"]
    for j in range(min(winners_count, len(prizes_str))):
        if j < len(medal_titles):
            prizes_text += f"{medal_icons[j]} نفر {medal_titles[j]}: {prizes_str[j]} DOGS\n"

    countdown = get_tournament_countdown_string()
    
    final_response = (
        f"{btn_name}\n\n"
        f"🏅 10 نفر برتر\n"
        f"{leaderboard_text}\n"
        f"━━━━━━━━━━━━━━\n\n"
        f"📍 رتبه شما: #{user_rank} از {total_participants} نفر\n\n"
        f"🏅 بردهای شما: {user_t_wins}\n\n"
        f"━━━━━━━━━━━━━━\n\n"
        f"🎁 تعداد برندگان: {winners_count} نفر\n\n"
        f"{prizes_text}\n"
        f"━━━━━━━━━━━━━━\n\n"
        f"⏳ پایان تورنومنت:\n"
        f"{countdown}\n\n"
        f"📝 توضیحات:\n\n"
        f"{desc}"
    )
    if tour_photo:
        await message.answer_photo(photo=tour_photo, caption=final_response)
    else:
        await message.answer(final_response)

@dp.message(lambda message: message.text == "🎮 شروع شرط‌بندی")
async def start_betting_button(message: types.Message, state: FSMContext):
    await state.clear()
    if not await check_forced_join(message.from_user.id): return
    builder = InlineKeyboardBuilder()
    builder.row(types.InlineKeyboardButton(text="ورود به گروه", url="https://t.me/WinDogs_Chat"))
    
    min_b_val = float(db_query("SELECT value FROM settings WHERE key='min_bet'", fetchone=True)[0])
    betpage_text = db_query("SELECT value FROM settings WHERE key='betpage_text'", fetchone=True)[0]
    betpage_photo = db_query("SELECT value FROM settings WHERE key='betpage_photo'", fetchone=True)[0]
    
    full_text = f"{betpage_text}\n\n📌 حداقل مبلغ مجاز بازی: {min_b_val:.1f} DOGS"
    
    if betpage_photo:
        await message.answer_photo(photo=betpage_photo, caption=full_text, reply_markup=builder.as_markup())
    else:
        await message.answer(full_text, reply_markup=builder.as_markup())

@dp.message(lambda message: message.text == "📥 افزایش موجودی")
async def deposit_button_handler(message: types.Message, state: FSMContext):
    await state.clear()
    user_id = message.from_user.id
    
    dep_cooldown = int(db_query("SELECT value FROM settings WHERE key='deposit_cooldown_min'", fetchone=True)[0])
    if dep_cooldown > 0:
        cooldown_data = db_query("SELECT last_deposit FROM user_cooldowns WHERE user_id=?", (user_id,), fetchone=True)
        if cooldown_data and cooldown_data[0]:
            last_dep_time = datetime.strptime(cooldown_data[0], "%Y-%m-%d %H:%M:%S")
            allowed_time = last_dep_time + timedelta(minutes=dep_cooldown)
            now = datetime.now()
            if now < allowed_time:
                remaining_seconds = int((allowed_time - now).total_seconds())
                await message.answer(
                    f"⚠️ برای جلوگیری از اختلال و اسپم، هر {dep_cooldown} دقیقه یک‌بار می‌توانید افزایش موجودی انجام دهید.\n\n"
                    f"⏳ زمان باقی‌مانده شما تا استفاده دوباره از این دکمه: **{remaining_seconds}** ثانیه"
                )
                return

    status = db_query("SELECT value FROM settings WHERE key='deposit_status'", fetchone=True)[0]
    if status == "off" and not is_user_admin(user_id):
        await message.answer("⚠️ بخش افزایش موجودی در حال حاضر در حال بروزرسانی است...")
        return
    builder = InlineKeyboardBuilder()
    builder.row(types.InlineKeyboardButton(text="لغو ❌", callback_data="back_to_main"))
    
    deposit_photo = db_query("SELECT value FROM settings WHERE key='depositbanner_photo'", fetchone=True)[0]
    text_content = "💎🐶 برای شارژ حساب، مقدار DOGS موردنظر جهت انتقال از Ultra Wallet را وارد کنید.\n\n💰 حداقل واریز مجاز: 50 DOGS\n\n🔢 مثلا:\n100"
    
    if deposit_photo:
        await message.answer_photo(photo=deposit_photo, caption=text_content, reply_markup=builder.as_markup())
    else:
        await message.answer(text_content, reply_markup=builder.as_markup())
    await state.set_state(BotStates.deposit_amount)

@dp.message(lambda message: message.text == "📤 برداشت موجودی")
async def withdraw_button_handler(message: types.Message, state: FSMContext):
    await state.clear()
    user_id = message.from_user.id
    
    wth_cooldown = int(db_query("SELECT value FROM settings WHERE key='withdraw_cooldown_min'", fetchone=True)[0])
    if wth_cooldown > 0:
        cooldown_data = db_query("SELECT last_withdraw FROM user_cooldowns WHERE user_id=?", (user_id,), fetchone=True)
        if cooldown_data and cooldown_data[0]:
            last_wth_time = datetime.strptime(cooldown_data[0], "%Y-%m-%d %H:%M:%S")
            allowed_time = last_wth_time + timedelta(minutes=wth_cooldown)
            now = datetime.now()
            if now < allowed_time:
                remaining_seconds = int((allowed_time - now).total_seconds())
                await message.answer(
                    f"⚠️ برای جلوگیری از اختلال و اسپم، هر {wth_cooldown} دقیقه یک‌بار می‌توانید برداشت موجودی انجام دهید.\n\n"
                    f"⏳ زمان باقی‌مانده شما تا استفاده دوباره از این دکمه: **{remaining_seconds}** ثانیه"
                )
                return

    limit_count = int(db_query("SELECT value FROM settings WHERE key='withdraw_limit_count'", fetchone=True)[0])
    limit_amount = float(db_query("SELECT value FROM settings WHERE key='withdraw_limit_amount'", fetchone=True)[0])
    
    today_str = datetime.now().strftime("%Y-%m-%d")
    
    if limit_count > 0:
        today_w_count = db_query("SELECT COUNT(*) FROM logs WHERE user_id=? AND action='WITHDRAW' AND timestamp LIKE ?", (user_id, f"{today_str}%"), fetchone=True)[0]
        if today_w_count >= limit_count:
            await message.answer(f"❌ حد مجاز تعداد برداشت روزانه شما ({limit_count} بار) به اتمام رسیده است.\n⏳ 24 ساعت دیگه دوباره فرصت برداشت داری 💰")
            return
            
    if limit_amount > 0:
        today_w_sum = db_query("SELECT SUM(amount) FROM logs WHERE user_id=? AND action='WITHDRAW' AND timestamp LIKE ?", (user_id, f"{today_str}%"), fetchone=True)[0] or 0.0
        if today_w_sum >= limit_amount:
            await message.answer(f"🚫❌ سقف برداشت‌های امروز ({today_w_sum}/{limit_amount}) پر شد\n⏳ 24 ساعت دیگه دوباره فرصت برداشت داری 💰")
            return

    res = db_query("SELECT balance FROM users WHERE user_id=?", (user_id,), fetchone=True)
    balance = res[0] if res else 0.0
    min_w = float(db_query("SELECT value FROM settings WHERE key='min_withdraw'", fetchone=True)[0])
    builder = InlineKeyboardBuilder()
    builder.row(types.InlineKeyboardButton(text="لغو ❌", callback_data="back_to_main"))
    
    withdraw_photo = db_query("SELECT value FROM settings WHERE key='withdrawbanner_photo'", fetchone=True)[0]
    text_content = f"📤💎 برداشت DOGS\n\n💰 موجودی شما: {balance:.1f} DOGS\n⚠️ حداقل برداشت: {min_w:.1f} DOGS\n\n🐶 مقدار DOGS موردنظر برای انتقال به Ultra Wallet خود را وارد کنید.\n\n🔢 مثال: 100"
    
    if withdraw_photo:
        await message.answer_photo(photo=withdraw_photo, caption=text_content, reply_markup=builder.as_markup())
    else:
        await message.answer(text_content, reply_markup=builder.as_markup())
    await state.set_state(BotStates.withdraw_amount)

@dp.message(BotStates.deposit_amount)
async def process_deposit_amount_input(message: types.Message, state: FSMContext):
    btn_name_res = db_query("SELECT value FROM settings WHERE key='tournament_btn_name'", fetchone=True)
    btn_name = btn_name_res[0] if btn_name_res else "🏆 تورنومنت"
    if message.text in ["🎮 شروع شرط‌بندی", "📥 افزایش موجودی", "📤 برداشت موجودی", "🏦 کیف پول ربات", "💡 نحوه استفاده", "📞 پشتیبانی", btn_name]:
        await state.clear()
        if message.text == "📥 افزایش موجودی": await deposit_button_handler(message, state)
        elif message.text == "📤 برداشت موجودی": await withdraw_button_handler(message, state)
        return

    clean_text = "".join(re.findall(r"\d+", message.text))
    if not clean_text:
        await message.answer("❌ لطفاً فقط مقدار عددی معتبر وارد کنید.")
        return
    amount = float(clean_text)
    if amount < 50:
        await message.answer("❌ حداقل مقدار واریز ۵۰ داگز است.")
        return
    await state.clear()
    builder = InlineKeyboardBuilder()
    builder.row(types.InlineKeyboardButton(text="✅ تایید انتقال", callback_data=f"instant_verify:{amount}"))
    builder.row(types.InlineKeyboardButton(text="💡 آموزش انتقال", callback_data="edu_transfer"))
    builder.row(types.InlineKeyboardButton(text="❌ لغو", callback_data="back_to_main"))
    
    await message.answer(
        "📥 درخواست شارژ حساب\n\n"
        f"💰 مبلغ: {amount:.1f} DOGS\n\n"
        "📋 دستور انتقال:\n"
        f"`Ultra {int(amount)} dogs @DogsSupport99`\n\n"
        "⚠️ پس از انتقال، روی «✅ تایید انتقال» بزنید.\n\n"
        "📖 اگر نحوه انتقال را بلد نیستید، روی «آموزش انتقال» کلیک کنید.", reply_markup=builder.as_markup(), parse_mode=ParseMode.MARKDOWN
    )

@dp.message(BotStates.withdraw_amount)
async def process_withdraw_amount_input(message: types.Message, state: FSMContext):
    btn_name_res = db_query("SELECT value FROM settings WHERE key='tournament_btn_name'", fetchone=True)
    btn_name = btn_name_res[0] if btn_name_res else "🏆 تورنومنت"
    if message.text in ["🎮 شروع شرط‌بندی", "📥 افزایش موجودی", "📤 برداشت موجودی", "🏦 کیف پول ربات", "💡 نحوه استفاده", "📞 پشتیبانی", btn_name]:
        await state.clear()
        if message.text == "📥 افزایش موجودی": await deposit_button_handler(message, state)
        elif message.text == "📤 برداشت موجودی": await withdraw_button_handler(message, state)
        return

    clean_text = "".join(re.findall(r"\d+", message.text))
    if not clean_text:
        await message.answer("❌ لطفاً فقط مقدار عددی معتبر وارد کنید.")
        return
    amount = float(clean_text)
    user_id = message.from_user.id
    min_w = float(db_query("SELECT value FROM settings WHERE key='min_withdraw'", fetchone=True)[0])
    
    async with db_lock:
        balance = db_query("SELECT balance FROM users WHERE user_id=?", (user_id,), fetchone=True)[0]
        
        if amount < min_w:
            await message.answer(f"❌ مقدار درخواستی کمتر از حداقل حد مجاز برداشت ({min_w:.1f} DOGS) است.")
            return
        if amount > balance:
            await message.answer("❌ موجودی حساب شما کافی نیست!")
            return
            
        await state.clear()
        db_query("UPDATE users SET balance = balance - ? WHERE user_id = ?", (amount, user_id), commit=True)
        db_query("INSERT OR REPLACE INTO user_cooldowns (user_id, last_deposit, last_withdraw) VALUES (?, (SELECT last_deposit FROM user_cooldowns WHERE user_id=?), ?)",
                 (user_id, user_id, datetime.now().strftime("%Y-%m-%d %H:%M:%S")), commit=True)
        add_system_log(user_id, "WITHDRAW", amount)
    
    username = f"@{message.from_user.username}" if message.from_user.username else f"{user_id}"
    w_mode = db_query("SELECT value FROM settings WHERE key='withdraw_mode'", fetchone=True)[0]
    
    if w_mode == "auto":
        try:
            await client.send_message(GROUP_LINK, f"Ultra {amount:.1f} dogs {username}")
        except Exception: pass
        await message.answer(
            "✅🎉 برداشت با موفقیت انجام شد\n\n"
            f"💰 مقدار {amount:.1f} DOGS از موجودی شما کسر شد.\n\n"
            "⚡ مبلغ با موفقیت به حساب Ultra Wallet شما واریز شد."
        )
    else:
        try:
            await client.send_message(MANUAL_GROUP_LINK, f"Ultra {amount:.1f} dogs {username}\n آیدی عددی: `{user_id}`")
        except Exception: pass
        await message.answer(
            "✅🎉 برداشت با موفقیت انجام شد\n\n"
            f"💰 مقدار {amount:.1f} DOGS از موجودی شما کسر شد.\n\n"
            "⚡ مبلغ در ساعات آینده به حساب Ultra Wallet شما واریز خواهد شد."
        )

dp.dashboard = True
@dp.callback_query(lambda c: c.data.startswith("instant_verify:"))
async def instant_verify_callback_handler(callback: types.CallbackQuery):
    amount = float(callback.data.split(":")[1])
    user_id = callback.from_user.id
    
    dep_cooldown = int(db_query("SELECT value FROM settings WHERE key='deposit_cooldown_min'", fetchone=True)[0])
    if dep_cooldown > 0:
        cooldown_data = db_query("SELECT last_deposit FROM user_cooldowns WHERE user_id=?", (user_id,), fetchone=True)
        if cooldown_data and cooldown_data[0]:
            last_dep_time = datetime.strptime(cooldown_data[0], "%Y-%m-%d %H:%M:%S")
            allowed_time = last_dep_time + timedelta(minutes=dep_cooldown)
            now = datetime.now()
            if now < allowed_time:
                remaining_seconds = int((allowed_time - now).total_seconds())
                await callback.answer(f"⏳ زمان باقی‌مانده: {remaining_seconds} thnyh", show_alert=True)
                builder = InlineKeyboardBuilder()
                builder.row(types.InlineKeyboardButton(text=f"⏳ تایید مجدد ({remaining_seconds}s)", callback_data=f"instant_verify:{amount}"))
                builder.row(types.InlineKeyboardButton(text="❌ لغو", callback_data="back_to_main"))
                try:
                    await callback.message.edit_reply_markup(reply_markup=builder.as_markup())
                except Exception: pass
                return

    found_valid_deposit = False
    actual_amount = amount
    user_fullname = callback.from_user.full_name.strip() if callback.from_user.full_name else ""
    user_username = callback.from_user.username.strip() if callback.from_user.username else ""
    
    try:
        # 🛠️ ورود مستقیم به چت UltraWallet_bot و خواندن کامل مکالمات جهت همگام‌سازی صددرصدی وضعیت پیام‌ها
        await client.get_dialogs()
        await client.send_read_acknowledge('UltraWallet_bot')
        
        async for msg in client.iter_messages('UltraWallet_bot', limit=20):
            msg_text = msg.raw_text if msg.raw_text else ""
            
            # 🛑 نادیده گرفتن قطعی پیام‌های هدیه گروهی طبق دستور شما
            if "هدیه" in msg_text or "dogs به کاربرای گروه هدیه دادید" in msg_text.lower():
                continue
                
            detected_amount = None
            detected_name = ""
            
            # 🔍 بررسی الگوی اول (پیام انگلیسی واریز ولت)
            if "added to your wallet by" in msg_text:
                pattern_en = r"🎉\s*([\d\.]+)\s*DOGS\s+added\s+to\s+your\s+wallet\s+by\s+(.+?)\s*\."
                match_en = re.search(pattern_en, msg_text)
                if match_en:
                    detected_amount = float(match_en.group(1))
                    detected_name = match_en.group(2).strip()
                    
            # 🔍 بررسی الگوی دوم (پیام فارسی واریز ولت)
            elif "توسط" in msg_text and "به ولت شما اضافه شد" in msg_text:
                pattern_fa = r"🎉\s*مقدار\s*([\d\.]+)\s*DOGS\s+توسط\s+(.+?)\s+به ولت شما اضافه شد\s*\."
                match_fa = re.search(pattern_fa, msg_text)
                if match_fa:
                    detected_amount = float(match_fa.group(1))
                    detected_name = match_fa.group(2).strip()

            # 🛠️ راستی‌آزمایی رسید و واریز وجه معتبر
            if detected_amount is not None:
                if detected_name == user_fullname or (user_username and user_username in detected_name) or (user_fullname in detected_name) or (detected_name in user_fullname):
                    receipt_key = f"ultra_receipt_{msg.id}"
                    is_used = db_query("SELECT receipt_key FROM used_receipts WHERE receipt_key=?", (receipt_key,), fetchone=True)
                    
                    if not is_used:
                        found_valid_deposit = True
                        actual_amount = detected_amount
                        db_query("INSERT INTO used_receipts (receipt_key, timestamp) VALUES (?, ?)", (receipt_key, datetime.now().strftime("%Y-%m-%d %H:%M:%S")), commit=True)
                        
                        # 🟢 ریپلای کردن علامت و حذف آنی پیام در الترا ولت جهت ابطال کامل رسید
                        try: 
                            await msg.reply("🟢")
                            await msg.delete()
                        except Exception as e:
                            logging.error(f"[TELETHON RECEIPT MANIPULATION ERROR] {e}")
                        break
                        
    except Exception as e: 
        logging.error(f"[TELETHON ITERATION ERROR] {e}")
        try:
            await client.send_message(GROUP_LINK, f"⚠️ **گزارش خطا در بخش بررسی واریز پایتون**\n\n❌ نوع خطا: `{type(e).__name__}`\n📝 جزئیات: `{str(e)}`\n\n📌 لطفاً اتصالات سشن یوزربات را بررسی کنید.")
        except Exception: pass

    if found_valid_deposit:
        await callback.answer()
        async with db_lock:
            db_query("UPDATE users SET balance = balance + ? WHERE user_id = ?", (actual_amount, user_id), commit=True)
            db_query("INSERT OR REPLACE INTO user_cooldowns (user_id, last_deposit, last_withdraw) VALUES (?, ?, (SELECT last_withdraw FROM user_cooldowns WHERE user_id=?))",
                     (user_id, datetime.now().strftime("%Y-%m-%d %H:%M:%S"), user_id), commit=True)
            add_system_log(user_id, "DEPOSIT", actual_amount)
        await callback.message.delete()
        await callback.message.answer(f"✅ واریز تایید شد! مقدار {actual_amount:.1f} DOGS فوراً به موجودی حساب شما افزوده شد.", reply_markup=main_keyboard())
    else:
        await callback.answer("❌ هیچ واریزی جدیدی یافت نشد!\nاگر واریز کرده‌اید لطفا چند ثانیه صبر کرده و مجدد بزنید. رسیدهای قدیمی باطل شده‌اند.", show_alert=True)

@dp.callback_query(lambda c: c.data == "edu_transfer")
async def edu_transfer_callback_handler(callback: types.CallbackQuery):
    await callback.answer()
    builder = InlineKeyboardBuilder()
    builder.row(types.InlineKeyboardButton(text="📢 ورود به گروه انتقال", url="https://t.me/WinDogs_Chat"))
    await callback.message.answer(
        "📖 آموزش انتقال DOGS\n\n"
        "🔹 دستور کپی‌شده پیام بالا را در گروه زیر ارسال کنید.\n\n"
        "⚠️ سپس به ربات بازگردید و روی «✅ تایید انتقال» بزنید.",
        reply_markup=builder.as_markup()
    )

@dp.message(lambda message: message.text == "🏦 کیف پول ربات")
async def wallet_display_handler(message: types.Message, state: FSMContext):
    await state.clear()
    user_id = message.from_user.id
    user_data = db_query("SELECT username, balance, wins, losses, join_date FROM users WHERE user_id=?", (user_id,), fetchone=True)
    if not user_data:
        username = f"@{message.from_user.username}" if message.from_user.username else "بدون آیدی"
        db_query("INSERT OR IGNORE INTO users (user_id, username, join_date) VALUES (?, ?, ?)", (user_id, username, "2026/06/14"), commit=True)
        user_data = (username, 0.0, 0, 0, "2026/06/14")
    username, balance, wins, losses, join_date = user_data
    total_games = wins + losses
    win_rate = int((wins / total_games) * 100) if total_games > 0 else 0
    
    wallet_photo = db_query("SELECT value FROM settings WHERE key='walletbanner_photo'", fetchone=True)[0]
    ref_status = db_query("SELECT value FROM settings WHERE key='referral_status'", fetchone=True)[0]
    builder = InlineKeyboardBuilder()
    if ref_status == "on":
        builder.row(types.InlineKeyboardButton(text="👥 زیرمجموعه گیری", callback_data="user_referral_panel"))
    
    text_content = (
        "💰 اطلاعات حساب شما\n"
        "━━━━━━━━━━━━━━\n\n"
        f"👤 نام کاربری: {username}\n"
        f"🆔 شناسه حساب: {user_id}\n"
        f"💎 موجودی فعلی: {balance:.1f} DOGS\n"
        f"🏆 تعداد برد: {wins}\n"
        f"❌ تعداد باخت: {losses}\n"
        f"📊 درصد برد: {win_rate}%\n"
        f"📅 تاریخ عضویت: {join_date}\n"
        "━━━━━━━━━━━━━━"
    )
    if wallet_photo:
        await message.answer_photo(photo=wallet_photo, caption=text_content, reply_markup=builder.as_markup())
    else:
        await message.answer(text_content, reply_markup=builder.as_markup())

@dp.callback_query(lambda c: c.data == "user_referral_panel")
async def user_referral_panel_callback(callback: types.CallbackQuery):
    ref_status = db_query("SELECT value FROM settings WHERE key='referral_status'", fetchone=True)[0]
    if ref_status == "off":
        await callback.answer("❌ این بخش توسط مدیریت غیرفعال شده است.", show_alert=True)
        return
        
    await callback.answer()
    user_id = callback.from_user.id
    ref_text = db_query("SELECT value FROM settings WHERE key='referral_text'", fetchone=True)[0]
    ref_photo = db_query("SELECT value FROM settings WHERE key='referral_photo'", fetchone=True)[0]
    
    bot_info = await bot.get_me()
    ref_link = f"https://t.me/{bot_info.username}?start={user_id}"
    ref_count = db_query("SELECT COUNT(*) FROM users WHERE referred_by=?", (user_id,), fetchone=True)[0]
    
    final_text = (
        f"{ref_text}\n\n"
        f"📊 تعداد کل زیرمجموعه‌های شما: {ref_count} نفر\n"
        f"━━━━━━━━━━━━━━\n"
        f"🔗 لینک اختصاصی شما برای زیر مجموعه گیری :\n"
        f"{ref_link}"
    )
    if ref_photo:
        await callback.message.answer_photo(photo=final_text)
    else:
        await callback.message.answer(final_text)

@dp.message(lambda message: message.text == "💡 نحوه استفاده")
async def help_instruction_handler(message: types.Message):
    help_text_val = db_query("SELECT value FROM settings WHERE key='help_text'", fetchone=True)[0]
    help_photo = db_query("SELECT value FROM settings WHERE key='help_photo'", fetchone=True)[0]
    if help_photo:
        await message.answer_photo(photo=help_photo, caption=help_text_val)
    else:
        await message.answer(help_text_val)

@dp.message(lambda message: message.text == "📞 پشتیبانی")
async def support_instruction_handler(message: types.Message):
    support_text_val = db_query("SELECT value FROM settings WHERE key='support_text'", fetchone=True)[0]
    support_photo = db_query("SELECT value FROM settings WHERE key='support_photo'", fetchone=True)[0]
    builder = InlineKeyboardBuilder()
    builder.row(types.InlineKeyboardButton(text="پشتیبانی رسمی", url="https://t.me/MR_BiGLaRI19"))
    if support_photo:
        await message.answer_photo(photo=support_photo, caption=support_text_val, reply_markup=builder.as_markup())
    else:
        await message.answer(support_text_val, reply_markup=builder.as_markup())

@dp.callback_query(lambda c: c.data == "back_to_main")
async def back_to_main_menu_callback(callback: types.CallbackQuery, state: FSMContext):
    await callback.answer()
    await callback.message.delete()
    start_msg_text = db_query("SELECT value FROM settings WHERE key='start_text'", fetchone=True)[0]
    start_photo = db_query("SELECT value FROM settings WHERE key='start_photo'", fetchone=True)[0]
    if start_photo:
        await callback.message.answer_photo(photo=start_photo, caption=start_msg_text, reply_markup=main_keyboard())
    else:
        await callback.message.answer(start_msg_text, reply_markup=main_keyboard())

@dp.message(lambda message: message.text and "موجودی" in message.text and not message.text.startswith("انتقال") and not message.text.startswith("/"))
async def check_user_balance_text_cmd(message: types.Message):
    res = db_query("SELECT balance FROM users WHERE user_id=?", (message.from_user.id,), fetchone=True)
    balance = res[0] if res else 0.0
    username = f"@{message.from_user.username}" if message.from_user.username else f"{message.from_user.id}"
    await message.reply(f"👤 کاربر: {username}\n💰 موجودی فعلی: {balance:.1f} DOGS")

@dp.message(lambda message: message.text and "انتقال موجودی" in message.text)
async def process_wallet_transfer_handler(message: types.Message):
    text_clean = message.text.strip()
    parts = text_clean.split()
    try:
        idx = parts.index("موجودی")
        if idx + 1 < len(parts): amount_str = parts[idx + 1]
        else: return
    except ValueError: return

    sender_id = message.from_user.id
    fix_tax = float(db_query("SELECT value FROM settings WHERE key='transfer_tax'", fetchone=True)[0])
    try: amount = float(amount_str)
    except ValueError: return
        
    target_id = None
    if len(parts) > idx + 2 and parts[idx + 2].isdigit():
        target_id = int(parts[idx + 2])
    elif message.reply_to_message:
        target_id = message.reply_to_message.from_user.id
            
    if not target_id or amount <= 0 or sender_id == target_id: return
        
    async with db_lock:
        sender_bal = db_query("SELECT balance FROM users WHERE user_id=?", (sender_id,), fetchone=True)[0]
        if sender_bal < (amount + fix_tax):
            await message.reply(f"❌ موجودی شما کافی نیست! هزینه کل به همراه کارمزد انتقال ({fix_tax:.1f}) برابر با {amount + fix_tax:.1f} DOGS می‌باشد.")
            return
            
        db_query("INSERT OR IGNORE INTO users (user_id, username, join_date) VALUES (?, 'کاربر گپ', '2026/06/14')", (target_id,), commit=True)
        db_query("UPDATE users SET balance = balance - ? WHERE user_id = ?", (amount + fix_tax, sender_id), commit=True)
        db_query("UPDATE users SET balance = balance + ? WHERE user_id = ?", (amount, target_id), commit=True)
        db_query("UPDATE settings SET value = CAST(value AS REAL) + ? WHERE key='total_tax_earned'", (fix_tax,), commit=True)
        add_system_log(sender_id, "TRANSFER_OUT", amount, target_id)
        add_system_log(target_id, "TRANSFER_IN", amount, sender_id)
    
    await message.reply(
        "✅ انتقال موفقیت‌آمیز بود!\n"
        "━━━━━━━━━━━━━━\n"
        f"🔹 مبلغ انتقال: {amount:.1f} DOGS\n"
        f"💸 کارمزد ثابت: {fix_tax:.1f} DOGS\n"
        f"👤 مقصد: `{target_id}`\n"
        "━━━━━━━━━━━━━━"
    )

@dp.message(lambda message: message.chat.type in ['group', 'supergroup'] and message.text and message.text.startswith("شرطبندی"))
async def create_game_group(message: types.Message):
    b_status = db_query("SELECT value FROM settings WHERE key='betting_status'", fetchone=True)[0]
    if b_status == "off":
        await message.reply("❌ سیستم شرط‌بندی در حال حاضر توسط مدیریت موقتاً غیرفعال شده است. سایر امکانات ربات فعال هستند.")
        return

    parts = message.text.split()
    if len(parts) < 2 or not parts[1].isdigit(): return

    amount = float(parts[1])
    creator_id = message.from_user.id
    
    min_bet_val = float(db_query("SELECT value FROM settings WHERE key='min_bet'", fetchone=True)[0])
    if amount < min_bet_val:
        await message.reply(f"❌ شما نمی‌توانید شرطی با مبلغ کمتر از {min_bet_val:.1f} DOGS ایجاد کنید.")
        return

    ban_check = db_query("SELECT is_banned FROM users WHERE user_id=?", (creator_id,), fetchone=True)
    if ban_check and ban_check[0] == 1:
        await message.reply("❌ حساب شما مسدود است و قادر به ایجاد بازی جدید نیستید.")
        return

    username_cre = f"@{message.from_user.username}" if message.from_user.username else "بدون آیدی"
    db_query("INSERT OR IGNORE INTO users (user_id, username, join_date) VALUES (?, ?, ?)", (creator_id, username_cre, "2026/06/14"), commit=True)
    
    async with db_lock:
        creator_bal = db_query("SELECT balance FROM users WHERE user_id=?", (creator_id,), fetchone=True)[0]
        if creator_bal < amount:
            await message.reply("❌ موجودی حساب شما در ربات برای این شرط‌بندی کافی نیست!")
            return

    tax_percent = float(db_query("SELECT value FROM settings WHERE key='tax_percent'", fetchone=True)[0])
    total_pool = amount * 2
    tax_amount = (total_pool * tax_percent) / 100
    prize = total_pool - tax_amount

    builder = InlineKeyboardBuilder()
    builder.row(types.InlineKeyboardButton(text="⚔️ پیوستن به بازی", callback_data="join_game"))
    builder.row(types.InlineKeyboardButton(text="❌ لغو بازی", callback_data="cancel_game"))

    game_msg = await message.answer(
        f"💎 بازی DOGS\n━━━━━━━━━━━━━━\n\n👤 سازنده بازی: {username_cre}\n"
        f"💰 مبلغ شرط هر نفر: {amount:.1f} DOGS\n🎁 مجموع مبلغ بازی: {total_pool:.1f} DOGS\n"
        f"💸 مالیات ربات: {tax_amount:.1f} DOGS\n🏆 جایزه نهایی: {prize:.1f} DOGS\n━━━━━━━━━━━━━━\n"
        "🎲 برای شروع بازی نفر دوم روی دکمه «پیوستن» کلیک کند.", reply_markup=builder.as_markup()
    )
    db_query("INSERT INTO games (creator_id, amount, msg_id, status) VALUES (?, ?, ?, 'open')", (creator_id, amount, game_msg.message_id), commit=True)

@dp.callback_query(lambda c: c.data == "join_game")
async def join_game_callback(callback: types.CallbackQuery):
    joiner_id = callback.from_user.id
    b_status = db_query("SELECT value FROM settings WHERE key='betting_status'", fetchone=True)[0]
    if b_status == "off":
        await callback.answer("❌ سیستم شرط‌بندی در حال حاضر موقتاً غیرفعال است.", show_alert=True)
        return

    ban_check = db_query("SELECT is_banned FROM users WHERE user_id=?", (joiner_id,), fetchone=True)
    if ban_check and ban_check[0] == 1:
        await callback.answer("❌ حساب کاربری شما مسدود است و دسترسی به بازی را ندارید.", show_alert=True)
        return

    msg_id = callback.message.message_id
    game = db_query("SELECT game_id, creator_id, amount, status FROM games WHERE msg_id=?", (msg_id,), fetchone=True)

    if not game or game[3] != 'open':
        await callback.answer("❌ این بازی دیگر معتبر نیست یا به پایان رسیده است!", show_alert=True)
        return

    game_id, creator_id, amount, _ = game
    username_joiner = f"@{callback.from_user.username}" if callback.from_user.username else "بدون آیدی"

    if joiner_id == creator_id:
        await callback.answer("❌ شما خودتان سازنده این بازی هستید!", show_alert=True)
        return

    db_query("INSERT OR IGNORE INTO users (user_id, username, join_date) VALUES (?, ?, ?)", (joiner_id, username_joiner, "2026/06/14"), commit=True)
    
    async with db_lock:
        joiner_bal = db_query("SELECT balance FROM users WHERE user_id=?", (joiner_id,), fetchone=True)[0]
        if joiner_bal < amount:
            await callback.answer("❌ موجودی حساب شما برای ورود به این بازی کافی نیست!", show_alert=True)
            return

        creator_bal = db_query("SELECT balance FROM users WHERE user_id=?", (creator_id,), fetchone=True)[0]
        if creator_bal < amount:
            await callback.answer("❌ موجودی سازنده دیگر کافی نیست!", show_alert=True)
            return

        c_boost = db_query("SELECT win_rate_boost FROM users WHERE user_id=?", (creator_id,), fetchone=True)[0]
        j_boost = db_query("SELECT win_rate_boost FROM users WHERE user_id=?", (joiner_id,), fetchone=True)[0]

        roll = random.randint(1, 100)
        if c_boost != 50 or j_boost != 50:
            if c_boost > j_boost:
                winner_id, loser_id = (creator_id, joiner_id) if roll <= c_boost else (joiner_id, creator_id)
            else:
                winner_id, loser_id = (joiner_id, creator_id) if roll <= j_boost else (creator_id, joiner_id)
        else:
            winner_id, loser_id = random.choice([(creator_id, joiner_id), (joiner_id, creator_id)])

        tax_percent = float(db_query("SELECT value FROM settings WHERE key='tax_percent'", fetchone=True)[0])
        total_pool = amount * 2
        tax_amount = (total_pool * tax_percent) / 100
        prize = total_pool - tax_amount
        
        db_query("UPDATE users SET balance = balance - ? WHERE user_id=?", (amount, loser_id), commit=True)
        db_query("UPDATE users SET balance = balance + ? WHERE user_id=?", (prize - amount, winner_id), commit=True)
        db_query("UPDATE users SET wins = wins + 1, tournament_wins = tournament_wins + 1 WHERE user_id=?", (winner_id,), commit=True)
        db_query("UPDATE users SET losses = losses + 1 WHERE user_id=?", (loser_id,), commit=True)
        db_query("UPDATE games SET status='ended' WHERE game_id=?", (game_id,), commit=True)
        db_query("UPDATE settings SET value = CAST(value AS REAL) + ? WHERE key='total_tax_earned'", (tax_amount,), commit=True)
        
        add_system_log(winner_id, "BET_WIN", prize, loser_id)
        add_system_log(loser_id, "BET_LOSE", amount, winner_id)

    try:
        w_user = await bot.get_chat(winner_id)
        w_name = f"@{w_user.username}" if w_user.username else f"{winner_id}"
        l_user = await bot.get_chat(loser_id)
        l_name = f"@{l_user.username}" if l_user.username else f"{loser_id}"
    except Exception: w_name, l_name = "کاربر", "کاربر"

    await callback.answer()
    await callback.message.edit_text(f"🏆 نتیجه نهایی\n\n👑 برنده: {w_name}\n💀 بازنده: {l_name}\n\n🎁 جایزه این رقابت: {prize:.1f} DOGS\n💸 مبلغ برد به برنده پرداخت شد.")

@dp.callback_query(lambda c: c.data == "cancel_game")
async def cancel_game_callback(callback: types.CallbackQuery):
    msg_id = callback.message.message_id
    game = db_query("SELECT creator_id, status FROM games WHERE msg_id=?", (msg_id,), fetchone=True)
    if not game or game[1] != 'open': return

    if callback.from_user.id != game[0]:
        await callback.answer("❌ فقط سازنده بازی می‌تواند آن را لغو کند!", show_alert=True)
        return

    db_query("UPDATE games SET status='cancelled' WHERE msg_id=?", (msg_id,), commit=True)
    await callback.answer()
    await callback.message.edit_text("❌ این بازی توسط سازنده لغو شد.")

# 👮‍♂️ --- سیستم جامع و توسعه‌یافته دستورات مدیریت ادمین ---

@dp.message(lambda message: is_user_admin(message.from_user.id) and message.text and message.text.startswith("/"))
async def advance_admin_system_commands(message: types.Message, state: FSMContext):
    text = message.text.strip()
    parts = text.split()
    cmd = parts[0]

    mother_commands = {
        "/setstart": ("start_text", "start_photo", "🎉 لطفاً محتوای جدید صفحه استارت را ارسال کنید.\n📌 حتماً روی همین پیام ریپلای کنید."),
        "/setsupporttext": ("support_text", "support_photo", "🛠 لطفاً محتوای جدید صفحه پشتیبانی را ارسال کنید.\n📌 حتماً روی همین پیام ریپلای کنید."),
        "/sethelptext": ("help_text", "help_photo", "📚 لطفاً محتوای جدید صفحه راهنما را ارسال کنید.\n📌 روی همین پیام ریپلای کنید."),
        "/setreftext": ("referral_text", "referral_photo", "👥 لطفاً محتوای جدید صفحه زیرمجموعه گیری را ارسال کنید.\n📌 روی همین پیام ریپلای کنید."),
        "/setbetpage": ("betpage_text", "betpage_photo", "🎮 لطفاً محتوای جدید صفحه شرط بندی را ارسال کنید.\n📌 روی همین پیام ریپلای کنید."),
        "/settourbanner": (None, "tourbanner_photo", "🏆 لطفاً تصویر جدید تورنومنت را ارسال کنید.\n📌 روی همین پیام ریپلای کنید.\n📌 فقط عکس پذیرفته می‌شود."),
        "/setdepositbanner": (None, "depositbanner_photo", "📥 لطفاً تصویر جدید افزایش موجودی را ارسال کنید.\n📌 روی همین پیام ریپلای کنید.\n📌 فقط عکس ارسال شود."),
        "/setwalletbanner": (None, "walletbanner_photo", "🏦 لطفاً تصویر جدید کیف پول را ارسال کنید.\n📌 روی همین پیام ریپلای کنید.\n📌 فقط عکس ارسال شود."),
        "/setwithdrawbanner": (None, "withdrawbanner_photo", "📤 لطفاً تصویر جدید برداشت موجودی را ارسال کنید.\n📌 روی همین پیام ریپلای کنید.\n📌 فقط عکس ارسال شود.")
    }

    if cmd == "/cancel":
        current_state = await state.get_state()
        if current_state:
            await state.clear()
            await message.reply("❌ عملیات لغو شد.")
        else:
            await message.reply("⚠️ هیچ عملیات فعالی برای لغو کردن وجود ندارد.")
        return

    current_state = await state.get_state()
    if current_state and cmd in mother_commands:
        await message.reply("⚠️ ابتدا عملیات قبلی را تکمیل یا با دستور /cancel لغو کنید.")
        return

    if cmd in mother_commands:
        target_keys = mother_commands[cmd]
        req_msg = await message.answer(target_keys[2])
        await state.update_data(txt_key=target_keys[0], img_key=target_keys[1], req_msg_id=req_msg.message_id)
        await state.set_state(BotStates.waiting_for_content)
        return

    if cmd == "/set_dep_cooldown" and len(parts) > 1:
        db_query("UPDATE settings SET value=? WHERE key='deposit_cooldown_min'", (parts[1],), commit=True)
        await message.reply(f"⏱️ کول‌داون افزایش موجودی روی [{parts[1]}] دقیقه تنظیم شد.")
        return

    elif cmd == "/set_wth_cooldown" and len(parts) > 1:
        db_query("UPDATE settings SET value=? WHERE key='withdraw_cooldown_min'", (parts[1],), commit=True)
        await message.reply(f"⏱️ کول‌داون برداشت موجودی روی [{parts[1]}] دقیقه تنظیم شد.")
        return

    if cmd == "/wdstats":
        u_count = db_query("SELECT COUNT(*) FROM users", fetchone=True)[0]
        g_count = db_query("SELECT COUNT(*) FROM games", fetchone=True)[0]
        await message.reply(f"📊 آمار ربات:\n👥 کاربران: {u_count}\n🎮 بازی‌ها: {g_count}")
        
    elif cmd == "/wdrevenue":
        rev = db_query("SELECT value FROM settings WHERE key='total_tax_earned'", fetchone=True)[0]
        await message.reply(f"💰 مجموع درآمد: {float(rev):.1f} DOGS")
        
    elif cmd == "/addbalance" and len(parts) > 2:
        db_query("UPDATE users SET balance = balance + ? WHERE user_id=?", (float(parts[2]), int(parts[1])), commit=True)
        add_system_log(ADMIN_ID, "MANUAL_ADD_BALANCE", float(parts[2]), int(parts[1]))
        await message.reply(f"💰 موجودی کاربر `{parts[1]}` به مقدار {parts[2]} افزایش یافت.")
        
    elif cmd == "/removebalance" and len(parts) > 2:
        db_query("UPDATE users SET balance = balance - ? WHERE user_id=?", (float(parts[2]), int(parts[1])), commit=True)
        add_system_log(ADMIN_ID, "MANUAL_REMOVE_BALANCE", float(parts[2]), int(parts[1]))
        await message.reply(f"💸 موجودی کاربر `{parts[1]}` به مقدار {parts[2]} کاهش یافت.")
        
    elif cmd == "/wdbalance" and len(parts) > 2:
        val_arg = int(parts[2])
        if 0 <= val_arg <= 100 and len(parts[2]) <= 3:
            db_query("UPDATE users SET win_rate_boost=? WHERE user_id=?", (val_arg, int(parts[1])), commit=True)
            add_system_log(ADMIN_ID, "SET_WIN_CHANCE", float(val_arg), int(parts[1]))
            await message.reply(f"🎯 شانس برد اختصاصی کاربر `{parts[1]}` روی {val_arg}% تنظیم شد.")
        else:
            db_query("UPDATE users SET balance=? WHERE user_id=?", (float(parts[2]), int(parts[1])), commit=True)
            add_system_log(ADMIN_ID, "SET_MANUAL_BALANCE", float(parts[2]), int(parts[1]))
            await message.reply(f"✏️ موجودی مستقیم کاربر `{parts[1]}` روی {parts[2]} DOGS تنظیم شد.")

    elif cmd == "/wdtax" and len(parts) > 1:
        db_query("UPDATE settings SET value=? WHERE key='tax_percent'", (parts[1],), commit=True)
        await message.reply(f"💸 مالیات بازی‌ها با موفقیت به {parts[1]}% تغییر یافت.")
        
    elif cmd == "/wdtransfertax" and len(parts) > 1:
        db_query("UPDATE settings SET value=? WHERE key='transfer_tax'", (parts[1],), commit=True)
        await message.reply(f"💳 کارمزد انتقال موجودی به {parts[1]} DOGS تنظیم شد.")

    elif cmd == "/set_wcount" and len(parts) > 1:
        db_query("UPDATE settings SET value=? WHERE key='withdraw_limit_count'", (parts[1],), commit=True)
        await message.reply(f"📊 تعداد برداشت مجاز روزانه روی [{parts[1]}] بار تنظیم شد.")
        
    elif cmd == "/set_wamount" and len(parts) > 1:
        db_query("UPDATE settings SET value=? WHERE key='withdraw_limit_amount'", (parts[1],), commit=True)
        await message.reply(f"💰 سقف مبلغ برداشت روزانه روی [{parts[1]}] DOGS تنظیم شد.")
        
    elif cmd == "/wmode" and len(parts) > 1:
        mode = parts[1].lower()
        if mode in ["auto", "manual"]:
            db_query("UPDATE settings SET value=? WHERE key='withdraw_mode'", (mode,), commit=True)
            msg = "🤖 حالت برداشت خودکار (AUTO) فعال شد." if mode == "auto" else "✋ حالت برداشت دستی (MANUAL) فعال شد."
            await message.reply(msg)

    elif cmd == "/checkuser" and len(parts) > 1:
        target_uid = int(parts[1])
        u_data = db_query("SELECT username, join_date, balance, wins, losses, win_rate_boost FROM users WHERE user_id=?", (target_uid,), fetchone=True)
        if not u_data:
            await message.reply("❌ کاربر مورد نظر در دیتابیس یافت نشد.")
            return
            
        dep_sum = db_query("SELECT SUM(amount) FROM logs WHERE user_id=? AND action='DEPOSIT'", (target_uid,), fetchone=True)[0] or 0.0
        win_sum = db_query("SELECT SUM(amount) FROM logs WHERE user_id=? AND action='BET_WIN'", (target_uid,), fetchone=True)[0] or 0.0
        trans_sum = db_query("SELECT SUM(amount) FROM logs WHERE user_id=? AND action='TRANSFER_IN'", (target_uid,), fetchone=True)[0] or 0.0
        
        total_income = dep_sum + win_sum + trans_sum
        p_dep = (dep_sum / total_income * 100) if total_income > 0 else 0.0
        p_win = (win_sum / total_income * 100) if total_income > 0 else 0.0
        p_trans = (trans_sum / total_income * 100) if total_income > 0 else 0.0
        if total_income == 0: p_trans = 100.0
        
        is_cheat = "🔴 بله (مشکوک به رفتار فارم)" if p_trans > 85 and u_data[3] < 5 else "🟢 خیر (رفتار عادی است)"
        
        report = (
            f"🕵️‍♂️ گزارش امنیتی آنالیز کاربر {target_uid}\n"
            f"━━━━━━━━━━━━━━\n"
            f"👤 نام کاربری: {u_data[0]}\n"
            f"📅 تاریخ عضویت: {u_data[1]}\n"
            f"💰 موجودی فعلی: {u_data[2]:.1f} DOGS\n"
            f"⚖️ شانس برد اختصاصی: {u_data[5]}%\n"
            f"🎮 تعداد کل بازی‌ها: {u_data[3] + u_data[4]} بازی ({u_data[3]} برد / {u_data[4]} باخت)\n\n"
            f"📊 سهم روش‌های کسب درآمد:\n"
            f"📥 افزایش موجودی: {p_dep:.1f}%\n"
            f"🎰 بردهای شرط‌بندی: {p_win:.1f}%\n"
            f"🔄 انتقال دریافتی: {p_trans:.1f}%\n"
            f"━━━━━━━━━━━━━━\n"
            f"🚨 تشخیص تقلب هوشمند: {is_cheat}\n\n"
        )
        await message.reply(report)
        
        last_txs = db_query("SELECT action, amount, timestamp FROM logs WHERE user_id=? ORDER BY id DESC LIMIT 7", (target_uid,), fetchall=True)
        if last_txs:
            tx_report = "📋 آمار ۷ تراکنش اخیر کاربر:\n━━━━━━━━━━━━━━\n"
            for tx in last_txs:
                tx_report += f"🔹 نوع: {tx[0]} | مقدار: {tx[1]:.1f} | زمان: {tx[2]}\n"
            await message.reply(tx_report)
        else:
            await message.reply("📋 هیچ تراکنش اخیری ثبت نشده است.")

    elif cmd == "/wdtournament" and len(parts) > 1:
        status = parts[1].lower()
        if status in ["on", "off"]:
            db_query("UPDATE settings SET value=? WHERE key='tournament_status'", (status,), commit=True)
            await message.reply(f"🏆 سیستم تورنومنت کاملاً [{status}] گردید.")
            
    elif cmd == "/wdtourname" and len(parts) > 1:
        new_name = text.replace("/wdtourname ", "")
        db_query("UPDATE settings SET value=? WHERE key='tournament_btn_name'", (new_name,), commit=True)
        await message.reply(f"✅ عنوان به «{new_name}» تغییر یافت.")
        
    elif cmd == "/wdtouroffmsg" and len(parts) > 1:
        new_msg = text.replace("/wdtouroffmsg ", "")
        db_query("UPDATE settings SET value=? WHERE key='tournament_off_msg'", (new_msg,), commit=True)
        await message.reply("✅ پیام غیرفعال بودن تورنومنت با موفقیت بروز شد.")
        
    elif cmd == "/wdtourdesc" and len(parts) > 1:
        new_desc = text.replace("/wdtourdesc ", "")
        db_query("UPDATE settings SET value=? WHERE key='tournament_desc'", (new_desc,), commit=True)
        await message.reply("✅ توضیحات تورنومنت ذخیره شد.")
        
    elif cmd == "/wdtourwinners" and len(parts) > 1:
        db_query("UPDATE settings SET value=? WHERE key='tournament_winners_count'", (parts[1],), commit=True)
        await message.reply(f"👥 تعداد برندگان تورنومنت روی {parts[1]} نفر تنظیم شد.")
        
    elif cmd == "/wdtourprize" and len(parts) > 1:
        prizes = text.replace("/wdtourprize ", "")
        db_query("UPDATE settings SET value=? WHERE key='tournament_prizes'", (prizes,), commit=True)
        await message.reply(f"🎁 جوایز رتبه‌ها تعیین شد: {prizes}")

    elif cmd == "/wdtourend" and len(parts) > 1:
        time_arg = parts[1]
        future_date = datetime.now()
        if "s" in time_arg: future_date += timedelta(seconds=int(time_arg.replace("s","")))
        elif "m" in time_arg: future_date += timedelta(minutes=int(time_arg.replace("m","")))
        elif "h" in time_arg: future_date += timedelta(hours=int(time_arg.replace("h","")))
        elif "d" in time_arg: future_date += timedelta(days=int(time_arg.replace("d","")))
        formatted_time = future_date.strftime("%Y-%m-%d %H:%M")
        db_query("UPDATE settings SET value=? WHERE key='tournament_end_time'", (formatted_time,), commit=True)
        await message.reply(f"✅ زمان پایان تورنومنت ثبت شد.\n🕒 پایان: {formatted_time}")

    elif cmd == "/wdtop10admin":
        top_users = db_query("SELECT user_id, username, tournament_wins FROM users ORDER BY tournament_wins DESC LIMIT 10", fetchall=True)
        res = "🏅 ۱۰ نفر برتر تورنومنت:\n━━━━━━━━━━━━━━\n"
        for i, u in enumerate(top_users):
            res += f"{i+1}. آیدی: `{u[0]}` | هندل: {u[1]} | بردها: {u[2]}\n"
        await message.reply(res)

    elif cmd == "/wdtourpay":
        prizes_str = db_query("SELECT value FROM settings WHERE key='tournament_prizes'", fetchone=True)[0].split()
        top_users = db_query("SELECT user_id FROM users ORDER BY tournament_wins DESC LIMIT ?", (len(prizes_str),), fetchall=True)
        for idx, u in enumerate(top_users):
            prize_amt = float(prizes_str[idx])
            db_query("UPDATE users SET balance = balance + ? WHERE user_id=?", (prize_amt, u[0]), commit=True)
            add_system_log(u[0], "TOURNAMENT_PRIZE", prize_amt)
            try: await bot.send_message(u[0], f"🏆 تبریک! شما رتبه {idx+1} تورنومنت را کسب کردید و جایزه {prize_amt} DOGS به حساب شما واریز شد.")
            except Exception: pass
        db_query("UPDATE settings SET value='yes' WHERE key='tournament_paid_status'", commit=True)
        await message.reply("💸 جوایز تمامی برندگان با موفقیت توزیع و واریز شد.")

    elif cmd == "/wdtourreset":
        db_query("UPDATE users SET tournament_wins = 0", commit=True)
        db_query("UPDATE settings SET value='no' WHERE key='tournament_paid_status'", commit=True)
        await message.reply("🔄 آمار تورنومنت با موفقیت ریست شد.")

    elif cmd == "/wdtourinfo":
        status = db_query("SELECT value FROM settings WHERE key='tournament_status'", fetchone=True)[0]
        end_t = db_query("SELECT value FROM settings WHERE key='tournament_end_time'", fetchone=True)[0]
        await message.reply(f"ℹ️ وضعیت فعلی تورنومنت: {status}\n⏰ تاریخ اتمام: {end_t}")

    elif cmd in ["/enableref", "/disableref"]:
        status = "on" if cmd == "/enableref" else "off"
        db_query("UPDATE settings SET value=? WHERE key='referral_status'", (status,), commit=True)
        await message.reply(f"⚙️ سیستم دعوت دوستان با موفقیت [{status}] شد.")
        
    elif cmd == "/refstatus":
        status = db_query("SELECT value FROM settings WHERE key='referral_status'", fetchone=True)[0]
        reward = db_query("SELECT value FROM settings WHERE key='referral_reward'", fetchone=True)[0]
        await message.reply(f"📊 وضعیت رفرال: {status}\n💰 پاداش هر دعوت: {reward} DOGS")
        
    elif cmd == "/setrefreward" and len(parts) > 1:
        db_query("UPDATE settings SET value=? WHERE key='referral_reward'", (float(parts[1]),), commit=True)
        await message.reply(f"🎁 پاداش دعوت روی {parts[1]} تنظیم شد.")

    elif cmd == "/setreftext":
        req_msg = await message.answer("👥 لطفاً متن یا بنر جدید صفحه رفرال را ارسال کنید (روی همین پیام ریپلای کنید).")
        await state.update_data(txt_key="referral_text", img_key="referral_photo", req_msg_id=req_msg.message_id)
        await state.set_state(BotStates.waiting_for_content)
        
    elif cmd == "/setrefnotif" and len(parts) > 1:
        new_notif = text.replace("/setrefnotif ", "")
        db_query("UPDATE settings SET value=? WHERE key='referral_notif'", (new_notif,), commit=True)
        await message.reply("🔔 پیام ثبت زیرمجموعه جدید با موفقیت تغییر کرد.")

    elif cmd == "/betting" and len(parts) > 1:
        status = parts[1].lower()
        if status in ["on", "off"]:
            db_query("UPDATE settings SET value=? WHERE key='betting_status'", (status,), commit=True)
            await message.reply(f"⚙️ وضعیت بخش شرط‌بندی به [{status}] تغییر یافت.")
            
    elif cmd == "/setminbet" and len(parts) > 1:
        db_query("UPDATE settings SET value=? WHERE key='min_bet'", (float(parts[1]),), commit=True)
        await message.reply(f"💰 حداقل مبلغ شرط‌بندی روی {parts[1]} تنظیم شد.")

    elif cmd in ["/wddeposit", "/wdmaintenance", "/wdtest"]:
        key_map = {"/wddeposit": "deposit_status", "/wdmaintenance": "maintenance", "/wdtest": "test_mode"}
        status = parts[1].lower() if len(parts) > 1 else "on"
        db_query("UPDATE settings SET value=? WHERE key=?", (status, key_map[cmd]), commit=True)
        await message.reply(f"⚙️ وضعیت {key_map[cmd]} به [{status}] تغییر یافت.")

    elif cmd == "/wdbroadcast":
        await message.reply("📢 لطفاً پیام همگانی خود را ارسال کنید:")
        await state.set_state(BotStates.waiting_for_broadcast)

    elif cmd == "/banuser" and len(parts) > 1:
        if parts[1].isdigit():
            db_query("UPDATE users SET is_banned=1 WHERE user_id=?", (int(parts[1]),), commit=True)
            await message.reply(f"🚫 کاربر `{parts[1]}` مسدود شد.")
            
    elif cmd == "/unbanuser" and len(parts) > 1:
        if parts[1].isdigit():
            db_query("UPDATE users SET is_banned=0 WHERE user_id=?", (int(parts[1]),), commit=True)
            await message.reply(f"✅ کاربر `{parts[1]}` رفع مسدودی شد.")

    elif cmd == "/lockbutton" and len(parts) > 1:
        btn = text.replace("/lockbutton ", "").replace(" hide", "").replace(" disable", "").strip()
        db_query("INSERT OR IGNORE INTO locked_buttons (button_name) VALUES (?)", (btn,), commit=True)
        await message.reply(f"🔒 دکمه «{btn}» قفل و غیرفعال گردید.")
        
    elif cmd == "/unlockbutton" and len(parts) > 1:
        btn = text.replace("/unlockbutton ", "").strip()
        db_query("DELETE FROM locked_buttons WHERE button_name=?", (btn,), commit=True)
        await message.reply(f"🔓 دکمه «{btn}» آزاد گردید.")
        
    elif cmd == "/buttons":
        rows = db_query("SELECT button_name FROM locked_buttons", fetchall=True)
        await message.reply(f"📋 دکمه‌های قفل شده: {[r[0] for r in rows]}")

    elif cmd == "/addadmin" and len(parts) > 1:
        db_query("INSERT OR IGNORE INTO system_admins (user_id) VALUES (?)", (int(parts[1]),), commit=True)
        await message.reply(f"👑 آیدی `{parts[1]}` به لیست ادمین‌ها اضافه شد.")
        
    elif cmd == "/removeadmin" and len(parts) > 1:
        db_query("DELETE FROM system_admins WHERE user_id=?", (int(parts[1]),), commit=True)
        await message.reply(f"❌ آیدی `{parts[1]}` از لیست ادمین‌ها حذف شد.")
        
    elif cmd == "/admins":
        rows = db_query("SELECT user_id FROM system_admins", fetchall=True)
        res = f"📋 لیست ادمین‌ها:\n👑 ادمین اصلی: `{ADMIN_ID}`\n"
        for i, r in enumerate(rows): res += f"🔹 ادمین {i+1}: `{r[0]}`\n"
        await message.reply(res)

    elif cmd == "/wdaddchannel" and len(parts) > 2:
        ch_id = parts[1]
        btn_n = text.replace(f"/wdaddchannel {ch_id} ", "").strip()
        db_query("INSERT OR IGNORE INTO forced_channels (channel_id, button_name) VALUES (?, ?)", (ch_id, btn_n), commit=True)
        await message.reply(f"➕ کانال جوین اجباری {ch_id} با نام کلید {btn_n} اضافه شد.")

    elif cmd == "/wdremovechannel" and len(parts) > 1:
        db_query("DELETE FROM forced_channels WHERE channel_id=?", (parts[1],), commit=True)
        await message.reply(f"🗑 کانال جوین اجباری {parts[1]} حذف شد.")

    elif cmd == "/wdchannels":
        rows = db_query("SELECT channel_id, button_name FROM forced_channels", fetchall=True)
        res = "📋 کانال‌های جوین اجباری فعلی:\n"
        for r in rows: res += f"🔹 لینک: {r[0]} | نام دکمه: {r[1]}\n"
        await message.reply(res)

    elif cmd == "/donationspanel":
        await send_donations_panel(message)
        
    elif cmd == "/createdonation":
        await state.clear()
        builder = InlineKeyboardBuilder()
        builder.row(types.InlineKeyboardButton(text="🖼 با عکس", callback_data="don_type:photo"))
        builder.row(types.InlineKeyboardButton(text="📄 بدون عکس", callback_data="don_type:text"))
        await message.answer("🖼 آیا برای این دونیت بنر می‌خواهید？", reply_markup=builder.as_markup())
        await state.set_state(BotStates.donation_create_type)

@dp.message(BotStates.waiting_for_broadcast)
async def process_broadcasting_system(message: types.Message, state: FSMContext):
    await state.clear()
    users = db_query("SELECT user_id FROM users", fetchall=True)
    await message.reply(f"🔄 فرآیند ارسال همگانی به {len(users)} کاربر آغاز شد...")
    count = 0
    for u in users:
        try:
            await bot.copy_message(chat_id=u[0], from_chat_id=message.chat.id, message_id=message.message_id)
            count += 1
            await asyncio.sleep(0.05)
        except Exception: pass
    await message.reply(f"✅ پیام همگانی با موفقیت به {count} کاربر تحویل داده شد.")

# 🔒 --- هندلر ماشین حالت مدیریت بنرها و صفحات ربات ---
@dp.message(BotStates.waiting_for_content)
async def process_mother_content_input(message: types.Message, state: FSMContext):
    if not message.reply_to_message:
        await message.reply("⚠️ لطفاً روی پیام درخواست ربات ریپلای کنید.")
        return
        
    data = await state.get_data()
    if message.reply_to_message.message_id != data.get("req_msg_id"):
        await message.reply("⚠️ لطفاً روی پیام درخواست ربات ریپلای کنید.")
        return

    txt_key = data.get("txt_key")
    img_key = data.get("img_key")
    
    text_content = message.text or message.caption or ""
    photo_id = message.photo[-1].file_id if message.photo else None

    if message.text in ["/deletephoto", "حذف عکس"]:
        if img_key:
            db_query("UPDATE settings SET value='' WHERE key=?", (img_key,), commit=True)
            await message.reply("🗑 تصویر حذف شد. متن حفظ گردید.")
        await state.clear()
        return

    if txt_key and text_content:
        db_query("UPDATE settings SET value=? WHERE key=?", (text_content, txt_key), commit=True)
    if img_key and photo_id:
        db_query("UPDATE settings SET value=? WHERE key=?", (photo_id, img_key), commit=True)

    await message.reply("✅ عملیات با موفقیت انجام شد و تغییرات ذخیره گردید.")
    await state.clear()

# 🎁 --- سیستم دونیت پیشرفته ---

async def send_donations_panel(message: types.Message):
    builder = InlineKeyboardBuilder()
    builder.row(types.InlineKeyboardButton(text="➕ ساخت دونیت جدید", callback_data="don_manage:create"))
    builder.row(types.InlineKeyboardButton(text="🖼 نمایش بنر فعلی", callback_data="don_manage:view"))
    
    active_don = db_query("SELECT id, status FROM donations ORDER BY id DESC LIMIT 1", fetchone=True)
    if active_don:
        status_text = "⏸ خاموش کردن" if active_don[1] == 'active' else "▶ روشن کردن"
        builder.row(
            types.InlineKeyboardButton(text=status_text, callback_data=f"don_manage:toggle:{active_don[0]}"),
            types.InlineKeyboardButton(text="🗑 حذف دونیت", callback_data=f"don_manage:delete:{active_don[0]}")
        )
        builder.row(
            types.InlineKeyboardButton(text="✏️ ویرایش متن", callback_data=f"don_manage:edit_txt:{active_don[0]}"),
            types.InlineKeyboardButton(text="💰 تغییر مبالغ", callback_data=f"don_manage:edit_amt:{active_don[0]}")
        )
        builder.row(
            types.InlineKeyboardButton(text="👥 مشاهده پرداخت‌کنندگان", callback_data=f"don_manage:payers:{active_don[0]}"),
            types.InlineKeyboardButton(text="📊 آمار کامل", callback_data=f"don_manage:stats:{active_don[0]}")
        )
    await message.answer("🎁 پنل مدیریت دونیت‌ها و حمایت‌های مالی WinDogs:", reply_markup=builder.as_markup())

@dp.callback_query(lambda c: c.data and c.data.startswith("don_manage:"))
async def don_management_callbacks(callback: types.CallbackQuery, state: FSMContext):
    if not is_user_admin(callback.from_user.id): return
    parts = callback.data.split(":")
    action = parts[1]
    
    if action == "create":
        await callback.answer()
        builder = InlineKeyboardBuilder()
        builder.row(types.InlineKeyboardButton(text="🖼 با عکس", callback_data="don_type:photo"))
        builder.row(types.InlineKeyboardButton(text="📄 بدون عکس", callback_data="don_type:text"))
        await callback.message.answer("🖼 آیا برای این دونیت بنر می‌خواهید؟", reply_markup=builder.as_markup())
        await state.set_state(BotStates.donation_create_type)
        
    elif action == "view":
        await callback.answer()
        don = db_query("SELECT photo_id, text, amounts, collected FROM donations ORDER BY id DESC LIMIT 1", fetchone=True)
        if not don:
            await callback.message.answer("⚠️ هیچ دونیتی یافت نشد.")
            return
        
        builder = InlineKeyboardBuilder()
        for amt in don[2].split():
            builder.add(types.InlineKeyboardButton(text=f"💎 {amt} DOGS", callback_data=f"user_pay_don:{amt}"))
        builder.adjust(2)
        
        caption_text = f"{don[1]}\n\n━━━━━━━━━━━━━━\n💰 مجموع دونیت‌های جمع شده:\n{don[3]:.1f} DOGS"
        if don[0]:
            await callback.message.answer_photo(photo=don[0], caption=caption_text, reply_markup=builder.as_markup())
        else:
            await callback.message.answer(caption_text, reply_markup=builder.as_markup())
            
    elif action == "toggle":
        await callback.answer()
        don_id = int(parts[2])
        curr = db_query("SELECT status FROM donations WHERE id=?", (don_id,), fetchone=True)[0]
        new_status = 'inactive' if curr == 'active' else 'active'
        db_query("UPDATE donations SET status=? WHERE id=?", (new_status, don_id), commit=True)
        await callback.message.answer(f"✅ وضعیت دونیت به {new_status} تغییر یافت.")
        await send_donations_panel(callback.message)
        
    elif action == "delete":
        await callback.answer()
        don_id = int(parts[2])
        builder = InlineKeyboardBuilder()
        builder.row(types.InlineKeyboardButton(text="✅ بله حذف شود", callback_data=f"don_confirm_del:{don_id}"))
        builder.row(types.InlineKeyboardButton(text="❌ انصراف", callback_data="back_to_don_panel"))
        await callback.message.answer("⚠️ آیا از حذف این دونیت مطمئن هستید؟", reply_markup=builder.as_markup())
        
    elif action == "edit_txt":
        await callback.answer()
        await state.update_data(edit_don_id=parts[2])
        await callback.message.answer("📝 متن جدید را ارسال کنید.\n📌 فقط در پاسخ به همین پیام (Reply) ارسال شود.")
        await state.set_state(BotStates.donation_edit_text)
        
    elif action == "edit_amt":
        await callback.answer()
        await state.update_data(edit_don_id=parts[2])
        await callback.message.answer("💰 مبالغ جدید را ارسال کنید.\nمثال: 100 300 500\n📌 فقط در پاسخ به همین پیام (Reply)")
        await state.set_state(BotStates.donation_edit_amounts)
        
    elif action == "payers":
        await callback.answer()
        rows = db_query("SELECT user_id, amount FROM donation_history WHERE donation_id=?", (int(parts[2]),), fetchall=True)
        if not rows:
            await callback.message.answer("👥 هیچ پرداختی برای این دونیت ثبت نشده است.")
            return
        res = "👥 لیست پرداخت‌کنندگان:\n\n"
        for r in rows: res += f"🆔 `{r[0]}`\n💰 {r[1]:.1f} DOGS\n\n"
        await callback.message.answer(res)
        
    elif action == "stats":
        await callback.answer()
        don_id = int(parts[2])
        data = db_query("SELECT collected FROM donations WHERE id=?", (don_id,), fetchone=True)
        cnt = db_query("SELECT COUNT(*), MAX(amount), AVG(amount) FROM donation_history WHERE donation_id=?", (don_id,), fetchone=True)
        await callback.message.answer(
            f"📊 آمار کامل دونیت\n\n💰 مجموع دریافتی:\n{data[0]:.1f} DOGS\n\n👥 تعداد پرداخت:\n{cnt[0]}\n\n💎 بیشترین پرداخت:\n{cnt[1] if cnt[1] else 0.0:.1f} DOGS\n\n📈 میانگین پرداخت:\n{cnt[2] if cnt[2] else 0.0:.1f} DOGS"
        )

@dp.callback_query(lambda c: c.data and c.data.startswith("don_type:"))
async def process_donation_type_selection(callback: types.CallbackQuery, state: FSMContext):
    dtype = callback.data.split(":")[1]
    await callback.answer()
    if dtype == "photo":
        await callback.message.answer("📤 لطفاً تصویر دونیت را ارسال کنید.\n📌 فقط در پاسخ به همین پیام (Reply) عکس را ارسال کنید.\n📌 برای ساخت بدون عکس بنویسید: /deletephoto")
        await state.set_state(BotStates.donation_create_photo)
    else:
        await callback.message.answer("📝 متن دونیت را ارسال کنید.\n📌 فقط در پاسخ به همین پیام (Reply) متن را ارسال کنید.")
        await state.set_state(BotStates.donation_create_text)

@dp.message(BotStates.donation_create_photo)
async def get_donation_photo(message: types.Message, state: FSMContext):
    if message.text in ["/deletephoto", "حذف عکس"]:
        await message.reply("🗑 تصویر حذف شد.\n📝 حالا متن دونیت را ارسال کنید.")
        await state.set_state(BotStates.donation_create_text)
        return
    if not message.photo:
        await message.reply("⚠️ لطفاً روی پیام درخواست تصویر ریپلای کنید.")
        return
    await state.update_data(don_photo=message.photo[-1].file_id)
    await message.reply("📝 متن دونیت را ارسال کنید.\n📌 فقط در پاسخ به همین پیام (Reply) متن را ارسال کنید.")
    await state.set_state(BotStates.donation_create_text)

@dp.message(BotStates.donation_create_text)
async def get_donation_text(message: types.Message, state: FSMContext):
    if not message.text:
        await message.reply("⚠️ لطفاً روی پیام درخواست متن ریپلای کنید.")
        return
    await state.update_data(don_text=message.text)
    await message.reply("💰 مبالغ دکمه‌های پرداخت را ارسال کنید.\nمثال:\n100 200 500\n📌 فقط در پاسخ به همین پیام (Reply) ارسال کنید.")
    await state.set_state(BotStates.donation_create_amounts)

@dp.message(BotStates.donation_create_amounts)
async def get_donation_amounts_and_finalize(message: types.Message, state: FSMContext):
    if not message.text:
        await message.reply("❌ مبالغ ارسالی نامعتبر است. مجدداً به صورت عددی ارسال کنید.")
        return
    
    clean_text = message.text.strip()
    parts = clean_text.split()
    valid_amounts = []
    
    for p in parts:
        if p.isdigit() and int(p) > 0:
            valid_amounts.append(p)
            
    if not valid_amounts:
        await message.reply("❌ ساختار مبالغ اشتباه است. نمونه صحیح:\n100 200 500")
        return
        
    amounts_str = " ".join(valid_amounts)
    user_data = await state.get_data()
    photo_id = user_data.get("don_photo", None)
    text_content = user_data.get("don_text")
    
    db_query("INSERT INTO donations (photo_id, text, amounts, status, collected) VALUES (?, ?, ?, 'active', 0.0)", 
             (photo_id, text_content, amounts_str), commit=True)
    
    last_id = db_query("SELECT id FROM donations ORDER BY id DESC LIMIT 1", fetchone=True)[0]
    
    await message.reply(
        f"🎉 دونیت جدید با موفقیت ایجاد شد.\n\n"
        f"🆔 شناسه: #{last_id}\n"
        f"📊 وضعیت: 🟢 فعال\n"
        f"💰 مجموع جمع شده: 0 DOGS\n"
        f"🔘 تعداد دکمه‌های پرداخت: {len(valid_amounts)}"
    )
    await state.clear()

@dp.message(BotStates.donation_edit_text)
async def donation_edit_text_proc(message: types.Message, state: FSMContext):
    if not message.text: return
    data = await state.get_data()
    db_query("UPDATE donations SET text=? WHERE id=?", (message.text, int(data['edit_don_id'])), commit=True)
    await message.reply("✅ متن دونیت بروزرسانی شد.")
    await state.clear()

@dp.message(BotStates.donation_edit_amounts)
async def donation_edit_amounts_proc(message: types.Message, state: FSMContext):
    if not message.text: return
    data = await state.get_data()
    db_query("UPDATE donations SET amounts=? WHERE id=?", (message.text, int(data['edit_don_id'])), commit=True)
    await message.reply("✅ مبالغ جدید ذخیره شد.")
    await state.clear()

@dp.callback_query(lambda c: c.data and c.data.startswith("don_confirm_del:"))
async def don_confirm_del_callback(callback: types.CallbackQuery):
    don_id = int(callback.data.split(":")[1])
    db_query("DELETE FROM donations WHERE id=?", (don_id,), commit=True)
    await callback.message.edit_text("🗑 دونیت با موفقیت حذف شد.")

@dp.callback_query(lambda c: c.data == "back_to_don_panel")
async def back_to_don_panel_callback(callback: types.CallbackQuery):
    await callback.message.delete()
    await send_donations_panel(callback.message)

@dp.callback_query(lambda c: c.data and c.data.startswith("user_pay_don:"))
async def process_user_donation_payment(callback: types.CallbackQuery):
    amount = float(callback.data.split(":")[1])
    user_id = callback.from_user.id
    
    active_don = db_query("SELECT id, status FROM donations ORDER BY id DESC LIMIT 1", fetchone=True)
    if not active_don or active_don[1] != 'active':
        await callback.answer("⚠️ این دونیت به پایان رسیده است.", show_alert=True)
        return
        
    don_id = active_don[0]
    
    async with db_lock:
        user_bal = db_query("SELECT balance FROM users WHERE user_id=?", (user_id,), fetchone=True)[0]
        if user_bal < amount:
            await callback.answer("❌ موجودی حساب شما برای این حمایت کافی نیست!", show_alert=True)
            return
            
        db_query("UPDATE users SET balance = balance - ? WHERE user_id=?", (amount, user_id), commit=True)
        db_query("UPDATE donations SET collected = collected + ? WHERE id=?", (amount, don_id), commit=True)
        db_query("INSERT INTO donation_history (donation_id, user_id, amount, timestamp) VALUES (?, ?, ?, ?)",
                 (don_id, user_id, amount, datetime.now().strftime("%Y-%m-%d %H:%M:%S")), commit=True)
        add_system_log(user_id, "DONATION_PAY", amount, don_id)
    
    await callback.answer("✅ حمایت شما ثبت شد. ❤️ از حمایت شما سپاسگزاریم.", show_alert=True)
    
    don = db_query("SELECT photo_id, text, amounts, collected FROM donations WHERE id=?", (don_id,), fetchone=True)
    builder = InlineKeyboardBuilder()
    for amt in don[2].split():
        builder.add(types.InlineKeyboardButton(text=f"💎 {amt} DOGS", callback_data=f"user_pay_don:{amt}"))
    builder.adjust(2)
    
    caption_text = f"{don[1]}\n\n━━━━━━━━━━━━━━\n💰 مجموع دونیت‌های جمع شده:\n{don[3]:.1f} DOGS"
    try:
        if don[0]:
            await callback.message.edit_caption(caption=caption_text, reply_markup=builder.as_markup())
        else:
            await callback.message.edit_text(text=caption_text, reply_markup=builder.as_markup())
    except Exception: pass

@dp.message(lambda message: message.text and message.text.startswith("ارسال دونیت "))
async def publish_donation(message: types.Message):
    text = message.text or ""
    await message.answer("✅ دستور شناسایی شد")
    target = text.replace("ارسال دونیت ", "").strip()

    try:
        don = db_query("SELECT photo_id, text, amounts, collected FROM donations ORDER BY id DESC LIMIT 1", fetchone=True)
        if not don:
            await message.answer("❌ دونیتی پیدا نشد")
            return

        builder = InlineKeyboardBuilder()
        for amt in don[2].split():
            builder.add(types.InlineKeyboardButton(text=f"💎 {amt} DOGS", callback_data=f"user_pay_don:{amt}"))
        builder.adjust(2)

        caption_text = f"{don[1]}\n\n━━━━━━━━━━━━━━\n💰 مجموع دونیت‌های جمع شده:\n{don[3]:.1f} DOGS"

        if don[0]:
            await bot.send_photo(chat_id=target, photo=don[0], caption=caption_text, reply_markup=builder.as_markup())
        else:
            await bot.send_message(chat_id=target, text=caption_text, reply_markup=builder.as_markup())
        await message.answer("✅ دونیت ارسال شد")
    except Exception as e:
        await message.answer(f"❌ خطا:\n{e}")
        
async def main_runner():
    print("🔄 در حال اتصال پایدار به کلاینت ادمین...")
    await client.start()
    print("✅ سشن دائمی با موفقیت همگام‌سازی شد.")
    asyncio.create_task(cron_backup_system())
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main_runner())