from telegram import Update, InlineKeyboardMarkup, InlineKeyboardButton, ReplyKeyboardMarkup, KeyboardButton
from telegram.ext import ApplicationBuilder, CommandHandler, MessageHandler, CallbackQueryHandler, ContextTypes, filters
import datetime
import random
import html
import telegram.error
import re # Regulyar ifodalarni import qilamiz

# --- KONSTANTALAR VA LUG'ATLAR ---

# 🛑 BOT_TOKEN va ADMINS ni almashtirishni unutmang!
BOT_TOKEN = "8579619478:AAFqQOxBMQPdnWJK3szhZeqFtnn5ZDhBfUw" 
ADMINS = [7328613538, 6189856240, 6787588483, 6963881809] 

# MAJBURIY KANAL SOZLASH
REQUIRED_CHANNELS = [
    {"id": "@getmyosdfgh", "link": "https://t.me/getmyosdfgh", "name": "Bosh Kanal"},
    {"id": "@getmyoshtgd", "link": "https://t.me/getmyoshtgd", "name": "Test Kanali"}
]

# user_id: {joined, active, test_done, test_score, test_activity, variant_scores, variant_activity, saved_variant_answers}
users = {}

# Standart test ma'lumotlari
questions_standard = [
    {"text": "1) Ekub(12, 18) nima?", "opts": ["6", "12", "18", "24"], "ans": "6"},
    {"text": "10) Funksiya f(x)=x²-5x+6=0, ildizlar", "opts": ["x=2 yoki x=3", "x=1 yoki x=6", "x=-2 yoki x=-3", "x=3 yoki x=4"], "ans": "x=2 yoki x=3"}
]

# Dinamik testlar lug'ati
tests = {
    1: {
        "name": "Standart Matematika Testi",
        "creator_id": ADMINS[0],
        "created_at": datetime.datetime.now(),
        "questions": [{"text": q["text"], "options": q["opts"], "ans": q["ans"]} for q in questions_standard]
    }
}
next_test_id = max(tests.keys(), default=0) + 1

# Variantlar bazasi (variant_set_name: {data})
variant_sets = {
    "SAT 15-talik (Matnli)": {
        "creator_id": ADMINS[0],
        "created_at": datetime.datetime.now(),
        "total_questions": 15, # Asl savollar soni
        "correct_answers": ["A", "B", "C", "D", "A", "B", "C", "D", "A", "B", "C", "D", "A", "B", "C"], # JAVOB FORMATI O'ZGARTIRILDI
    }
}

# Variant kiritish jarayonidagi vaqtincha ma'lumotlar
admin_adding_variant = {}    # admin_id : {"step": 1, "name": nomi, "answers": []}
user_entering_variants = {} # user_id : {"set_name": name, "start_time": datetime} # q_index, score, user_answers endi text_inputda emas, balki variant_sets/users da nazorat qilinadi.
# -----------------------------------------------------------------

# --- YORDAMCHI FUNKSIYALAR ---

def get_user_data(user_id):
    if user_id not in users:
        users[user_id] = {
            "joined": datetime.datetime.now(),
            "active": 0,
            "test_done": {}, 
            "test_score": {}, 
            "test_activity": {},
            "variant_scores": {}, 
            "variant_activity": {},
            "saved_variant_answers": {} 
        }
    return users[user_id]

def format_duration(seconds):
    """Vaqtni (sekundlarda) HH:MM:SS formatiga o'tkazadi."""
    if seconds is None: return "N/A"
    seconds = int(seconds)
    hours = seconds // 3600
    minutes = (seconds % 3600) // 60
    seconds = seconds % 60
    return f"{hours:02d}:{minutes:02d}:{seconds:02d}"

def calculate_total_score(user_data):
    """Umumiy ballni (Test + Variant) hisoblaydi"""
    test_score = sum(user_data.get("test_score", {}).values())
    variant_score = sum(user_data.get("variant_scores", {}).values())
    return test_score + variant_score

async def check_subscription(user_id: int, context: ContextTypes.DEFAULT_TYPE):
    """Foydalanuvchining barcha majburiy kanallarga obunasini tekshiradi."""
    if user_id in ADMINS: return [] 
    not_subscribed_channels = []
    for channel in REQUIRED_CHANNELS:
        try:
            member = await context.bot.get_chat_member(chat_id=channel["id"], user_id=user_id)
            if member.status in ["left", "kicked"]:
                not_subscribed_channels.append(channel)
        except Exception:
            not_subscribed_channels.append(channel) 
    return not_subscribed_channels

async def send_subscription_message(update: Update, not_subscribed_channels: list):
    """Obuna bo'lmagan foydalanuvchiga xabar va tugmalarni yuboradi."""
    text = "🛑 **Botdan foydalanish uchun quyidagi kanallarga obuna bo'lishingiz shart:**"
    keyboard = []
    for i, channel in enumerate(not_subscribed_channels, 1):
        text += f"\n👉 {i}. [{channel['name']}]({channel['link']})"
        keyboard.append([InlineKeyboardButton(f"➕ Obuna bo‘lish ({channel['name']})", url=channel['link'])])
    keyboard.append([InlineKeyboardButton("✅ Obuna bo‘ldim, tekshirish", callback_data="check_subs")])
    if update.callback_query:
        try:
            await update.callback_query.message.edit_text(
                text, reply_markup=InlineKeyboardMarkup(keyboard), parse_mode="Markdown", disable_web_page_preview=True
            )
        except telegram.error.BadRequest as e:
            if "Message is not modified" in str(e): pass
            else: raise e
    else:
        await update.message.reply_text(
            text, reply_markup=InlineKeyboardMarkup(keyboard), parse_mode="Markdown", disable_web_page_preview=True
        )

def clear_user_session(user_id, context):
    """Foydalanuvchining joriy barcha ishchi sessiyalarini bekor qiladi."""
    
    keys_to_clear = ["current_test", "q_index", "score", "creating_test", "new_test", "q_number", "current_question"]
    for key in keys_to_clear:
        context.user_data.pop(key, None)

    if user_id in ADMINS and user_id in admin_adding_variant:
        admin_adding_variant.pop(user_id, None)

    if user_id in user_entering_variants:
        user_entering_variants.pop(user_id, None)
    
# --- COMMAND HANDLERS va Boshqa Funktsiyalar (O'zgartirilmagan qismlar) ---
# ... (start, reload_command, check_subs_callback, cabinet, rating, about, members, start_user_test, select_test, send_question, answer, manage_tests, admin_callback funksiyalari o'zgarishsiz qoladi) ...

# Qulaylik uchun to'liq kodning o'zgaruvchi qismlarini joylashtiramiz

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.message.from_user
    user_id = user.id
    get_user_data(user_id)
    
    clear_user_session(user_id, context)
    
    not_subscribed = await check_subscription(user_id, context)
    
    if not_subscribed:
        await send_subscription_message(update, not_subscribed)
        return

    keyboard = [
        [KeyboardButton("/start")],
        [KeyboardButton("📝 Testni boshlash"), KeyboardButton("📝 Variant ishlash")],
        [KeyboardButton("👤 Mening kabinetim"), KeyboardButton("📈 Reyting")],
        [KeyboardButton("ℹ️ About")]
    ]
    if user_id in ADMINS:
        keyboard.append([KeyboardButton("🛠 Testlarni Boshqarish"), KeyboardButton("📊 Statistika"), KeyboardButton("👥 Members")])

    reply_markup = ReplyKeyboardMarkup(keyboard, resize_keyboard=True)
    await update.message.reply_text("Assalomu alaykum! Botga xush kelibsiz 😊", reply_markup=reply_markup)

async def reload_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.message.from_user.id
    
    clear_user_session(user_id, context)
    
    not_subscribed = await check_subscription(user_id, context)
    
    if not_subscribed:
        await send_subscription_message(update, not_subscribed)
        return

    keyboard = [
        [KeyboardButton("/start")],
        [KeyboardButton("📝 Testni boshlash"), KeyboardButton("📝 Variant ishlash")],
        [KeyboardButton("👤 Mening kabinetim"), KeyboardButton("📈 Reyting")],
        [KeyboardButton("ℹ️ About")]
    ]
    if user_id in ADMINS:
        keyboard.append([KeyboardButton("🛠 Testlarni Boshqarish"), KeyboardButton("📊 Statistika"), KeyboardButton("👥 Members")])

    reply_markup = ReplyKeyboardMarkup(keyboard, resize_keyboard=True)
    
    await update.message.reply_text("🔄 **Qayta yuklandi (Reload).** Barcha joriy jarayonlar bekor qilindi.", reply_markup=reply_markup, parse_mode="Markdown")

async def check_subs_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer(text="Obuna tekshirilmoqda...", show_alert=False) 
    user_id = query.from_user.id
    
    not_subscribed = await check_subscription(user_id, context)
    
    if not not_subscribed:
        await query.message.edit_text("✅ Rahmat! Barcha kanallarga obuna bo‘ldingiz. Endi botdan to‘liq foydalanishingiz mumkin.")
        
        keyboard = [
            [KeyboardButton("/start")],
            [KeyboardButton("📝 Testni boshlash"), KeyboardButton("📝 Variant ishlash")],
            [KeyboardButton("👤 Mening kabinetim"), KeyboardButton("📈 Reyting")],
            [KeyboardButton("ℹ️ About")]
        ]
        if user_id in ADMINS:
            keyboard.append([KeyboardButton("🛠 Testlarni Boshqarish"), KeyboardButton("📊 Statistika"), KeyboardButton("👥 Members")])
        reply_markup = ReplyKeyboardMarkup(keyboard, resize_keyboard=True)
        await context.bot.send_message(user_id, "Bosh menyu:", reply_markup=reply_markup)

    else:
        await send_subscription_message(update, not_subscribed)

async def cabinet(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.message.from_user.id
    not_subscribed = await check_subscription(user_id, context)
    if not_subscribed: await send_subscription_message(update, not_subscribed); return
        
    u = get_user_data(user_id)
    username = update.message.from_user.full_name
    rating_list = sorted(users.items(), key=lambda x: (-calculate_total_score(x[1]), -x[1].get("active", 0), x[1]["joined"]))
    place = next((i + 1 for i, (uid, _) in enumerate(rating_list) if uid == user_id), len(users) + 1)
    total_s = calculate_total_score(u)
    total_t = len(u.get("test_done", {}))
    total_v = len(u.get("variant_scores", {}))
    test_details = ""
    for tid, is_done in u.get("test_done", {}).items():
        if is_done and tid in tests:
            test_name = tests[tid]['name']
            score = u['test_score'].get(tid, 0)
            activity_list = u["test_activity"].get(tid, [])
            time_spent_str = format_duration((activity_list[-1] - activity_list[0]).total_seconds()) if len(activity_list) > 1 else "N/A"
            test_details += f"  - 📝 Test: {test_name[:30]}...: **{score}** ball, vaqt: {time_spent_str}\n"

    variant_details = ""
    for vname, score in u.get("variant_scores", {}).items():
        v_activity = u.get("variant_activity", {}).get(vname, [])
        time_spent_str = format_duration((v_activity[-1] - v_activity[0]).total_seconds()) if len(v_activity) > 1 else "N/A"
        
        user_answers_list = u.get("saved_variant_answers", {}).get(vname, [])
        answer_preview = ", ".join(user_answers_list[:5]) + ("..." if len(user_answers_list) > 5 else "")
        answers_count = len(user_answers_list)
        total_q = variant_sets.get(vname, {}).get("total_questions", "N/A")
        
        variant_details += (
            f"  - 🔢 Variant: {vname}: **{score}** / {total_q} ball\n"
            f"    Javoblar soni: {answers_count}\n"
            f"    Sarflangan vaqt: {time_spent_str}\n"
            f"    Kiritilgan javoblar: {answer_preview}\n"
        )

    text = (
        f"👤 **Mening kabinetim**\n"
        f"🔰 Ism: {username}\n"
        f"📅 Botga qo‘shilgan: {u['joined'].strftime('%Y-%m-%d %H:%M')}\n"
        f"🔥 Aktivlik: {u.get('active', 0)}\n"
        f"📝 Umumiy yechilgan: {total_t} ta test, {total_v} ta variant\n"
        f"💯 **Umumiy ball: {total_s}**\n"
        f"🏆 Reytingdagi o‘rni: **{place}-o‘rin**\n\n"
        f"**Natijalar:**\n{test_details}{variant_details}"
    )

    await update.message.reply_text(text, parse_mode="Markdown")

async def rating(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.message.from_user.id
    not_subscribed = await check_subscription(user_id, context)
    if not_subscribed: await send_subscription_message(update, not_subscribed); return
        
    sorted_users = sorted(users.items(), key=lambda x: (-calculate_total_score(x[1]), -x[1].get("active", 0), x[1]["joined"]))
    text = "🏆 **TOP Reyting**\n\n"
    for i, (uid, data) in enumerate(sorted_users[:10], start=1):
        try: chat = await context.bot.get_chat(uid); name = chat.full_name
        except Exception: name = f"ID:{uid}"
        score = calculate_total_score(data); activity = data.get('active', 0)
        text += f"**{i}.** {name} — **{score}** ball, Aktivlik: {activity}\n"
    await update.message.reply_text(text, parse_mode="Markdown")

async def about(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.message.from_user.id
    not_subscribed = await check_subscription(user_id, context)
    if not_subscribed: await send_subscription_message(update, not_subscribed); return
    text = """
🌟 Assalomu alaykum! Botga xush kelibsiz!
🤖 Bu bot Matematika va SAT Math uchun test botidir.
📚 Teacher:
👨‍🏫 Dilshod Saydullayev

🌐 Farqi yuq ishlarga mas'ul:
💡 Ravshan — @ravshanstyle

🔢 Matematik:
🧮 Black13_lyac — @Black13_lyac

🥴 Zerikish time:
😎 Commander — @Vathella

😩 Siqilish time:
💬 Navro'zbek — @Siddiqov571

🛡️ Admin:
👤 Admin — @mywifeisaurora

💻 Coder:
🧑‍💻 Admin — @mywifeisaurora

📨 Murojaat uchun:
✉️ Admin — @mywifeisaurora

📞 Aloqa uchun:
☎️ Admin — @mywifeisaurora

📢 Kanal va Guruhlarga qo‘shilish uchun:
🔗 Admin — @mywifeisaurora

🆘 Yordam uchun:
🛠️ Admin — @mywifeisaurora

⚠️ Siyosiy muammolar uchun:
📌 Admin — @mywifeisaurora
 
🆕 Bot yaratib berish:
💭 Admin — @mywifeisaurora
"""
    await update.message.reply_text(text)

async def members(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.message.from_user.id
    if user_id not in ADMINS:
        await update.message.reply_text("❌ Bu bo‘lim faqat adminlar uchun!")
        return
    text = "<b>👥 Botdagi barcha foydalanuvchilar</b>\n\n"
    for uid, data in users.items():
        try:
            chat = await context.bot.get_chat(uid)
            name = html.escape(chat.full_name)
            username = f"@{html.escape(chat.username)}" if chat.username else "Username yo‘q"
        except:
            name = "Noma’lum foydalanuvchi"
            username = "Username yo‘q"
        total_tests_done = len(data.get("test_done", {}))
        total_variant_done = len(data.get("variant_scores", {}))
        total_score = calculate_total_score(data)
        text += (f"🔹 <b>{name}</b>\n  {username}\n  ID: <code>{uid}</code>\n  Aktivlik: {data.get('active', 0)}\n  Testlar: {total_tests_done} ta, Variantlar: {total_variant_done} ta, Jami ball: {total_score}\n\n")
    await update.message.reply_text(text, parse_mode="HTML")

async def start_user_test(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.message.from_user.id
    not_subscribed = await check_subscription(user_id, context)
    if not_subscribed: await send_subscription_message(update, not_subscribed); return
    if not tests: await update.message.reply_text("Hozircha test mavjud emas."); return
    buttons = [[InlineKeyboardButton(f"{t['name']} (savollar: {len(t['questions'])})",
                                     callback_data=f"test_{tid}")] for tid, t in tests.items()]
    await update.message.reply_text("📝 Qaysi testni boshlamoqchisiz?", reply_markup=InlineKeyboardMarkup(buttons))

async def select_test(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query; await query.answer(); user_id = query.from_user.id
    not_subscribed = await check_subscription(user_id, context)
    if not_subscribed: await send_subscription_message(update, not_subscribed); return
    test_id = int(query.data.split("_")[1])
    user_data = get_user_data(user_id)
    if test_id not in tests: await query.message.edit_text("❌ Bunday test mavjud emas!"); return
    if user_data.get("test_done", {}).get(test_id) and user_id not in ADMINS:
        await query.message.edit_text(f"❌ Siz *{tests[test_id]['name']}* testini allaqachon ishlagansiz! Ballingiz: {user_data.get('test_score', {}).get(test_id, 0)}", parse_mode="Markdown"); return
    context.user_data["current_test"] = test_id; context.user_data["q_index"] = 0; context.user_data["score"] = 0
    await send_question(update, context)

async def send_question(update: Update, context: ContextTypes.DEFAULT_TYPE):
    test_id = context.user_data["current_test"]; idx = context.user_data["q_index"]; q = tests[test_id]["questions"][idx]
    opts = q["options"].copy(); random.shuffle(opts)
    buttons = [[InlineKeyboardButton(opt, callback_data=f"ans_{opt}_{test_id}_{idx}")] for opt in opts]
    markup = InlineKeyboardMarkup(buttons)
    text_to_send = f"*{tests[test_id]['name']}*\n\nSavol {idx + 1} / {len(tests[test_id]['questions'])}:\n{q['text']}"
    if update.callback_query: await update.callback_query.message.edit_text(text_to_send, reply_markup=markup, parse_mode="Markdown")
    else: await update.message.reply_text(text_to_send, reply_markup=markup, parse_mode="Markdown")

async def answer(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query; await query.answer(); user_id = query.from_user.id
    user_data = get_user_data(user_id); not_subscribed = await check_subscription(user_id, context)
    if not_subscribed: await send_subscription_message(update, not_subscribed); return
    try:
        data_parts = query.data.split("_"); ans = data_parts[1]; test_id = int(data_parts[2]); idx = int(data_parts[3])
    except Exception: return
    if test_id != context.user_data.get("current_test") or idx != context.user_data.get("q_index"): return
    user_data["active"] += 1; current_time = datetime.datetime.now()
    if test_id not in user_data["test_activity"]: user_data["test_activity"][test_id] = []
    user_data["test_activity"][test_id].append(current_time)
    current_question = tests[test_id]["questions"][idx]
    if ans == current_question["ans"]: context.user_data["score"] += 1
    context.user_data["q_index"] += 1
    if context.user_data["q_index"] == len(tests[test_id]["questions"]):
        final_score = context.user_data["score"]; activity_list = user_data["test_activity"].get(test_id, [])
        time_spent_str = format_duration((activity_list[-1] - activity_list[0]).total_seconds()) if len(activity_list) > 1 else "N/A"
        user_data["test_done"][test_id] = True; user_data["test_score"][test_id] = final_score
        await query.message.edit_text(f"✔ *{tests[test_id]['name']}* testi tugadi!\nBall: **{final_score}** / {len(tests[test_id]['questions'])}\nSarflangan vaqt: {time_spent_str}", parse_mode="Markdown")
        context.user_data.pop("current_test", None); context.user_data.pop("q_index", None); context.user_data.pop("score", None); return
    await send_question(update, context)


# --- ADMIN FUNKSIYALARI ---

async def manage_tests(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.message.from_user.id
    if user_id not in ADMINS: await update.message.reply_text("❌ Bu bo‘lim faqat adminlar uchun!"); return
    
    variant_info = f" Variant to‘plamlari: {len(variant_sets)} ta" if variant_sets else " Variantlar: Yo'q"

    buttons = [
        [InlineKeyboardButton("➕ Test yaratish", callback_data="create_test")],
        [InlineKeyboardButton("🔢 Variant qo'shish", callback_data="add_variant_set")], 
        [InlineKeyboardButton("🗑 Variantlarni o‘chirish", callback_data="delete_variant_set")],
        [InlineKeyboardButton("✏️ Testni tahrirlash", callback_data="edit_test")],
        [InlineKeyboardButton("🗑 Testni o‘chirish", callback_data="delete_test")],
    ]
    await update.message.reply_text(f"🛠 **Testlarni boshqarish**:\n{variant_info}", reply_markup=InlineKeyboardMarkup(buttons), parse_mode="Markdown")


async def admin_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    global next_test_id, variant_sets
    query = update.callback_query
    await query.answer()
    user_id = query.from_user.id
    
    data = query.data
    if user_id not in ADMINS: 
        await query.message.edit_text("❌ Siz admin emassiz!")
        return
    
    # --- VARIANT QO'SHISHNI BOSHLASH (YANGI OQIM) ---
    if data == "add_variant_set":
        # ADMIN ENDI FAQAT NOMI KIRITADI, QOLGANINI TEXT_INPUT DA KUTILADI (STEP 2 ga o'tiladi)
        admin_adding_variant[user_id] = {"step": 1, "name": None}
        await query.message.edit_text("📝 Variant to'plami nomini kiriting:")
        return

    # --- VARIANTLARNI O'CHIRISH (To'plam bo'yicha) ---
    if data == "delete_variant_set":
        if not variant_sets: await query.message.edit_text("❌ Variantlar to‘plami mavjud emas."); return
        buttons = [];
        for name in variant_sets.keys(): buttons.append([InlineKeyboardButton(f"🗑 {name}", callback_data=f"del_vset_{name}")])
        buttons.append([InlineKeyboardButton("❌ Bekor qilish", callback_data="manage_tests_back")])
        await query.message.edit_text("❓ Qaysi variant to‘plamini o‘chirmoqchisiz?", reply_markup=InlineKeyboardMarkup(buttons))
        return

    if data.startswith("del_vset_"):
        set_name = data.split("del_vset_")[1]
        buttons = [
            [InlineKeyboardButton(f"✅ Ha, {set_name} ni o‘chirish", callback_data=f"confirm_del_vset_{set_name}")],
            [InlineKeyboardButton("❌ Yo‘q, bekor qilish", callback_data="delete_variant_set")]
        ]
        await query.message.edit_text(f"⚠️ Ishonchingiz komilmi? *{set_name}* to‘plamini o‘chirish, uning barcha ma'lumotlarini o‘chiradi.", reply_markup=InlineKeyboardMarkup(buttons), parse_mode="Markdown")
        return

    if data.startswith("confirm_del_vset_"):
        set_name = data.split("confirm_del_vset_")[1]
        if set_name in variant_sets: del variant_sets[set_name]; await query.message.edit_text(f"🗑 *{set_name}* variantlar to‘plami o‘chirildi!")
        else: await query.message.edit_text("❌ Bunday variant to‘plami topilmadi.")
        return

    elif data == "manage_tests_back": await manage_tests(update, context); return
    
    # --- TEST YARATISHNI BOSHLASH ---
    elif data == "create_test":
        context.user_data["creating_test"] = True; context.user_data["new_test"] = {"questions": []}
        context.user_data["q_number"] = 1; await query.message.edit_text("Test nomini kiriting:")
        return
    
    # --- TESTNI O'CHIRISH VA TAHRIRLASH ---
    elif data.startswith("confirmdel_"):
        try: test_id = int(data.split("_")[1])
        except ValueError: await query.message.edit_text("Xato test IDsi!"); return
        if test_id in tests: tests.pop(test_id); await query.message.edit_text("✅ Test o‘chirildi!")
        else: await query.message.edit_text("Bunday test mavjud emas.")
        return
    
    elif data == "edit_test" or data == "delete_test":
        if not tests: await query.message.reply_text("Hozircha test mavjud emas."); return
        prefix = "edit" if data == "edit_test" else "del"; action = "tahrirlashni" if data == "edit_test" else "o‘chirmoqchisiz"
        buttons = []
        for tid, t in tests.items():
            try: creator = await context.bot.get_chat(t['creator_id']); creator_name = creator.full_name
            except Exception: creator_name = f"ID:{t['creator_id']}"
            buttons.append([InlineKeyboardButton(f"{t['name']} (yaratuvchi: {creator_name})", callback_data=f"{prefix}_{tid}")])
        await query.message.edit_text(f"✏️ Qaysi testni {action} xohlaysiz?", reply_markup=InlineKeyboardMarkup(buttons))
        return

    elif data.startswith("del_"):
        try: test_id = int(data.split("_")[1])
        except ValueError: await query.message.edit_text("Xato test IDsi!"); return
        if test_id in tests:
            test_name = tests[test_id]['name']
            buttons = [[InlineKeyboardButton("✅ Ha, o‘chirish", callback_data=f"confirmdel_{test_id}")],[InlineKeyboardButton("❌ Yo‘q, bekor qilish", callback_data="edit_test")]]
            await query.message.edit_text(f"❓ Siz *{test_name}* testini o‘chirishga ishonchingiz komilmi?", reply_markup=InlineKeyboardMarkup(buttons), parse_mode="Markdown")
        else: await query.message.edit_text("Bunday test mavjud emas.")
        return

# --- ADMIN: VARIANT QO'SHISH FUNKSIYALARI (YANGILANGAN: BIR MARTALIK KIRITISH) ---

async def add_variants_process(update: Update, context: ContextTypes.DEFAULT_TYPE):
    global variant_sets
    user_id = update.message.from_user.id
    text = update.message.text.strip()
    data = admin_adding_variant.get(user_id)

    if not data: return 

    if data["step"] == 1:
        # 1. Variant to'plami nomi qabul qilinadi
        if text in variant_sets:
            await update.message.reply_text("❌ Bunday nomli variant to'plami allaqachon mavjud. Boshqa nom kiriting:")
            return
            
        data["name"] = text
        data["step"] = 2
        
        await update.message.reply_text(
            f"✔ Variant to'plami nomi ('{text}') qabul qilindi.\n\n"
            "Endi barcha **to'g'ri javoblarni bir matnda** yuboring.\n"
            "Javoblar **A, B, C yoki D** harflaridan iborat bo'lishi kerak. Katta-kichik, bo'sh joylar farqi yo'q.\n"
            "Masalan: `a b c D B A` yoki `abcDBA`"
        , parse_mode="Markdown")
        return

    elif data["step"] == 2:
        # 2. To'g'ri javoblar ro'yxatini matndan olish
        set_name = data["name"]
        
        # Matndan faqat A, B, C, D (yoki a, b, c, d) harflarini ajratib olamiz
        # re.findall bilan ketma-ketlikda A,B,C,D harflarini topamiz
        answers = re.findall(r'[abcd]', text, re.IGNORECASE)
        correct_answers = [ans.upper() for ans in answers] # Barchasini katta harfga o'tkazamiz
        
        if not correct_answers:
            admin_adding_variant.pop(user_id)
            await update.message.reply_text("❌ Matnda to'g'ri formatdagi (A, B, C, D) javoblar topilmadi. Jarayon bekor qilindi.")
            return

        # Saqlash
        variant_sets[set_name] = {
            "creator_id": user_id,
            "created_at": datetime.datetime.now(),
            "total_questions": len(correct_answers), 
            "correct_answers": correct_answers 
        }

        admin_adding_variant.pop(user_id)

        await update.message.reply_text(
            f"✅ Variantlar to'plami muvaffaqiyatli saqlandi!\n\n"
            f"Nomi: **{set_name}**\n"
            f"Savollar soni: **{len(correct_answers)}** ta.\n\n"
            f"Kiritilgan javoblar: {', '.join(correct_answers[:10])}..."
            , parse_mode="Markdown")
        return


# --- FOYDALANUVCHI: VARIANT ISHLASH FUNKSIYALARI (YANGILANGAN: BIR MARTALIK KIRITISH) ---

async def user_start_variants(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.message.from_user.id
    
    not_subscribed = await check_subscription(user_id, context)
    if not_subscribed: await send_subscription_message(update, not_subscribed); return
    if user_id in admin_adding_variant or context.user_data.get("creating_test"): return

    if not variant_sets:
        await update.message.reply_text("❗ Hozircha variantlar to‘plami mavjud emas. Admin variantlarni qo‘shishi kerak.")
        return

    keyboard = []
    for set_name, data in variant_sets.items():
        try: creator_name = (await context.bot.get_chat(data["creator_id"])).full_name if data["creator_id"] else "Admin"
        except Exception: creator_name = "Noma'lum"
        date_str = data["created_at"].strftime('%Y-%m-%d')
        
        button_text = f"🔢 {set_name} ({data['total_questions']} savol, qo'shdi: {creator_name}, vaqt: {date_str})"
        
        keyboard.append([InlineKeyboardButton(button_text, callback_data=f"start_vset_{set_name}")])

    await update.message.reply_text("📝 **Qaysi variantlar to'plamini ishlamoqchisiz?**", reply_markup=InlineKeyboardMarkup(keyboard), parse_mode="Markdown")

async def select_variant_set(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query; await query.answer(); user_id = query.from_user.id
    set_name = query.data.split("start_vset_")[1]
    
    not_subscribed = await check_subscription(user_id, context)
    if not_subscribed: await send_subscription_message(update, not_subscribed); return
    
    if set_name not in variant_sets: await query.message.edit_text("❌ Bunday variant to‘plami topilmadi."); return

    if set_name in get_user_data(user_id).get("variant_scores", {}) and user_id not in ADMINS:
           await query.message.edit_text(f"❌ Siz *{set_name}* variantini allaqachon ishlagansiz! Ballingiz: {get_user_data(user_id)['variant_scores'][set_name]}", parse_mode="Markdown"); return

    # Jarayonni boshlash
    user_entering_variants[user_id] = {
        "set_name": set_name, 
        "start_time": datetime.datetime.now(),
    }
    
    total_q = variant_sets[set_name]['total_questions']
    
    await query.message.edit_text(
        f"📝 **{set_name}** variantini ishlashni boshlaysiz.\n"
        f"Jami savollar soni: **{total_q}** ta.\n\n"
        f"Iltimos, **{total_q}** ta savol javobini bir matnda yuboring.\n"
        f"Javoblar **A, B, C yoki D** harflaridan iborat bo'lishi kerak. Katta-kichik, bo'sh joylar farqi yo'q.\n\n"
        f"Masalan: `a b c D B A` yoki `abcDBA`"
    , parse_mode="Markdown")

# --- TEXT INPUT HANDLER (Matnni qabul qilish) ---

async def text_input(update: Update, context: ContextTypes.DEFAULT_TYPE):
    global next_test_id
    text = update.message.text
    user_id = update.message.from_user.id
    
    # Admin variant qo'shish jarayoni
    if user_id in ADMINS and user_id in admin_adding_variant:
        await add_variants_process(update, context)
        return
    
    # Foydalanuvchi variant kiritish jarayoni (YANGILANGAN: BIR MARTALIK KIRITISH)
    if user_id in user_entering_variants:
        user_process = user_entering_variants[user_id]
        set_name = user_process["set_name"]
        variant_data = variant_sets[set_name]
        
        user_data = get_user_data(user_id)
        
        # 1. Kiritilgan matndan faqat A, B, C, D (yoki a, b, c, d) harflarini ajratib olamiz
        user_answers = re.findall(r'[abcd]', text, re.IGNORECASE)
        user_answers_cleaned = [ans.upper() for ans in user_answers]
        
        total_q = variant_data["total_questions"]
        correct_answers = variant_data["correct_answers"]
        
        if not user_answers_cleaned:
            await update.message.reply_text("❌ Kiritilgan matnda javob sifatida (A, B, C, D) harflari topilmadi. Iltimos, qayta kiriting.")
            return

        # 2. Javoblarni tekshirish va ballni hisoblash
        score = 0
        
        # Qancha javob kiritilgan bo'lsa, shuncha tekshiramiz (maksimal savollar sonigacha)
        answers_to_check = min(len(user_answers_cleaned), total_q)
        
        for i in range(answers_to_check):
            if user_answers_cleaned[i] == correct_answers[i]:
                score += 1
                
        # 3. Ma'lumotlarni saqlash va jarayonni yakunlash
        time_spent = datetime.datetime.now() - user_process["start_time"]
        
        # Ma'lumotlarni saqlash
        user_data["variant_scores"][set_name] = score
        user_data["variant_activity"][set_name] = [user_process["start_time"], datetime.datetime.now()]
        user_data["saved_variant_answers"][set_name] = user_answers_cleaned # Tozalangan javoblarni saqlaymiz
        
        del user_entering_variants[user_id]
        
        answer_preview = ", ".join(user_data["saved_variant_answers"][set_name][:10]) + ("..." if len(user_data["saved_variant_answers"][set_name]) > 10 else "")
        
        report = (
            f"✅ **{set_name}** variantini ishlash yakunlandi!\n\n"
            f"Variantning savollar soni: **{total_q}** ta\n"
            f"Siz kiritgan javoblar soni: **{len(user_answers_cleaned)}** ta\n"
            f"To'g'ri javoblar: **{score}** / {total_q} ball\n"
            f"⏱ Sarflangan vaqt: {format_duration(time_spent.total_seconds())}\n\n"
            f"Kiritilgan javoblar: {answer_preview}"
        )
        
        await update.message.reply_text(report, parse_mode="Markdown")
        return

    # --- Qolgan matn input logikasi: Admin test yaratish va asosiy buyruqlar ---
    is_admin_process = user_id in ADMINS and (context.user_data.get("creating_test"))
    
    if not is_admin_process and user_id not in ADMINS:
        not_subscribed = await check_subscription(user_id, context)
        if not_subscribed: await send_subscription_message(update, not_subscribed); return

    # ADMIN TEST YARATISH LOGIKASI
    if user_id in ADMINS and context.user_data.get("creating_test"):
        if text.lower() == "stop creating":
            if not context.user_data["new_test"]["questions"]: await update.message.reply_text("❌ Testda savollar yo‘q! Kamida bitta savol qo‘shing."); return
            tests[next_test_id] = context.user_data["new_test"]; next_test_id += 1
            clear_user_session(user_id, context)
            await update.message.reply_text(f"✅ Test muvaffaqiyatli yaratildi (ID: {next_test_id-1})!")
            return

        if "name" not in context.user_data["new_test"]:
            context.user_data["new_test"]["name"] = text; context.user_data["new_test"]["creator_id"] = user_id; context.user_data["new_test"]["created_at"] = datetime.datetime.now()
            await update.message.reply_text(f"Endi Savol{context.user_data['q_number']} matnini kiriting:")
            return

        if "current_question" not in context.user_data:
            context.user_data["current_question"] = {"text": text, "options": []}
            await update.message.reply_text("Javob variantlarini kiriting (oxiriga $ qo‘yilgan javob to‘g‘ri deb olinadi):")
        else:
            context.user_data["current_question"]["options"].append(text)
            if "$" in text:
                q = context.user_data["current_question"]
                q["ans"] = next(opt.replace("$","") for opt in q["options"] if "$" in opt)
                q["options"] = [opt.replace("$","") for opt in q["options"]]
                context.user_data["new_test"]["questions"].append(q)
                context.user_data["q_number"] += 1
                context.user_data.pop("current_question")
                await update.message.reply_text(f"✔ Savol saqlandi! Yangi Savol{context.user_data['q_number']} ni kiriting yoki 'Stop Creating' yozib tugating.")
            else:
                await update.message.reply_text(f"{len(context.user_data['current_question']['options'])}-javob variantini kiriting:")
        return

    # FOYDALANUVCHI BUYRUQLARI
    if text in ["/start"]: pass 
    elif text == "📝 Testni boshlash": await start_user_test(update, context)
    elif text == "📝 Variant ishlash": await user_start_variants(update, context) 
    elif text == "👥 Members": await members(update, context)
    elif text == "👤 Mening kabinetim": await cabinet(update, context)
    elif text == "📈 Reyting": await rating(update, context)
    elif text == "ℹ️ About": await about(update, context)
    elif text == "🛠 Testlarni Boshqarish":
        if user_id in ADMINS: await manage_tests(update, context)
        else: await update.message.reply_text("❌ Bu bo‘lim faqat adminlar uchun!")
    elif text == "📊 Statistika":
        if user_id in ADMINS: await statistics(update, context)
        else: await update.message.reply_text("❌ Bu bo‘lim faqat adminlar uchun!")
    else: await update.message.reply_text("Noto‘g‘ri buyruq!")

# --- STATISTIKA FUNKSIYALARI (O'zgartirilmagan qism) ---
# ... (statistics, show_test_stats funksiyalari o'zgarishsiz qoladi) ...

async def statistics(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.message.from_user.id
    if user_id not in ADMINS: await update.message.reply_text("❌ Bu bo‘lim faqat adminlar uchun!"); return
    buttons = []
    
    for tid, t in tests.items():
        done_count = sum(1 for u_data in users.values() if u_data.get("test_done", {}).get(tid))
        buttons.append([InlineKeyboardButton(f"📝 Test: {t['name']} ({done_count} kishi)", callback_data=f"stats_test_{tid}")])

    for set_name, v_data in variant_sets.items():
        variant_done_count = sum(1 for u_data in users.values() if set_name in u_data.get("variant_scores", {}))
        
        try: creator_name = (await context.bot.get_chat(v_data["creator_id"])).full_name if v_data["creator_id"] else "Admin"
        except Exception: creator_name = "Noma'lum"
            
        date_str = v_data["created_at"].strftime('%Y-%m-%d')
        
        button_text = f"🔢 Variant: {set_name} ({v_data['total_questions']} savol, qo'shdi: {creator_name}, vaqt: {date_str}, yechdi: {variant_done_count} kishi)"
        buttons.append([InlineKeyboardButton(button_text, callback_data=f"stats_variant_{set_name}")])
    
    if not buttons: await update.message.reply_text("Hozircha hisobot uchun ma'lumot mavjud emas."); return
    await update.message.reply_text("📊 **Statistika**\n\nQaysi hisobot turini ko‘rmoqchisiz?", reply_markup=InlineKeyboardMarkup(buttons), parse_mode="Markdown")

async def show_test_stats(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query; await query.answer(); user_id = query.from_user.id
    if user_id not in ADMINS: await query.message.edit_text("❌ Siz admin emassiz!"); return
    data_parts = query.data.split("_"); report_type = data_parts[1]; identifier = "_".join(data_parts[2:])

    takers = []; questions_count = 0; report_name = ""

    if report_type == 'test':
        try: test_id = int(identifier)
        except ValueError: await query.message.edit_text("Xato test IDsi!"); return
        if test_id not in tests: await query.message.edit_text("Bunday test mavjud emas."); return
        report_name = tests[test_id]['name']; questions_count = len(tests[test_id]['questions'])
        for uid, u_data in users.items():
            if u_data.get("test_done", {}).get(test_id):
                score = u_data.get("test_score", {}).get(test_id, 0); activity_list = u_data.get("test_activity", {}).get(test_id, [])
                time_spent = (activity_list[-1] - activity_list[0]).total_seconds() if len(activity_list) > 1 else None
                takers.append({"uid": uid, "score": score, "time_spent": time_spent})

    elif report_type == 'variant':
        set_name = identifier
        if set_name not in variant_sets: await query.message.edit_text("Bunday variantlar to'plami topilmadi."); return
        v_data = variant_sets[set_name]
        report_name = set_name; questions_count = v_data["total_questions"] 
        for uid, u_data in users.items():
            if set_name in u_data.get("variant_scores", {}):
                score = u_data["variant_scores"].get(set_name, 0); activity_list = u_data.get("variant_activity", {}).get(set_name, [])
                time_spent = (activity_list[-1] - activity_list[0]).total_seconds() if len(activity_list) > 1 else None
                user_answers = u_data.get("saved_variant_answers", {}).get(set_name, [])
                takers.append({"uid": uid, "score": score, "time_spent": time_spent, "answers": user_answers})

    sorted_takers = sorted(takers, key=lambda x: (-x["score"], x["time_spent"] if x["time_spent"] is not None else float('inf')))
    text = f"📊 **{report_name}** bo‘yicha statistika\n\n"
    if not sorted_takers: text += "Bu to‘plamni hali hech kim yechmagan."; await query.message.edit_text(text, parse_mode="Markdown"); return
    for i, taker in enumerate(sorted_takers, start=1):
        try: chat = await context.bot.get_chat(taker["uid"]); name = chat.full_name; username = f"@{chat.username}" if chat.username else "N/A"
        except Exception: name = f"Noma’lum foydalanuvchi (ID:{taker['uid']})"; username = "N/A"
        time_str = format_duration(taker["time_spent"])
        
        if report_type == 'variant':
            answers_count = len(taker.get("answers", []))
            answers_preview = ", ".join(taker.get("answers", [])[:10]) + ("..." if answers_count > 10 else "")
            
            text += (
                f"**{i}.** {name} ({username})\n"
                f"  - To'g'ri javob: **{taker['score']}** / {questions_count} ta\n"
                f"  - Kiritilgan javoblar soni: {answers_count}\n"
                f"  - Vaqt: {time_str}\n"
                f"  - Javoblar: {answers_preview}\n\n"
            )
        else:
              text += (f"**{i}.** {name} ({username})\n  - Ball: **{taker['score']}** / {questions_count}\n  - Vaqt: {time_str}\n\n")

    await query.message.edit_text(text, parse_mode="Markdown")


# --- MAIN FUNKSIYASI ---

def main():
    app = ApplicationBuilder().token(BOT_TOKEN).build()

    # Buyruqlar
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("reload", reload_command))

    # Matnli xabarlar
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, text_input))
    
    # Callbacklar
    app.add_handler(CallbackQueryHandler(check_subs_callback, pattern="^check_subs$")) 
    
    # Admin callbacklari
    admin_patterns = r"^(create_test|edit_test|edit_\d+|editq_\d+|delete_test|del_\d+|confirmdel_\d+|add_variant_set|delete_variant_set|del_vset_.*|confirm_del_vset_.*|manage_tests_back)$"
    app.add_handler(CallbackQueryHandler(admin_callback, pattern=admin_patterns))

    # Statistika callbacklari
    app.add_handler(CallbackQueryHandler(show_test_stats, pattern=r"^stats_(test|variant)_.*$"))

    # Foydalanuvchi test/variant tanlash va javob berish callbacklari
    app.add_handler(CallbackQueryHandler(select_test, pattern=r"^test_\d+$"))
    app.add_handler(CallbackQueryHandler(answer, pattern=r"^ans_.*_\d+_\d+$"))
    app.add_handler(CallbackQueryHandler(select_variant_set, pattern=r"^start_vset_.*$"))

    print("BOT ISHLAMOQDA...")
    app.run_polling()

if __name__ == "__main__":
    main()