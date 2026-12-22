from datetime import date, timedelta
from maxgram import Bot
from loguru import logger
import traceback
import config, database, keyboards

bot = Bot(config.TOKEN)

def get_user_id(context) -> int:
    return getattr(context, "user_id", None) or getattr(context, "from_id", None) or getattr(context, "sender_id", None)

def get_text(context) -> str:
    text = getattr(context, "text", None)
    if text: return text
    msg = getattr(context, "message", None)
    return (getattr(msg, "text", None) or getattr(getattr(msg, "body", None), "text", "")) if msg else ""

def is_admin(context) -> bool:
    return get_user_id(context) == config.ADMIN_ID

def get_dates_list(days: int = 7) -> list[str]:
    today = date.today()
    return [(today + timedelta(days=i)).isoformat() for i in range(1, days + 1)]

@bot.command("start")
def send_welcome(context):
    user_id = get_user_id(context)
    database.clear_user_state(user_id)
    context.reply("Привет! Я бот для записи. Выберите действие:", keyboard=keyboards.get_main_menu_keyboard())

@bot.command(commands=["addservice"])
def add_service(context):
    if not is_admin(context):
        context.reply("⛔ Нет прав."); return
    parts = get_text(context).strip().split(maxsplit=2)
    if len(parts) < 3:
        context.reply("Формат: /addservice Название Цена"); return
    try:
        price = int(parts[2])
    except ValueError:
        context.reply("Цена должна быть числом."); return
    sid = database.create_service(parts[1], price)
    context.reply(f"✅ Услуга «{parts[1]}» добавлена (ID: {sid}, {price} ₽)")

@bot.command(commands=["today"])
def cmd_today(context):
    if not is_admin(context):
        context.reply("⛔ Нет прав."); return
    today_str = date.today().isoformat()
    bookings = database.get_bookings_by_date(today_str)
    if not bookings:
        context.reply(f"На сегодня ({today_str}) записей нет."); return
    lines = [f"{b['time']} — {b['service']}, {b['phone']} ({b['status']})" for b in bookings]
    context.reply(f"Записи на сегодня ({today_str}):\n" + "\n".join(lines))

@bot.command(commands=["week"])
def cmd_week(context):
    if not is_admin(context):
        context.reply("⛔ Нет прав."); return
    today = date.today()
    monday = today - timedelta(days=today.weekday())
    sunday = monday + timedelta(days=6)
    bookings = database.get_bookings_for_week(monday.isoformat(), sunday.isoformat())
    if not bookings:
        context.reply(f"На неделю ({monday.strftime('%d.%m')}–{sunday.strftime('%d.%m')}) записей нет."); return
    lines = [f"{b['date']} {b['time']} — {b['service']}, {b['phone']} ({b['status']})" for b in bookings]
    context.reply(f"Записи на неделю ({monday.strftime('%d.%m')}–{sunday.strftime('%d.%m')}):\n" + "\n".join(lines))

@bot.on("message_callback")
def handle_callback(context):
    user_id = get_user_id(context)
    payload = context.payload
    state, data = database.get_user_state(user_id)

    if payload == "book_start":
        services = database.get_services()
        database.set_user_state(user_id, "CHOOSE_SERVICE", {})
        context.reply("Выберите услугу:", keyboard=keyboards.get_services_keyboard(services))

    elif payload == "back_to_menu":
        database.clear_user_state(user_id)
        context.reply("Главное меню:", keyboard=keyboards.get_main_menu_keyboard())

    elif payload == "search_service":
        database.set_user_state(user_id, "SEARCH_SERVICE", {})
        context.reply("Введите часть названия услуги:")

    elif payload == "help":
        context.reply("Я помогаю записаться на услугу. Нажмите «Записаться» в главном меню.")

    elif payload.startswith("service_"):
        data["service_id"] = int(payload.split("_")[1])
        database.set_user_state(user_id, "CHOOSE_DATE", data)
        context.reply("Выберите дату:", keyboard=keyboards.get_dates_keyboard(get_dates_list()))

    elif payload == "back_to_services":
        services = database.get_services()
        database.set_user_state(user_id, "CHOOSE_SERVICE", {})
        context.reply("Выберите услугу:", keyboard=keyboards.get_services_keyboard(services))

    elif payload.startswith("date_"):
        chosen_date = payload.split("_", 1)[1]
        data["date"] = chosen_date
        all_slots = ["10:00", "12:00", "14:00", "16:00"]
        busy = database.get_busy_slots(chosen_date)
        free_slots = [s for s in all_slots if s not in busy]
        if not free_slots:
            context.reply("На эту дату свободного времени нет. Выберите другую."); return
        database.set_user_state(user_id, "CHOOSE_TIME", data)
        context.reply("Выберите время:", keyboard=keyboards.get_time_slots_keyboard(free_slots))

    elif payload == "back_to_dates":
        context.reply("Выберите дату:", keyboard=keyboards.get_dates_keyboard(get_dates_list()))

    elif payload.startswith("time_"):
        data["time"] = payload.split("_", 1)[1]
        database.set_user_state(user_id, "ENTER_PHONE", data)
        context.reply("Введите ваш номер телефона:", keyboard=keyboards.get_phone_request_keyboard())

    elif payload in ("cancel_booking", "confirm_no"):
        database.clear_user_state(user_id)
        context.reply("Запись отменена.", keyboard=keyboards.get_main_menu_keyboard())

    elif payload == "confirm_yes":
        state_now, data_now = database.get_user_state(user_id)
        if state_now != "CONFIRM":
            context.reply("Сессия записи устарела. Начните заново: /start"); return
        service_id = data_now.get("service_id")
        date_str = data_now.get("date")
        time_str = data_now.get("time")
        phone = data_now.get("phone")
        if not all([service_id, date_str, time_str, phone]):
            database.clear_user_state(user_id)
            context.reply("Не хватает данных. Начните заново: /start"); return
        if database.is_slot_taken(date_str, time_str):
            database.clear_user_state(user_id)
            context.reply("Увы, это время только что заняли. Начните заново: /start"); return
        booking_id = database.create_booking(user_id, getattr(context, "username", None), phone, service_id, date_str, time_str)
        database.clear_user_state(user_id)
        if booking_id is None:
            context.reply("Увы, это время только что заняли. Начните заново: /start"); return
        service = database.get_service_by_id(service_id)
        service_title = service["title"] if service else f"#{service_id}"
        context.reply(
            f"✅ Вы записаны!\nУслуга: {service_title}\nДата: {date_str}\nВремя: {time_str}\nТелефон: {phone}\nНомер записи: {booking_id}",
            keyboard=keyboards.get_main_menu_keyboard(),
        )
        try:
            bot.send_message(
                config.ADMIN_ID,
                f"🆕 Новая запись #{booking_id}\nКлиент ID: {user_id}\nТелефон: {phone}\nУслуга: {service_title}\nДата: {date_str}\nВремя: {time_str}",
                keyboard=keyboards.get_admin_keyboard(booking_id),
            )
        except Exception as e:
            logger.error(f"Ошибка отправки админу: {e}")

    elif payload == "my_bookings":
        bookings = database.get_user_bookings(user_id)
        if not bookings:
            context.reply("У вас пока нет активных записей.")
        else:
            context.reply("Ваши записи:", keyboard=keyboards.get_my_bookings_keyboard(bookings))

    elif payload.startswith("cancel_"):
        booking_id = int(payload.split("_")[1])
        ok = database.cancel_booking(booking_id, user_id)
        context.reply(f"Запись #{booking_id} отменена." if ok else "Не удалось отменить запись.")

    elif payload.startswith("admin_confirm_"):
        booking_id = int(payload.split("_")[2])
        booking = database.get_booking_by_id(booking_id)
        if not booking: context.reply("Запись не найдена."); return
        database.update_booking_status(booking_id, "confirmed")
        context.reply(f"Запись #{booking_id} подтверждена.")
        try:
            bot.send_message(booking["user_id"], f"✅ Ваша запись #{booking_id} подтверждена!\nУслуга: {booking['service_title']}\nДата: {booking['date']} в {booking['time']}")
        except Exception as e:
            logger.error(f"Не удалось уведомить клиента: {e}")

    elif payload.startswith("admin_reject_"):
        booking_id = int(payload.split("_")[2])
        booking = database.get_booking_by_id(booking_id)
        if not booking: context.reply("Запись не найдена."); return
        database.update_booking_status(booking_id, "rejected")
        context.reply(f"Запись #{booking_id} отклонена.")
        try:
            bot.send_message(booking["user_id"], f"❌ К сожалению, запись #{booking_id} отклонена. Попробуйте другое время.")
        except Exception as e:
            logger.error(f"Не удалось уведомить клиента: {e}")

@bot.on("message_created")
def handle_message(context):
    user_id = get_user_id(context)
    state, data = database.get_user_state(user_id)

    if state == "ENTER_PHONE":
        phone = get_text(context).strip()
        digits = "".join(ch for ch in phone if ch.isdigit())
        if len(digits) < 10:
            context.reply("Введите корректный номер телефона (минимум 10 цифр)."); return
        data["phone"] = phone
        database.set_user_state(user_id, "CONFIRM", data)
        service = database.get_service_by_id(data.get("service_id"))
        service_title = service["title"] if service else "—"
        context.reply(
            f"Проверьте запись:\nУслуга: {service_title}\nДата: {data.get('date')}\nВремя: {data.get('time')}\nТелефон: {phone}",
            keyboard=keyboards.get_confirm_keyboard(),
        )

    elif state == "SEARCH_SERVICE":
        query = get_text(context).strip()
        if len(query) < 2:
            context.reply("Введите хотя бы 2 символа."); return
        found = database.search_services(query)
        database.clear_user_state(user_id)
        if not found:
            context.reply("Ничего не найдено. Попробуйте другое слово."); return
        lines = [f"#{s['id']} {s['title']} — {s['price']} ₽" for s in found]
        context.reply("Найденные услуги:\n" + "\n".join(lines))

if __name__ == "__main__":
    logger.info("Инициализация базы данных...")
    database.init_db()

    logger.info("Запуск бота...")
    try:
        bot.run()
    except KeyboardInterrupt:
        logger.info("Остановка вручную")
        bot.stop()
    except Exception:
        logger.error("Бот упал с ошибкой:\n" + traceback.format_exc())
