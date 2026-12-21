from maxgram import Bot
from loguru import logger
from datetime import date, timedelta

import config
import database
import keyboards

bot = Bot(config.TOKEN)

# Состояния пользователей (в памяти; позже можно вынести в БД/FSM)
user_states = {}
user_data = {}


@bot.command(commands=["start"])
def send_welcome(context):
    logger.info("Пользователь запустил бота")
    user_states[context.user_id] = "START"
    context.reply(
        "Привет! Я бот для записи. Выберите действие:",
        keyboard=keyboards.get_main_menu_keyboard(),
    )


@bot.on("bot_started")
def on_start(context):
    context.reply("Добро пожаловать! Нажмите /start для меню.")


@bot.on("message_callback")
def handle_callback(context):
    payload = context.payload

    if payload == "book_start":
        services = database.get_services()
        user_states[context.user_id] = "CHOOSE_SERVICE"
        context.reply(
            "Выберите услугу:",
            keyboard=keyboards.get_services_keyboard(services),
        )

    elif payload.startswith("service_"):
        service_id = int(payload.split("_")[1])
        user_data.setdefault(context.user_id, {})["service_id"] = service_id
        user_states[context.user_id] = "CHOOSE_DATE"

        # ближайшие 7 дней
        today = date.today()
        dates = [(today + timedelta(days=i)).isoformat() for i in range(1, 8)]
        context.reply(
            "Выберите дату:",
            keyboard=keyboards.get_dates_keyboard(dates),
        )

    elif payload.startswith("date_"):
        chosen_date = payload.split("_", 1)[1]
        user_data.setdefault(context.user_id, {})["date"] = chosen_date
        user_states[context.user_id] = "CHOOSE_TIME"

        # пример: рабочие слоты минус занятые из БД
        all_slots = ["10:00", "12:00", "14:00", "16:00"]
        busy = database.get_busy_slots(chosen_date)
        free_slots = [s for s in all_slots if s not in busy]

        if not free_slots:
            context.reply("На эту дату свободного времени нет. Выберите другую.")
            return

        context.reply(
            "Выберите время:",
            keyboard=keyboards.get_time_slots_keyboard(free_slots),
        )

    elif payload.startswith("time_"):
        chosen_time = payload.split("_", 1)[1]
        user_data.setdefault(context.user_id, {})["time"] = chosen_time
        user_states[context.user_id] = "ENTER_PHONE"
        context.reply(
            "Введите ваш номер телефона:",
            keyboard=keyboards.get_phone_request_keyboard(),
        )

    elif payload == "confirm_yes":
        # здесь сохранение в БД и уведомление админу
        ...

    elif payload == "confirm_no" or payload == "cancel_booking":
        user_states.pop(context.user_id, None)
        user_data.pop(context.user_id, None)
        context.reply("Запись отменена.", keyboard=keyboards.get_main_menu_keyboard())

    elif payload == "back_to_menu":
        context.reply("Главное меню:", keyboard=keyboards.get_main_menu_keyboard())

    elif payload == "back_to_services":
        services = database.get_services()
        context.reply("Выберите услугу:", keyboard=keyboards.get_services_keyboard(services))

    elif payload == "back_to_dates":
        today = date.today()
        dates = [(today + timedelta(days=i)).isoformat() for i in range(1, 8)]
        context.reply("Выберите дату:", keyboard=keyboards.get_dates_keyboard(dates))

    elif payload == "my_bookings":
        bookings = database.get_user_bookings(context.user_id)
        if not bookings:
            context.reply("У вас пока нет записей.")
        else:
            context.reply(
                "Ваши записи:",
                keyboard=keyboards.get_my_bookings_keyboard(bookings),
            )


@bot.on("message_created")
def handle_message(context):
    state = user_states.get(context.user_id)
    if state == "ENTER_PHONE":
        phone = context.text.strip()
        if len(phone) < 10 or not any(ch.isdigit() for ch in phone):
            context.reply("Введите корректный номер телефона.")
            return
        user_data.setdefault(context.user_id, {})["phone"] = phone
        user_states[context.user_id] = "CONFIRM"
        d = user_data[context.user_id]
        context.reply(
            f"Проверьте запись:\nУслуга ID: {d.get('service_id')}\n"
            f"Дата: {d.get('date')}\nВремя: {d.get('time')}\nТелефон: {phone}",
            keyboard=keyboards.get_confirm_keyboard(),
        )


if __name__ == "__main__":
    try:
        bot.run()
    except KeyboardInterrupt:
        bot.stop()
