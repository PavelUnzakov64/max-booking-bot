import asyncio
import traceback
from datetime import date, timedelta

from loguru import logger
from maxapi import Bot, Dispatcher
from maxapi.types import Command, MessageCreated, MessageCallback, BotStarted

import config
import database
import keyboards

bot = Bot(token=config.TOKEN)
dp = Dispatcher()


def get_user_id(event) -> int | None:
    candidates = [
        getattr(event, "user_id", None),
        getattr(event, "sender_id", None),
        getattr(event, "from_id", None),
    ]

    for attr in ("from_user", "user", "sender"):
        obj = getattr(event, attr, None)
        if obj:
            candidates.append(getattr(obj, "user_id", None) or getattr(obj, "id", None))

    msg = getattr(event, "message", None)
    if msg:
        candidates.append(getattr(msg, "sender_id", None))
        candidates.append(getattr(msg, "user_id", None))

        sender = getattr(msg, "sender", None)
        if sender:
            candidates.append(getattr(sender, "user_id", None) or getattr(sender, "id", None))

        from_user = getattr(msg, "from_user", None)
        if from_user:
            candidates.append(getattr(from_user, "user_id", None) or getattr(from_user, "id", None))

    cb = getattr(event, "callback", None)
    if cb:
        candidates.append(getattr(cb, "user_id", None))
        cb_user = getattr(cb, "user", None)
        if cb_user:
            candidates.append(getattr(cb_user, "user_id", None) or getattr(cb_user, "id", None))
        cb_msg = getattr(cb, "message", None)
        if cb_msg:
            cb_sender = getattr(cb_msg, "sender", None)
            if cb_sender:
                candidates.append(getattr(cb_sender, "user_id", None) or getattr(cb_sender, "id", None))

    for c in candidates:
        if c not in (None, 0, ""):
            try:
                return int(c)
            except (ValueError, TypeError):
                return c
    return None


def get_text(event) -> str:
    msg = getattr(event, "message", None)
    if msg:
        body = getattr(msg, "body", None)
        text = getattr(body, "text", None) or getattr(msg, "text", None) or ""
        if text:
            return text.strip()
    return (getattr(event, "text", None) or "").strip()


def is_admin(event) -> bool:
    return get_user_id(event) == config.ADMIN_ID


def get_dates_list(days: int = 7) -> list[str]:
    today = date.today()
    return [(today + timedelta(days=i)).isoformat() for i in range(1, days + 1)]


async def reply(event, text: str, kb=None):
    attachments = [kb] if kb else None

    msg = getattr(event, "message", None)
    if msg is None:
        cb = getattr(event, "callback", None)
        msg = getattr(cb, "message", None) if cb else None

    if msg and hasattr(msg, "answer"):
        if attachments:
            return await msg.answer(text, attachments=attachments)
        return await msg.answer(text)

    chat_id = getattr(event, "chat_id", None) or get_user_id(event)
    if attachments:
        return await bot.send_message(chat_id=chat_id, text=text, attachments=attachments)
    return await bot.send_message(chat_id=chat_id, text=text)


@dp.bot_started()
async def on_bot_started(event: BotStarted):
    await reply(event, "Добро пожаловать! Нажмите /start для меню.")


@dp.message_created(Command("start"))
async def send_welcome(event: MessageCreated):
    user_id = get_user_id(event)
    database.clear_user_state(user_id)
    await reply(
        event,
        "Привет! Я бот для записи. Выберите действие:",
        keyboards.get_main_menu_keyboard(),
    )


@dp.message_created(Command("addservice"))
async def add_service(event: MessageCreated):
    if not is_admin(event):
        await reply(event, "⛔ Нет прав.")
        return

    parts = get_text(event).split(maxsplit=2)
    if len(parts) < 3:
        await reply(event, "Формат: /addservice Название Цена")
        return

    try:
        price = int(parts[2])
    except ValueError:
        await reply(event, "Цена должна быть числом.")
        return

    sid = database.create_service(parts[1], price)
    await reply(event, f"✅ Услуга «{parts[1]}» добавлена (ID: {sid}, {price} ₽)")


@dp.message_created(Command("today"))
async def cmd_today(event: MessageCreated):
    if not is_admin(event):
        await reply(event, "⛔ Нет прав.")
        return

    today_str = date.today().isoformat()
    bookings = database.get_bookings_by_date(today_str)
    if not bookings:
        await reply(event, f"На сегодня ({today_str}) записей нет.")
        return

    lines = [
        f"{b['time']} — {b['service']}, {b['phone']} ({b['status']})"
        for b in bookings
    ]
    await reply(event, f"Записи на сегодня ({today_str}):\n" + "\n".join(lines))


@dp.message_created(Command("week"))
async def cmd_week(event: MessageCreated):
    if not is_admin(event):
        await reply(event, "⛔ Нет прав.")
        return

    today = date.today()
    monday = today - timedelta(days=today.weekday())
    sunday = monday + timedelta(days=6)
    bookings = database.get_bookings_for_week(
        monday.isoformat(), sunday.isoformat()
    )
    if not bookings:
        await reply(
            event,
            f"На неделю ({monday.strftime('%d.%m')}–{sunday.strftime('%d.%m')}) записей нет.",
        )
        return

    lines = [
        f"{b['date']} {b['time']} — {b['service']}, {b['phone']} ({b['status']})"
        for b in bookings
    ]
    await reply(
        event,
        f"Записи на неделю ({monday.strftime('%d.%m')}–{sunday.strftime('%d.%m')}):\n"
        + "\n".join(lines),
    )


@dp.message_callback()
async def handle_callback(event: MessageCallback):
    user_id = get_user_id(event)
    payload = getattr(event, "payload", None) or getattr(
        getattr(event, "callback", None), "payload", ""
    )

    if payload == "book_start":
        services = database.get_services()
        database.set_user_state(user_id, "CHOOSE_SERVICE", {})
        await reply(event, "Выберите услугу:", keyboards.get_services_keyboard(services))

    elif payload == "back_to_menu":
        database.clear_user_state(user_id)
        await reply(event, "Главное меню:", keyboards.get_main_menu_keyboard())

    elif payload == "search_service":
        database.set_user_state(user_id, "SEARCH_SERVICE", {})
        await reply(event, "Введите часть названия услуги:")

    elif payload == "help":
        await reply(
            event,
            "Я помогаю записаться на услугу. Нажмите «Записаться» в главном меню.",
        )

    elif payload.startswith("service_"):
        data = {"service_id": int(payload.split("_")[1])}
        database.set_user_state(user_id, "CHOOSE_DATE", data)
        await reply(event, "Выберите дату:", keyboards.get_dates_keyboard(get_dates_list()))

    elif payload == "back_to_services":
        services = database.get_services()
        database.set_user_state(user_id, "CHOOSE_SERVICE", {})
        await reply(event, "Выберите услугу:", keyboards.get_services_keyboard(services))

    elif payload.startswith("date_"):
        chosen_date = payload.split("_", 1)[1]
        _, data = database.get_user_state(user_id)
        data["date"] = chosen_date

        all_slots = ["10:00", "12:00", "14:00", "16:00"]
        busy = database.get_busy_slots(chosen_date)
        free_slots = [s for s in all_slots if s not in busy]

        if not free_slots:
            await reply(event, "На эту дату свободного времени нет. Выберите другую.")
            return

        database.set_user_state(user_id, "CHOOSE_TIME", data)
        await reply(event, "Выберите время:", keyboards.get_time_slots_keyboard(free_slots))

    elif payload == "back_to_dates":
        await reply(event, "Выберите дату:", keyboards.get_dates_keyboard(get_dates_list()))

    elif payload.startswith("time_"):
        chosen_time = payload.split("_", 1)[1]
        _, data = database.get_user_state(user_id)
        data["time"] = chosen_time
        database.set_user_state(user_id, "ENTER_PHONE", data)
        await reply(
            event,
            "Введите ваш номер телефона:",
            keyboards.get_phone_request_keyboard(),
        )

    elif payload in ("cancel_booking", "confirm_no"):
        database.clear_user_state(user_id)
        await reply(event, "Запись отменена.", keyboards.get_main_menu_keyboard())

    elif payload == "confirm_yes":
        state_now, data_now = database.get_user_state(user_id)
        if state_now != "CONFIRM":
            await reply(event, "Сессия записи устарела. Начните заново: /start")
            return

        service_id = data_now.get("service_id")
        date_str = data_now.get("date")
        time_str = data_now.get("time")
        phone = data_now.get("phone")

        if not all([service_id, date_str, time_str, phone]):
            database.clear_user_state(user_id)
            await reply(event, "Не хватает данных. Начните заново: /start")
            return

        if database.is_slot_taken(date_str, time_str):
            database.clear_user_state(user_id)
            await reply(event, "Увы, это время только что заняли. Начните заново: /start")
            return

        booking_id = database.create_booking(
            user_id=user_id,
            username=getattr(event, "username", None),
            phone=phone,
            service_id=service_id,
            date_str=date_str,
            time_str=time_str,
        )
        database.clear_user_state(user_id)

        if booking_id is None:
            await reply(event, "Увы, это время только что заняли. Начните заново: /start")
            return

        service = database.get_service_by_id(service_id)
        service_title = service["title"] if service else f"#{service_id}"

        await reply(
            event,
            f"✅ Вы записаны!\n"
            f"Услуга: {service_title}\n"
            f"Дата: {date_str}\n"
            f"Время: {time_str}\n"
            f"Телефон: {phone}\n"
            f"Номер записи: {booking_id}",
            keyboards.get_main_menu_keyboard(),
        )

        try:
            await bot.send_message(
                chat_id=config.ADMIN_ID,
                text=(
                    f"🆕 Новая запись #{booking_id}\n"
                    f"Клиент ID: {user_id}\n"
                    f"Телефон: {phone}\n"
                    f"Услуга: {service_title}\n"
                    f"Дата: {date_str}\n"
                    f"Время: {time_str}"
                ),
                attachments=[keyboards.get_admin_keyboard(booking_id)],
            )
        except Exception as e:
            logger.error(f"Ошибка отправки админу: {e}")

    elif payload == "my_bookings":
        bookings = database.get_user_bookings(user_id)
        if not bookings:
            await reply(event, "У вас пока нет активных записей.")
        else:
            await reply(
                event,
                "Ваши записи:",
                keyboards.get_my_bookings_keyboard(bookings),
            )

    elif payload.startswith("cancel_"):
        booking_id = int(payload.split("_")[1])
        ok = database.cancel_booking(booking_id, user_id)
        await reply(
            event,
            f"Запись #{booking_id} отменена."
            if ok
            else "Не удалось отменить запись.",
        )

    elif payload.startswith("admin_confirm_"):
        booking_id = int(payload.split("_")[2])
        booking = database.get_booking_by_id(booking_id)
        if not booking:
            await reply(event, "Запись не найдена.")
            return

        database.update_booking_status(booking_id, "confirmed")
        await reply(event, f"Запись #{booking_id} подтверждена.")

        try:
            await bot.send_message(
                chat_id=booking["user_id"],
                text=(
                    f"✅ Ваша запись #{booking_id} подтверждена!\n"
                    f"Услуга: {booking['service_title']}\n"
                    f"Дата: {booking['date']} в {booking['time']}"
                ),
            )
        except Exception as e:
            logger.error(f"Не удалось уведомить клиента: {e}")

    elif payload.startswith("admin_reject_"):
        booking_id = int(payload.split("_")[2])
        booking = database.get_booking_by_id(booking_id)
        if not booking:
            await reply(event, "Запись не найдена.")
            return

        database.update_booking_status(booking_id, "rejected")
        await reply(event, f"Запись #{booking_id} отклонена.")

        try:
            await bot.send_message(
                chat_id=booking["user_id"],
                text=(
                    f"❌ К сожалению, запись #{booking_id} отклонена. "
                    f"Попробуйте другое время."
                ),
            )
        except Exception as e:
            logger.error(f"Не удалось уведомить клиента: {e}")


@dp.message_created()
async def handle_message(event: MessageCreated):
    user_id = get_user_id(event)
    state, data = database.get_user_state(user_id)

    if state == "ENTER_PHONE":
        phone = get_text(event)
        digits = "".join(ch for ch in phone if ch.isdigit())
        if len(digits) < 10:
            await reply(event, "Введите корректный номер телефона (минимум 10 цифр).")
            return

        data["phone"] = phone
        database.set_user_state(user_id, "CONFIRM", data)

        service = database.get_service_by_id(data.get("service_id"))
        service_title = service["title"] if service else "—"

        await reply(
            event,
            f"Проверьте запись:\n"
            f"Услуга: {service_title}\n"
            f"Дата: {data.get('date')}\n"
            f"Время: {data.get('time')}\n"
            f"Телефон: {phone}",
            keyboards.get_confirm_keyboard(),
        )

    elif state == "SEARCH_SERVICE":
        query = get_text(event)
        if len(query) < 2:
            await reply(event, "Введите хотя бы 2 символа.")
            return

        found = database.search_services(query)
        database.clear_user_state(user_id)

        if not found:
            await reply(event, "Ничего не найдено. Попробуйте другое слово.")
            return

        lines = [f"#{s['id']} {s['title']} — {s['price']} ₽" for s in found]
        await reply(event, "Найденные услуги:\n" + "\n".join(lines))

    elif state is None:
        await reply(event, "Нажмите /start, чтобы открыть меню.")


async def main():
    logger.info("Инициализация базы данных...")
    database.init_db()
    logger.info("Запуск бота...")
    await dp.start_polling(bot)


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        logger.info("Остановка вручную")
    except Exception:
        logger.error("Бот упал с ошибкой:\n" + traceback.format_exc())
