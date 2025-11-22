import logging
import re
import sys
import subprocess
import importlib
from typing import Dict, List
from io import BytesIO
from datetime import datetime

# =========================
#  تنظیمات و نصب خودکار پکیج‌ها
# =========================

REQUIRED_PACKAGES = {
    "python-telegram-bot": "telegram",
    "deep-translator": "deep_translator",
    "openpyxl": "openpyxl",
}


def ensure_packages() -> None:
    """
    بررسی می‌کند که پکیج‌های مورد نیاز نصب باشند.
    اگر نصب نباشند، به صورت خودکار با pip نصب می‌کند.
    در نهایت یک پیام تایید کلی چاپ می‌شود.
    """
    print("[SETUP] Checking required Python packages...\n")

    for pkg_name, module_name in REQUIRED_PACKAGES.items():
        try:
            importlib.import_module(module_name)
            print(f"[OK] Package '{pkg_name}' already installed (module '{module_name}').")
        except ImportError:
            print(f"[INFO] Package '{pkg_name}' (module '{module_name}') not found. Installing...")
            try:
                subprocess.check_call([sys.executable, "-m", "pip", "install", pkg_name])
                # دوباره تلاش برای ایمپورت
                importlib.import_module(module_name)
                print(f"[OK] Package '{pkg_name}' installed successfully.")
            except subprocess.CalledProcessError as e:
                print(f"[ERROR] Failed to install package '{pkg_name}': {e}")
                print("[FATAL] Cannot continue without required packages. Exiting.")
                sys.exit(1)
            except ImportError as e:
                print(f"[ERROR] Package '{pkg_name}' was installed but cannot be imported: {e}")
                print("[FATAL] Cannot continue without required packages. Exiting.")
                sys.exit(1)

    print("\n[SETUP] All required packages are installed and ready.\n")


# اول مطمئن می‌شویم پکیج‌ها نصب هستند، بعد ایمپورت‌شان می‌کنیم
try:
    from telegram import (
        Update,
        InlineKeyboardButton,
        InlineKeyboardMarkup,
        ReplyKeyboardMarkup,
        KeyboardButton,
    )
    from telegram.ext import (
        ApplicationBuilder,
        CommandHandler,
        MessageHandler,
        CallbackQueryHandler,
        ContextTypes,
        filters,
    )
    from deep_translator import GoogleTranslator
except ImportError as e:
    print(f"[SETUP] ImportError detected: {e}")
    print("[SETUP] Ensuring required packages are installed via pip...\n")
    ensure_packages()
    # حالا دوباره ایمپورت می‌کنیم
    from telegram import (
        Update,
        InlineKeyboardButton,
        InlineKeyboardMarkup,
        ReplyKeyboardMarkup,
        KeyboardButton,
    )
    from telegram.ext import (
        ApplicationBuilder,
        CommandHandler,
        MessageHandler,
        CallbackQueryHandler,
        ContextTypes,
        filters,
    )
    from deep_translator import GoogleTranslator
else:
    # اگر از اول همه‌چیز نصب بود، باز هم ensure_packages را اجرا می‌کنیم
    # تا پیام تایید کلی را ببینیم
    ensure_packages()


# ============= تنظیمات اصلی ربات =============

import os
BOT_TOKEN = os.getenv("BOT_TOKEN")
  # ← توکن جدیدت اینجا

DEFAULT_TARGET_LANG = "fa"

LANGUAGES: Dict[str, str] = {
    "fa": "🇮🇷 فارسی",
    "en": "🇬🇧 English",
    "de": "🇩🇪 Deutsch",
    "fr": "🇫🇷 Français",
    "ar": "🇸🇦 العربية",
    "ru": "🇷🇺 Русский",
    "es": "🇪🇸 Español",
    "tr": "🇹🇷 Türkçe",
}

STYLE_LABELS: Dict[str, str] = {
    "neutral": "خنثی",
    "formal": "رسمی",
    "informal": "محاوره‌ای",
}

# دکمه‌های کیبورد پایینی (ReplyKeyboard)
QUICK_BTN_MAIN = "🏠 پنل اصلی"
QUICK_BTN_HELP = "📚 راهنمای ربات"
QUICK_BTN_ABOUT = "👤 سازنده ربات"
QUICK_BTN_HISTORY_EXCEL = "📊 تاریخچه با اکسل"

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger(__name__)


# ============= توابع کمکی =============

def get_user_target_lang(context: ContextTypes.DEFAULT_TYPE) -> str:
    return context.user_data.get("target_lang", DEFAULT_TARGET_LANG)


def set_user_target_lang(context: ContextTypes.DEFAULT_TYPE, lang_code: str) -> None:
    context.user_data["target_lang"] = lang_code


def get_user_style(context: ContextTypes.DEFAULT_TYPE) -> str:
    return context.user_data.get("style", "neutral")


def set_user_style(context: ContextTypes.DEFAULT_TYPE, style: str) -> None:
    if style not in STYLE_LABELS:
        style = "neutral"
    context.user_data["style"] = style


def get_style_label(style: str) -> str:
    return STYLE_LABELS.get(style, STYLE_LABELS["neutral"])


def add_to_history(
    context: ContextTypes.DEFAULT_TYPE,
    original: str,
    translated: str,
    target_lang: str,
    max_len: int = 30,
):
    """
    هر ترجمه را با زمان و زبان مقصد در تاریخچه ذخیره می‌کند.
    """
    history: List[Dict[str, str]] = context.user_data.setdefault("history", [])
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    history.append({
        "original": original,
        "translated": translated,
        "time": timestamp,
        "lang": target_lang,
    })
    if len(history) > max_len:
        history[:] = history[-max_len:]


def clear_history(context: ContextTypes.DEFAULT_TYPE) -> None:
    context.user_data["history"] = []


def get_language_label(lang_code: str) -> str:
    return LANGUAGES.get(lang_code, lang_code)


def apply_style_to_translation(text: str, style: str, target_lang: str) -> str:
    """
    روی ترجمه‌های فارسی، بسته به استایل، کمی هوشمندانه دست‌کاری می‌کنیم.
    روی زبان‌های دیگه تغییری نمی‌دیم.
    """
    if target_lang != "fa":
        return text

    original_text = text

    def multi_sub(text_local: str, patterns: List[tuple]) -> str:
        for pattern, repl in patterns:
            text_local = re.sub(pattern, repl, text_local)
        return text_local

    if style == "formal":
        # رسمی‌تر کردن
        formal_patterns = [
            (r"\bمن\s+می[‌ ]?خوام\b", "من می‌خواهم"),
            (r"\bمی[‌ ]?خوام\b", "می‌خواهم"),
            (r"\bمیخوای\b", "می‌خواهید"),
            (r"\bمی[‌ ]?خوای\b", "می‌خواهید"),
            (r"\bتو\b", "شما"),
            (r"\bبیا\b", "تشریف بیاورید"),
        ]
        text = multi_sub(text, formal_patterns)
        # حذف ایموجی‌های معمول
        text = re.sub(r"[🙂😊😄😃😂😅🤗😍😘]+", "", text)
        # اگر جمله به علامت نگارشی درست ختم نشد، نقطه اضافه کن
        stripped = text.strip()
        if stripped and stripped[-1] not in ".!?؟،":
            text = stripped + "."
    elif style == "informal":
        # محاوره‌ای‌تر کردن
        informal_patterns = [
            (r"\bمن\s+می[‌ ]?خواهم\b", "من می‌خوام"),
            (r"\bمی[‌ ]?خواهم\b", "می‌خوام"),
            (r"\bمی[‌ ]?خواهید\b", "می‌خواین"),
            (r"\bشما\b", "تو"),
            (r"\bتشریف\s+بیاورید\b", "بیاین"),
        ]
        text = multi_sub(text, informal_patterns)
        stripped = text.strip()
        if stripped and stripped[-1] not in "!؟🙂😊😄😃😂😅":
            text = stripped + " 🙂"
    else:
        # خنثی
        return text

    # اگر به هر دلیل چیزی خیلی خراب شد، متن اصلی را برگردان
    if not text:
        return original_text
    return text


async def send_history_excel(chat, user_id: int, context: ContextTypes.DEFAULT_TYPE) -> None:
    """
    خروجی اکسل از تاریخچه (برای دکمه «📊 تاریخچه با اکسل» در کیبورد پایینی)
    """
    history: List[Dict[str, str]] = context.user_data.get("history", [])
    if not history:
        await chat.send_message("📜 هیچ ترجمه‌ای برای خروجی اکسل وجود ندارد.")
        return

    try:
        from openpyxl import Workbook
    except ImportError:
        # در تئوری نباید اینجا برسیم چون بالاتر ensure_packages کردیم،
        # ولی اگر pip مشکل داشت، این پیام را می‌بینی.
        await chat.send_message(
            "برای ساختن فایل اکسل باید کتابخانه openpyxl نصب باشد:\n"
            "pip install openpyxl"
        )
        return

    wb = Workbook()
    ws = wb.active
    ws.title = "Translations"
    ws.append(["Time", "Target language", "Original", "Translated"])

    for item in history:
        t = item.get("time", "")
        lang_code = item.get("lang", "")
        lang_label = get_language_label(lang_code)
        ws.append([t, lang_label, item.get("original", ""), item.get("translated", "")])

    bio = BytesIO()
    wb.save(bio)
    bio.seek(0)
    filename = f"translation_history_{user_id}.xlsx"

    await chat.send_document(
        document=bio,
        filename=filename,
        caption="📊 تاریخچه ترجمه‌های شما به صورت فایل اکسل",
    )


# ============= کیبوردها =============

def build_language_keyboard() -> InlineKeyboardMarkup:
    buttons = []
    row = []

    for idx, (code, label) in enumerate(LANGUAGES.items(), start=1):
        row.append(
            InlineKeyboardButton(
                text=label,
                callback_data=f"setlang_{code}",
            )
        )
        if idx % 2 == 0:
            buttons.append(row)
            row = []
    if row:
        buttons.append(row)

    buttons.append(
        [InlineKeyboardButton("🏠 بازگشت به پنل اصلی", callback_data="open_main_menu")]
    )

    return InlineKeyboardMarkup(buttons)


def build_main_menu_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton("🌐 تغییر زبان", callback_data="open_lang_menu"),
            InlineKeyboardButton("📜 تاریخچه ترجمه‌ها", callback_data="show_history"),
        ],
        [
            InlineKeyboardButton("ℹ️ راهنمای ربات", callback_data="show_help"),
            InlineKeyboardButton("⚙️ تنظیمات پیشرفته", callback_data="open_settings"),
        ],
        [
            InlineKeyboardButton("👤 درباره سازنده", callback_data="show_about"),
        ],
    ])


def build_settings_keyboard(current_style: str) -> InlineKeyboardMarkup:
    def style_btn(style: str, emoji: str) -> InlineKeyboardButton:
        active = "✅" if style == current_style else "⚪️"
        text = f"{active} {emoji} {STYLE_LABELS[style]}"
        return InlineKeyboardButton(text, callback_data=f"set_style_{style}")

    buttons = [
        [
            style_btn("neutral", "💤"),
            style_btn("formal", "🏛"),
        ],
        [
            style_btn("informal", "💬"),
        ],
        [
            InlineKeyboardButton("🧹 پاک‌کردن تاریخچه", callback_data="clear_history"),
        ],
        [
            InlineKeyboardButton("🏠 بازگشت به پنل اصلی", callback_data="open_main_menu"),
        ],
    ]
    return InlineKeyboardMarkup(buttons)


def build_reply_keyboard() -> ReplyKeyboardMarkup:
    keyboard = [
        [KeyboardButton(QUICK_BTN_MAIN)],
        [KeyboardButton(QUICK_BTN_HELP), KeyboardButton(QUICK_BTN_ABOUT)],
        [KeyboardButton(QUICK_BTN_HISTORY_EXCEL)],
    ]
    return ReplyKeyboardMarkup(keyboard, resize_keyboard=True)


# ============= متن پیام‌ها =============

def get_main_menu_text(user_name: str, context: ContextTypes.DEFAULT_TYPE) -> str:
    target_lang = get_user_target_lang(context)
    lang_label = get_language_label(target_lang)
    style_label = get_style_label(get_user_style(context))

    return (
        f"سلام {user_name} 👋\n\n"
        "من ربات مترجم هستم، هر متنی بفرستی برات ترجمه می‌کنم ✨\n\n"
        f"🌐 زبان مقصد فعلی: {lang_label}\n"
        f"🎛 سبک ترجمه: {style_label}\n\n"
        "از منوی زیر می‌تونی ادامه بدی:"
    )


def get_help_text() -> str:
    return (
        "📚 راهنمای ربات مترجم\n\n"
        "1) یک متن بفرست تا برات ترجمه کنم.\n"
        "2) از «تغییر زبان» برای عوض‌کردن زبان مقصد استفاده کن.\n"
        "3) تاریخچه ترجمه‌ها را از منوی شیشه‌ای ببین.\n"
        "4) با دکمه «📊 تاریخچه با اکسل» می‌تونی خروجی اکسل بگیری.\n"
        "5) در «تنظیمات پیشرفته» سبک ترجمه و تاریخچه را مدیریت کن.\n"
    )


def get_about_text() -> str:
    return (
        "👤 درباره سازنده\n\n"
        "این ربات توسط Ali H B ساخته شده است.\n"
        "امیدوارم برات مفید و کاربردی باشه ✨"
    )


# ============= کمک‌هندلر برای ارسال منوها =============

async def send_main_panel(chat, user_name: str, context: ContextTypes.DEFAULT_TYPE) -> None:
    text = get_main_menu_text(user_name, context)

    await chat.send_message(
        text,
        reply_markup=build_main_menu_keyboard(),
    )
    await chat.send_message(
        "⬇️ دکمه‌های سریع پایین چت همیشه در دسترس‌اند:",
        reply_markup=build_reply_keyboard(),
    )


async def send_help(chat) -> None:
    await chat.send_message(
        get_help_text(),
        reply_markup=build_reply_keyboard(),
    )


async def send_about(chat) -> None:
    await chat.send_message(
        get_about_text(),
        reply_markup=build_reply_keyboard(),
    )


# ============= هندلر دستورات =============

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    chat = update.effective_chat
    await send_main_panel(chat, user.first_name or "", context)


async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await send_help(update.effective_chat)


async def set_language_menu(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    target_lang = get_user_target_lang(context)
    lang_label = get_language_label(target_lang)
    text = f"🌐 زبان فعلی: {lang_label}\n\nیک زبان جدید انتخاب کن:"

    await update.message.reply_text(
        text,
        reply_markup=build_language_keyboard(),
    )
    await update.message.reply_text(
        "⬇️ دکمه‌های سریع:",
        reply_markup=build_reply_keyboard(),
    )


# ============= هندلر دکمه‌های شیشه‌ای =============

async def button_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer()
    data = query.data or ""
    chat = query.message.chat

    # منوی اصلی
    if data == "open_main_menu":
        await send_main_panel(chat, query.from_user.first_name or "", context)
        return

    # منوی انتخاب زبان
    if data == "open_lang_menu":
        lang_label = get_language_label(get_user_target_lang(context))
        text = f"🌐 زبان فعلی: {lang_label}\n\nزبان جدید را انتخاب کن:"
        try:
            await query.edit_message_text(
                text,
                reply_markup=build_language_keyboard(),
            )
        except Exception as e:
            logger.exception("Error editing language menu: %s", e)
            await chat.send_message(
                text,
                reply_markup=build_language_keyboard(),
            )
        return

    # انتخاب زبان
    if data.startswith("setlang_"):
        lang_code = data.replace("setlang_", "", 1)
        if lang_code not in LANGUAGES:
            await chat.send_message("❌ زبان انتخابی نامعتبر است.")
            return

        set_user_target_lang(context, lang_code)
        lang_label = get_language_label(lang_code)
        text = (
            "✅ زبان مقصد با موفقیت تغییر کرد.\n\n"
            f"زبان جدید: {lang_label}\n\n"
            "حالا یک متن بفرست یا از منوی زیر استفاده کن:"
        )
        try:
            await query.edit_message_text(
                text,
                reply_markup=build_main_menu_keyboard(),
            )
        except Exception as e:
            logger.exception("Error editing after setlang: %s", e)
            await chat.send_message(
                text,
                reply_markup=build_main_menu_keyboard(),
            )
        await chat.send_message(
            "⬇️ دکمه‌های سریع:",
            reply_markup=build_reply_keyboard(),
        )
        return

    # راهنما
    if data == "show_help":
        try:
            await query.edit_message_text(
                get_help_text(),
                reply_markup=InlineKeyboardMarkup(
                    [[InlineKeyboardButton("🏠 بازگشت به پنل اصلی", callback_data="open_main_menu")]]
                ),
            )
        except Exception as e:
            logger.exception("Error editing help: %s", e)
            await send_help(chat)
        return

    # تاریخچه (نمایش متنی، مثل قبل)
    if data == "show_history":
        history: List[Dict[str, str]] = context.user_data.get("history", [])
        if not history:
            text = "📜 هنوز هیچ ترجمه‌ای در تاریخچه ثبت نشده است."
        else:
            lines = ["📜 تاریخچه آخرین ترجمه‌ها:\n"]
            for idx, item in enumerate(history[-10:][::-1], start=1):
                lines.append(
                    f"{idx}. 🔤 {item.get('original','')}\n   🔁 {item.get('translated','')}\n"
                )
            text = "\n".join(lines)

        try:
            await query.edit_message_text(
                text,
                reply_markup=InlineKeyboardMarkup(
                    [[InlineKeyboardButton("🏠 بازگشت به پنل اصلی", callback_data="open_main_menu")]]
                ),
            )
        except Exception as e:
            logger.exception("Error editing history: %s", e)
            await chat.send_message(
                text,
                reply_markup=build_reply_keyboard(),
            )
        return

    # درباره سازنده
    if data == "show_about":
        try:
            await query.edit_message_text(
                get_about_text(),
                reply_markup=InlineKeyboardMarkup(
                    [[InlineKeyboardButton("🏠 بازگشت به پنل اصلی", callback_data="open_main_menu")]]
                ),
            )
        except Exception as e:
            logger.exception("Error editing about: %s", e)
            await send_about(chat)
        return

    # تنظیمات پیشرفته
    if data == "open_settings":
        current_style = get_user_style(context)
        text = (
            "⚙️ تنظیمات پیشرفته ترجمه\n\n"
            "در این بخش می‌تونی سبک نمایش ترجمه و تاریخچه را مدیریت کنی."
        )
        try:
            await query.edit_message_text(
                text,
                reply_markup=build_settings_keyboard(current_style),
            )
        except Exception as e:
            logger.exception("Error opening settings: %s", e)
            await chat.send_message(
                text,
                reply_markup=build_settings_keyboard(current_style),
            )
        return

    # تغییر سبک ترجمه
    if data.startswith("set_style_"):
        style = data.replace("set_style_", "", 1)
        set_user_style(context, style)
        current_style = get_user_style(context)
        text = (
            "✅ سبک ترجمه به‌روزرسانی شد.\n\n"
            f"سبک فعلی: {get_style_label(current_style)}"
        )
        try:
            await query.edit_message_text(
                text,
                reply_markup=build_settings_keyboard(current_style),
            )
        except Exception as e:
            logger.exception("Error setting style: %s", e)
            await chat.send_message(
                text,
                reply_markup=build_settings_keyboard(current_style),
            )
        return

    # پاک‌کردن تاریخچه
    if data == "clear_history":
        clear_history(context)
        text = "🧹 تاریخچه ترجمه‌ها برای این حساب پاک شد."
        try:
            await query.edit_message_text(
                text,
                reply_markup=build_settings_keyboard(get_user_style(context)),
            )
        except Exception as e:
            logger.exception("Error clearing history: %s", e)
            await chat.send_message(
                text,
                reply_markup=build_settings_keyboard(get_user_style(context)),
            )
        return

    await chat.send_message("❌ دکمه نامعتبر است.")


# ============= هندلر دکمه‌های کیبورد پایینی =============

async def quick_buttons_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    text = update.message.text
    chat = update.effective_chat
    user = update.effective_user

    if text == QUICK_BTN_MAIN:
        await send_main_panel(chat, user.first_name or "", context)
    elif text == QUICK_BTN_HELP:
        await send_help(chat)
    elif text == QUICK_BTN_ABOUT:
        await send_about(chat)
    elif text == QUICK_BTN_HISTORY_EXCEL:
        await send_history_excel(chat, user.id, context)
    else:
        await update.message.reply_text("این دکمه شناخته نشد 🤔")


# ============= هندلر ترجمه پیام‌ها =============

async def translate_message(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message or not update.message.text:
        return

    original_text = update.message.text.strip()
    if not original_text:
        return

    # اگر متن یکی از دکمه‌های کیبورد پایینی بود، نباید ترجمه بشه
    if original_text in {QUICK_BTN_MAIN, QUICK_BTN_HELP, QUICK_BTN_ABOUT, QUICK_BTN_HISTORY_EXCEL}:
        return

    target_lang = get_user_target_lang(context)
    lang_label = get_language_label(target_lang)
    style = get_user_style(context)
    style_label = get_style_label(style)

    try:
        translated = GoogleTranslator(source="auto", target=target_lang).translate(original_text)
        translated = apply_style_to_translation(translated, style, target_lang)

        add_to_history(context, original_text, translated, target_lang)

        response = (
            "🔤 متن اصلی:\n"
            f"{original_text}\n\n"
            f"🌐 زبان مقصد: {lang_label}\n"
            f"🎛 سبک ترجمه: {style_label}\n\n"
            f"🔁 ترجمه:\n{translated}"
        )

        await update.message.reply_text(
            response,
            reply_markup=build_reply_keyboard(),
        )

    except Exception as e:
        logger.exception("خطا در ترجمه: %s", e)
        await update.message.reply_text(
            "❌ خطا در ترجمه! چند لحظه بعد دوباره امتحان کن.",
            reply_markup=build_reply_keyboard(),
        )


# ============= اجرای ربات =============

def main() -> None:
    application = ApplicationBuilder().token(BOT_TOKEN).build()

    # دستورات
    application.add_handler(CommandHandler("start", start))
    application.add_handler(CommandHandler("help", help_command))
    application.add_handler(CommandHandler("setlang", set_language_menu))

    # دکمه‌های شیشه‌ای
    application.add_handler(CallbackQueryHandler(button_handler))

    # دکمه‌های کیبورد پایینی – باید قبل از ترجمه باشد
    quick_pattern = (
        f"^({re.escape(QUICK_BTN_MAIN)}|"
        f"{re.escape(QUICK_BTN_HELP)}|"
        f"{re.escape(QUICK_BTN_ABOUT)}|"
        f"{re.escape(QUICK_BTN_HISTORY_EXCEL)})$"
    )
    application.add_handler(
        MessageHandler(filters.TEXT & filters.Regex(quick_pattern), quick_buttons_handler)
    )

    # بقیه متن‌ها → ترجمه
    application.add_handler(
        MessageHandler(filters.TEXT & ~filters.COMMAND, translate_message)
    )

    print("[BOT] Starting bot with polling...")
    application.run_polling()


if __name__ == "__main__":
    main()
