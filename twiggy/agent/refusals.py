"""Refusals in words for the person in the chat.

The messages in `twiggy.domain` are read by AI assistants over MCP, so they name tools and next calls. The
chat must not repeat them: here every refusal code has its own plain sentence, and an unknown code gets a
general one, never the original message.
"""

from typing import Any

from twiggy.db import session_scope
from twiggy.domain.cart import MAX_QUANTITY
from twiggy.models import Dish, Restaurant

_GENERAL = "That step did not work. Please try again, or say it another way."
_SENTENCES = {
    "CART_EMPTY": "Your cart is empty. Tell me what you would like to eat.",
    "CART_CHANGED": "Something in your order (a dish, an amount, a price or the address) changed after I "
    "showed it to you.",
    "CONFIRMATION_INVALID": "That order summary is no longer valid.",
    # Placing any order uses up every open preview, so this one may not be the one that was bought.
    "CONFIRMATION_USED": "An order has already been placed since I showed you this one. You can see it on "
    "your orders page.",
    "CONFIRMATION_EXPIRED": "I showed you that order too long ago, so it has to be checked again first.",
    "SECOND_CONFIRMATION_REQUIRED": "This is a bigger order, so I need a second yes from you.",
    "INVALID_QUANTITY": f"You can order up to {MAX_QUANTITY} of one dish.",
    "DISH_NOT_FOUND": "I could not find that dish on the menu.",
    "RESTAURANT_NOT_FOUND": "I could not find that restaurant.",
    "NOT_IN_CART": "That dish is not in your cart.",
    "ORDER_NOT_FOUND": "I could not find an order.",
    "BLOCKED_BY_GENIE": "I skipped this step, and nothing changed.",
}
_PROGRESS = {
    "PREPARING": "already being cooked",
    "OUT_FOR_DELIVERY": "already on the way",
    "DELIVERED": "already delivered",
}


def plain_refusal(error: dict[str, Any], name: str = "") -> str:
    """What to tell the user. `name` is the dish or restaurant the refusal is about, when known."""
    match error.get("code"):
        case "DISH_BLOCKED":
            reasons = ", ".join(error.get("reasons", [])).replace("_", " ")
            return (
                f"{name or 'That dish'} does not fit the diet and allergies set for this order"
                f"{f' ({reasons})' if reasons else ''}. I can find you a safe dish instead."
            )
        case "RESTAURANT_CLOSED":
            return f"{name or 'That restaurant'} is closed right now and cannot take orders."
        case "OUT_OF_DELIVERY_AREA":
            return f"{name or 'That restaurant'} does not deliver to your address."
        case "OVER_ORDER_LIMIT" if "total" in error and "max_total" in error:
            return (
                f"That would make the total ₹{error['total']}, over the ₹{error['max_total']} limit you set "
                "for this order. Pick something cheaper, or tell me a higher limit."
            )
        case "SECOND_CONFIRMATION_REQUIRED" if "total" in error:
            return f"This is a bigger order (₹{error['total']}), so I need a second yes from you."
        case "DIFFERENT_RESTAURANT":
            current = error.get("current_restaurant_name") or "another restaurant"
            return f"Your cart has dishes from {current}, and one order comes from one restaurant."
        case "CANNOT_CANCEL":
            progress = _PROGRESS.get(str(error.get("status_now")), "too far along")
            return f"Your order is {progress}, so it can no longer be cancelled."
        case code:
            return _SENTENCES.get(str(code), _GENERAL)


async def explain(error: dict[str, Any]) -> str:
    """`plain_refusal` with the dish or restaurant looked up, because a refusal carries only its id."""
    name = ""
    if error.get("dish_id") or error.get("restaurant_id"):
        async with session_scope() as session:
            if dish_id := error.get("dish_id"):
                dish = await session.get(Dish, dish_id)
                name = dish.name if dish else ""
            else:
                restaurant = await session.get(Restaurant, error["restaurant_id"])
                name = restaurant.name if restaurant else ""
    return plain_refusal(error, name)
