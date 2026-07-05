from __future__ import annotations

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from .catalog import BUNDLES, PRODUCTS

BTN_OPEN_BUNDLES = "☄️ НАБОРЫ ПЛАНЕРОВ"
BTN_GET_PLANNER = "☄️ ПОЛУЧИТЬ ПЛАНЕР"
BTN_GET_SET = "☄️ ПОЛУЧИТЬ НАБОР"


def start_keyboard() -> InlineKeyboardMarkup:
    return planners_keyboard("main")


def url_button(text: str, url: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text=text, url=url)]]
    )


def planners_keyboard(source: str = "main") -> InlineKeyboardMarkup:
    rows = [
        [InlineKeyboardButton(text=product.button_text, callback_data=f"product:{product.id}:{source}")]
        for product in PRODUCTS.values()
    ]
    rows.append([InlineKeyboardButton(text=BTN_OPEN_BUNDLES, callback_data="bundles")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def bundles_keyboard() -> InlineKeyboardMarkup:
    rows = [
        [InlineKeyboardButton(text=bundle.button_text, callback_data=f"bundle:{bundle.id}")]
        for bundle in BUNDLES.values()
    ]
    rows.append([InlineKeyboardButton(text="⬅️ К ПЛАНЕРАМ", callback_data="catalog")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def product_buy_keyboard(product_id: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text=BTN_GET_PLANNER, callback_data=f"buy:product:{product_id}")]
        ]
    )


def bundle_buy_keyboard(bundle_id: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text=BTN_GET_SET, callback_data=f"buy:bundle:{bundle_id}")]
        ]
    )