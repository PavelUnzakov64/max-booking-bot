from maxapi.utils.inline_keyboard import InlineKeyboardBuilder
from maxapi.types.attachments.buttons import CallbackButton


def get_main_menu_keyboard():
    builder = InlineKeyboardBuilder()
    builder.row(
        CallbackButton(text="📅 Записаться", payload="book_start"),
        CallbackButton(text="📋 Мои записи", payload="my_bookings"),
    )
    builder.row(
        CallbackButton(text="🔍 Поиск услуги", payload="search_service"),
        CallbackButton(text="ℹ️ Помощь", payload="help"),
    )
    return builder.as_markup()


def get_services_keyboard(services: list[dict]):
    builder = InlineKeyboardBuilder()
    for s in services:
        title = f"{s['title']} — {s['price']} ₽" if s.get("price") is not None else s["title"]
        builder.row(
            CallbackButton(text=title, payload=f"service_{s['id']}")
        )
    builder.row(
        CallbackButton(text="⬅️ Назад", payload="back_to_menu")
    )
    return builder.as_markup()


def get_dates_keyboard(dates: list[str]):
    builder = InlineKeyboardBuilder()
    for d in dates:
        builder.row(
            CallbackButton(text=d, payload=f"date_{d}")
        )
    builder.row(
        CallbackButton(text="⬅️ Назад", payload="back_to_services")
    )
    return builder.as_markup()


def get_time_slots_keyboard(slots: list[str]):
    builder = InlineKeyboardBuilder()
    for t in slots:
        builder.row(
            CallbackButton(text=t, payload=f"time_{t}")
        )
    builder.row(
        CallbackButton(text="⬅️ Назад", payload="back_to_dates")
    )
    return builder.as_markup()


def get_confirm_keyboard():
    builder = InlineKeyboardBuilder()
    builder.row(
        CallbackButton(text="✅ Подтвердить", payload="confirm_yes"),
        CallbackButton(text="❌ Отмена", payload="confirm_no"),
    )
    return builder.as_markup()


def get_phone_request_keyboard():
    builder = InlineKeyboardBuilder()
    builder.row(
        CallbackButton(text="❌ Отмена", payload="cancel_booking")
    )
    return builder.as_markup()


def get_my_bookings_keyboard(bookings: list[dict]):
    builder = InlineKeyboardBuilder()
    for b in bookings:
        text = f"❌ Отменить: {b['service']} {b['date']} {b['time']}"
        builder.row(
            CallbackButton(text=text, payload=f"cancel_{b['id']}")
        )
    builder.row(
        CallbackButton(text="⬅️ Назад", payload="back_to_menu")
    )
    return builder.as_markup()


def get_admin_keyboard(booking_id: int):
    builder = InlineKeyboardBuilder()
    builder.row(
        CallbackButton(
            text="✅ Подтвердить",
            payload=f"admin_confirm_{booking_id}",
        ),
        CallbackButton(
            text="❌ Отклонить",
            payload=f"admin_reject_{booking_id}",
        ),
    )
    return builder.as_markup()


def get_back_keyboard(callback_data: str, text: str = "⬅️ Назад"):
    builder = InlineKeyboardBuilder()
    builder.row(
        CallbackButton(text=text, payload=callback_data)
    )
    return builder.as_markup()