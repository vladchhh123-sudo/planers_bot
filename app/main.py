from __future__ import annotations

import asyncio
import logging
from contextlib import suppress

from aiogram import Bot, Dispatcher, F, Router
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ChatAction, ParseMode
from aiogram.filters import Command
from aiogram.types import BotCommand, CallbackQuery, Message

from .admin_panel import notify_admins_about_start, router as admin_router, setup_admin_panel
from .analytics import AnalyticsService
from .catalog import (
    BUNDLES,
    BUNDLES_LANDING_TEXT,
    CATALOG_TEXT,
    PAYMENT_TEXT_BUNDLE,
    PAYMENT_TEXT_SINGLE,
    PRODUCTS,
)
from .config import Config
from .keyboards import (
    bundle_buy_keyboard,
    bundles_keyboard,
    planners_keyboard,
    product_buy_keyboard,
    start_keyboard,
    url_button,
)
from .media import MediaNotFoundError, send_album
from .nurture import (
    setup_nurture,
    track_bundle_context,
    track_bundle_landing_context,
    track_catalog_context,
    track_payment_reached,
    track_product_context,
)
from .utils import render_text, user_first_name

router = Router()
logger = logging.getLogger(__name__)
analytics_service: AnalyticsService | None = None


def track_user(user: object) -> None:
    if analytics_service and user is not None:
        analytics_service.identify_user(user)


def track_event(
    user: object,
    event_type: str,
    *,
    step: str | None = None,
    payload: dict | None = None,
) -> None:
    if analytics_service and user is not None:
        analytics_service.track_event(user, event_type=event_type, step=step, payload=payload)


def track_step(user: object, step: str, *, payload: dict | None = None) -> None:
    if analytics_service and user is not None:
        analytics_service.track_step(user, step=step, payload=payload)


async def send_missing_media_notice(target: Message | CallbackQuery) -> None:
    text = (
        "Не удалось найти изображения для этого раздела. "
        "Проверь, что файлы лежат в нужной папке внутри <b>assets</b>."
    )
    if isinstance(target, CallbackQuery):
        await target.message.answer(text)
    else:
        await target.answer(text)


async def show_catalog(target: Message | CallbackQuery) -> None:
    if isinstance(target, Message):
        track_user(target.from_user)
        track_step(target.from_user, "catalog_menu")
        track_catalog_context(target.from_user)
        await target.answer(CATALOG_TEXT, reply_markup=planners_keyboard("main"))
    else:
        track_event(target.from_user, "callback", payload={"data": target.data})
        track_step(target.from_user, "catalog_menu")
        track_catalog_context(target.from_user)
        await target.answer()
        await target.message.answer(CATALOG_TEXT, reply_markup=planners_keyboard("main"))


async def show_bundles(target: CallbackQuery) -> None:
    track_event(target.from_user, "callback", payload={"data": target.data})
    track_step(target.from_user, "bundles_landing")
    track_bundle_landing_context(target.from_user)
    await target.answer()

    name = user_first_name(target.from_user)
    text = f"""{name}, это действительно лучший вариант.

Жизнь устроена так, что проблемы не живут по отдельности. Нет энергии — не будет и продуктивности. Нет контроля над деньгами — не будет и спокойствия. Нет системы привычек — цели так и останутся целями.

Поэтому мы собрали три набора, каждый из которых бьёт по конкретной точке, но системно.

<b>☄️ Выбирай свой набор:</b>

🪷 Продуктивность:

Планер задач + Планер привычек.

<s>Вместо 1 680 р.</s> → всего <b>549 р.</b> (экономия 1 131 р.)

⚖️ Жизнь по балансу:

Планер финансов + Планер целей + Дневник осознанности.

<s>Вместо 3 270 р.</s> → всего <b>849 р.</b> (экономия 2 421 р.)

🚀 <b>ЭКОСИСТЕМА РОСТА</b>:

Все 5 планеров.

<s>Вместо 4 950 р.</s> → <b>1 290 р.</b> (экономия 3 660 р.)"""

    await target.message.answer(
        text,
        reply_markup=bundles_keyboard(),
    )


async def send_product_album(
    callback: CallbackQuery,
    product_id: str,
    source: str,
    config: Config,
) -> None:
    track_event(callback.from_user, "callback", payload={"data": callback.data})
    product = PRODUCTS[product_id]
    name = user_first_name(callback.from_user)
    caption = render_text(product.album_caption, name=name)
    chat_id = callback.message.chat.id

    try:
        await callback.bot.send_chat_action(chat_id=chat_id, action=ChatAction.UPLOAD_PHOTO)
        await send_album(
            bot=callback.bot,
            chat_id=chat_id,
            base_dir=config.project_dir,
            relative_dir=product.asset_dir,
            caption=caption,
        )
    except MediaNotFoundError:
        logger.exception("Media not found for product %s", product_id)
        await send_missing_media_notice(callback)
        return

    track_step(callback.from_user, f"product_{product_id}_card", payload={"source": source})
    track_product_context(callback.from_user, product_id)

    await callback.message.answer(
        "👇",
        reply_markup=product_buy_keyboard(product_id),
    )


async def send_bundle_album(callback: CallbackQuery, bundle_id: str, config: Config) -> None:
    track_event(callback.from_user, "callback", payload={"data": callback.data})
    bundle = BUNDLES[bundle_id]
    chat_id = callback.message.chat.id

    try:
        await callback.bot.send_chat_action(chat_id=chat_id, action=ChatAction.UPLOAD_PHOTO)
        await send_album(
            bot=callback.bot,
            chat_id=chat_id,
            base_dir=config.project_dir,
            relative_dir="assets/planners/combo",
            caption=bundle.album_caption,
            specific_files=(bundle.image_file,),
        )
    except MediaNotFoundError:
        logger.exception("Media not found for bundle %s", bundle_id)
        await send_missing_media_notice(callback)
        return

    track_step(callback.from_user, f"bundle_{bundle_id}_card")
    track_bundle_context(callback.from_user, bundle_id)

    await callback.message.answer(
        "👇",
        reply_markup=bundle_buy_keyboard(bundle_id),
    )


async def send_product_payment(callback: CallbackQuery, product_id: str) -> None:
    product = PRODUCTS[product_id]
    url = product.payment_urls["green"]
    name = user_first_name(callback.from_user)
    text = render_text(PAYMENT_TEXT_SINGLE, name=name, url=url)

    track_step(callback.from_user, f"pay_product_{product_id}_green")
    track_payment_reached(callback.from_user, "product", product_id)

    await callback.message.answer(
        text,
        reply_markup=url_button("☄️ ПОЛУЧИТЬ ПЛАНЕР", url),
    )


async def send_bundle_payment(callback: CallbackQuery, bundle_id: str) -> None:
    bundle = BUNDLES[bundle_id]
    url = bundle.payment_urls["green"]
    name = user_first_name(callback.from_user)
    text = render_text(PAYMENT_TEXT_BUNDLE, name=name, url=url)

    track_step(callback.from_user, f"pay_bundle_{bundle_id}_green")
    track_payment_reached(callback.from_user, "bundle", bundle_id)

    await callback.message.answer(
        text,
        reply_markup=url_button("☄️ ПОЛУЧИТЬ НАБОР", url),
    )


@router.message(Command("start"))
async def command_start(message: Message) -> None:
    track_user(message.from_user)
    if analytics_service is not None:
        analytics_service.restart_nurture_cycle(message.from_user)
    track_event(message.from_user, "start_command", step="start_screen")
    await show_catalog(message)
    await notify_admins_about_start(message.bot, message.from_user)


@router.message(Command("menu"))
async def command_menu(message: Message) -> None:
    await show_catalog(message)


@router.callback_query(F.data == "catalog")
async def open_catalog(callback: CallbackQuery) -> None:
    await show_catalog(callback)


@router.callback_query(F.data == "bundles")
async def open_bundles(callback: CallbackQuery) -> None:
    await show_bundles(callback)


@router.callback_query(F.data.startswith("product:"))
async def open_product(callback: CallbackQuery, config: Config) -> None:
    await callback.answer("Загружаю планер…")
    _, product_id, source = callback.data.split(":", maxsplit=2)
    if product_id not in PRODUCTS:
        return
    await send_product_album(callback, product_id, source, config)


@router.callback_query(F.data.startswith("bundle:"))
async def open_bundle(callback: CallbackQuery, config: Config) -> None:
    await callback.answer("Загружаю набор…")
    _, bundle_id = callback.data.split(":", maxsplit=1)
    if bundle_id not in BUNDLES:
        return
    await send_bundle_album(callback, bundle_id, config)


@router.callback_query(F.data.startswith("buy:product:"))
async def buy_product(callback: CallbackQuery) -> None:
    track_event(callback.from_user, "callback", payload={"data": callback.data})
    await callback.answer()
    _, _, product_id = callback.data.split(":", maxsplit=2)
    if product_id not in PRODUCTS:
        return
    await send_product_payment(callback, product_id)


@router.callback_query(F.data.startswith("buy:bundle:"))
async def buy_bundle(callback: CallbackQuery) -> None:
    track_event(callback.from_user, "callback", payload={"data": callback.data})
    await callback.answer()
    _, _, bundle_id = callback.data.split(":", maxsplit=2)
    if bundle_id not in BUNDLES:
        return
    await send_bundle_payment(callback, bundle_id)


async def on_startup(bot: Bot, config: Config) -> None:
    global analytics_service

    if analytics_service is None:
        analytics_service = AnalyticsService(config.analytics_db_path)
        analytics_service.initialize()

    setup_admin_panel(analytics_service, config)
    setup_nurture(analytics_service, bot)

    await bot.delete_webhook(drop_pending_updates=False)

    commands = [
        BotCommand(command="start", description="Открыть планеры"),
        BotCommand(command="menu", description="Показать меню планеров"),
    ]
    await bot.set_my_commands(commands)


async def build_dispatcher(config: Config) -> Dispatcher:
    dp = Dispatcher()
    dp["config"] = config
    dp.include_router(admin_router)
    dp.include_router(router)
    return dp


async def main() -> None:
    with suppress(ImportError):
        import uvloop

        uvloop.install()

    config = Config.load()
    logging.basicConfig(
        level=getattr(logging, config.log_level, logging.INFO),
        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    )

    bot = Bot(
        token=config.bot_token,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
    )
    dp = await build_dispatcher(config)

    logger.info("Bot is starting")
    await on_startup(bot, config)
    await dp.start_polling(
        bot,
        allowed_updates=dp.resolve_used_update_types(),
        config=config,
    )


if __name__ == "__main__":
    asyncio.run(main())