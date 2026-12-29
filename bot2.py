import asyncio
import json
import os
from pathlib import Path

from loguru import logger
from maxapi import Bot, Dispatcher
from maxapi.types import Command, MessageCreated, MessageCallback
from maxapi.utils.inline_keyboard import InlineKeyboardBuilder
from maxapi.types.attachments.buttons import CallbackButton

TOKEN = os.getenv("TOKEN") or os.getenv("MAX_BOT_TOKEN")
ADMIN_ID = int(os.getenv("ADMIN_ID", "0"))

bot = Bot(token=TOKEN)
dp = Dispatcher()

# --- Хранилище настроек (JSON) ---
DATA_DIR = Path(os.getenv("DATA_DIR", "."))
DATA_DIR.mkdir(parents=True, exist_ok=True)
SETTINGS_FILE = DATA_DIR / "settings.json"

DEFAULT_SETTINGS = {
    "prices": (
        "💰 Прайс-лист:\n\n"
        "• Консультация — 1 000 ₽\n"
        "• Настройка оборудования — 2 500 ₽\n"
        "• Обслуживание — 1 500 ₽\n\n"
        "Чтобы оставить заявку, напишите /order"
    ),
    "contacts": (
        "📞 Наши контакты:\n"
        "Телефон: +7 (999) 123-45-67\n"
        "Почта: info@example.com\n"
        "Адрес: г. Москва, ул. Примерная, д. 1"
    ),
}


def load_settings() -> dict:
    if SETTINGS_FILE.exists():
        try:
            data = json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
            merged = DEFAULT_SETTINGS.copy()
            merged.update(data)
            return merged
        except Exception as e:
            logger.error(f"Ошибка чтения settings.json: {e}")
    return DEFAULT_SETTINGS.copy()


def save_settings(data: dict) -> None:
    try:
        SETTINGS_FILE.write_text(
            json.dumps(data, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
    except Exception as e:
        logger.error(f"Ошибка сохранения settings.json: {e}")


settings = load_settings()

# Состояния и заявки в памяти
user_state = {}   # user_id -> состояние
user_orders = {}  # user_id -> {"name": ..., "phone": ...}
orders = {}       # order_id -> {"user_id": ..., "name": ..., "phone": ...}
order_counter = 0


def get_user_id(event) -> int | None:
    msg = getattr(event, "message", None)
    if msg:
        sender = getattr(msg, "sender", None)
        if sender:
            return getattr(sender, "user_id", None) or getattr(sender, "id", None)
        return getattr(msg, "sender_id", None) or getattr(msg, "user_id", None)

    cb = getattr(event, "callback", None)
    if cb:
        user = getattr(cb, "user", None)
        if user:
            return getattr(user, "user_id", None) or getattr(user, "id", None)
        return getattr(cb, "user_id", None)

    return getattr(event, "user_id", None) or getattr(event, "from_id", None)


def get_text(event) -> str:
    msg = getattr(event, "message", None)
    if not msg:
        return ""
    body = getattr(msg, "body", None)
    text = getattr(body, "text", None) or getattr(msg, "text", None) or ""
    return str(text).strip()


@dp.message_created(Command("start"))
async def cmd_start(event: MessageCreated):
    await event.message.answer(
        "Привет! Я бот для приёма заявок.\n\n"
        "Доступные команды:\n"
        "/order — оставить заявку\n"
        "/prices — посмотреть цены\n"
        "/contacts — наши контакты\n"
        "/cancel — отменить заявку"
    )


@dp.message_created(Command("order"))
async def cmd_order(event: MessageCreated):
    uid = get_user_id(event)
    user_state[uid] = "NAME"
    user_orders[uid] = {}
    await event.message.answer("Как вас зовут?")


@dp.message_created(Command("cancel"))
async def cmd_cancel(event: MessageCreated):
    uid = get_user_id(event)
    user_state.pop(uid, None)
    user_orders.pop(uid, None)
    await event.message.answer("Действие отменено. Напишите /order для новой заявки.")


@dp.message_created(Command("contacts"))
async def cmd_contacts(event: MessageCreated):
    await event.message.answer(settings["contacts"])


@dp.message_created(Command("prices"))
async def cmd_prices(event: MessageCreated):
    await event.message.answer(settings["prices"])


# --- Команды админа для редактирования ---
@dp.message_created(Command("edit_prices"))
async def cmd_edit_prices(event: MessageCreated):
    uid = get_user_id(event)
    if uid != ADMIN_ID:
        await event.message.answer("⛔ Нет прав.")
        return
    user_state[uid] = "EDIT_PRICES"
    await event.message.answer(
        "Пришлите новый текст для прайса одним сообщением.\n"
        "Для отмены отправьте /cancel."
    )


@dp.message_created(Command("edit_contacts"))
async def cmd_edit_contacts(event: MessageCreated):
    uid = get_user_id(event)
    if uid != ADMIN_ID:
        await event.message.answer("⛔ Нет прав.")
        return
    user_state[uid] = "EDIT_CONTACTS"
    await event.message.answer(
        "Пришлите новый текст для контактов одним сообщением.\n"
        "Для отмены отправьте /cancel."
    )


@dp.message_created()
async def on_text(event: MessageCreated):
    global order_counter
    uid = get_user_id(event)
    state = user_state.get(uid)
    text = get_text(event)

    if not text or text.startswith("/"):
        return

    # Редактирование прайса админом
    if state == "EDIT_PRICES":
        settings["prices"] = text
        save_settings(settings)
        user_state.pop(uid, None)
        await event.message.answer("✅ Прайс обновлён!")
        return

    # Редактирование контактов админом
    if state == "EDIT_CONTACTS":
        settings["contacts"] = text
        save_settings(settings)
        user_state.pop(uid, None)
        await event.message.answer("✅ Контакты обновлены!")
        return

    # Сценарий заявки
    if state == "NAME":
        user_orders[uid]["name"] = text
        user_state[uid] = "PHONE"
        await event.message.answer("Отлично! Теперь напишите ваш телефон:")
        return

    if state == "PHONE":
        user_orders[uid]["phone"] = text
        order = user_orders.pop(uid)
        user_state.pop(uid, None)

        order_counter += 1
        order_id = order_counter
        orders[order_id] = {
            "user_id": uid,
            "name": order["name"],
            "phone": order["phone"],
        }

        await event.message.answer(
            f"✅ Заявка #{order_id} принята!\n"
            f"Имя: {order['name']}\n"
            f"Телефон: {order['phone']}"
        )

        if ADMIN_ID:
            kb = InlineKeyboardBuilder()
            kb.row(
                CallbackButton(text="✅ Принять", payload=f"accept_{order_id}"),
                CallbackButton(text="❌ Отменить", payload=f"reject_{order_id}"),
            )
            try:
                await bot.send_message(
                    user_id=ADMIN_ID,
                    text=(
                        f"🆕 Новая заявка #{order_id}\n"
                        f"Клиент ID: {uid}\n"
                        f"Имя: {order['name']}\n"
                        f"Телефон: {order['phone']}"
                    ),
                    attachments=[kb.as_markup()],
                )
            except Exception as e:
                logger.error(f"Ошибка отправки админу: {e}")
        return

    await event.message.answer("Напишите /order, чтобы оставить заявку.")

@dp.message_callback()
async def on_callback(event: MessageCallback):
    uid = get_user_id(event)
    payload = getattr(event, "payload", None) or getattr(
        getattr(event, "callback", None), "payload", ""
    )

    logger.info(
        f"CALLBACK: payload={payload!r}, uid={uid!r}, ADMIN_ID={ADMIN_ID!r}"
    )

    # Подробный дамп события, чтобы увидеть, где лежит ID нажавшего
    try:
        dump = event.model_dump()
        logger.info(f"CALLBACK_DUMP: {dump}")
    except Exception:
        logger.info(f"CALLBACK_REPR: {event!r}")
        logger.info(
            f"CALLBACK_DIR: {[a for a in dir(event) if not a.startswith('_')]}"
        )

    if uid != ADMIN_ID:
        logger.warning(
            f"ACCESS DENIED: uid={uid!r} != ADMIN_ID={ADMIN_ID!r}"
        )
        await event.message.answer("⛔ Нет прав.")
        return

    if "_" not in payload:
        logger.warning(f"Bad payload without underscore: {payload!r}")
        return

    action, raw_id = payload.split("_", 1)
    try:
        order_id = int(raw_id)
    except ValueError:
        logger.warning(f"Bad order id in payload: {payload!r}")
        return

    logger.info(f"Processing action={action}, order_id={order_id}")

    order = orders.pop(order_id, None)
    if not order:
        logger.warning(f"Order #{order_id} not found in memory")
        await event.message.answer(
            f"Заявка #{order_id} не найдена (возможно, уже обработана или бот перезапускался)."
        )
        return

    if action == "accept":
        await event.message.answer(f"✅ Заявка #{order_id} принята.")
        try:
            await bot.send_message(
                user_id=order["user_id"],
                text=(
                    f"✅ Ваша заявка #{order_id} принята!\n"
                    f"С вами скоро свяжутся по телефону {order['phone']}."
                ),
            )
            logger.info(f"Client {order['user_id']} notified: accepted #{order_id}")
        except Exception as e:
            logger.error(f"Не удалось уведомить клиента: {e}")

    elif action == "reject":
        await event.message.answer(f"❌ Заявка #{order_id} отклонена.")
        try:
            await bot.send_message(
                user_id=order["user_id"],
                text=f"❌ К сожалению, ваша заявка #{order_id} отклонена.",
            )
            logger.info(f"Client {order['user_id']} notified: rejected #{order_id}")
        except Exception as e:
            logger.error(f"Не удалось уведомить клиента: {e}")



async def main():
    logger.info("Бот запущен...")
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
