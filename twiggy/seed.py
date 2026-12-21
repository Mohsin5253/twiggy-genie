"""Load the organisers' dataset, keeping its ids exactly as given. Safe to run on every start."""

import asyncio
import json
import logging

from sqlalchemy import func, select

from twiggy.config import ROOT
from twiggy.db import create_schema, session_scope
from twiggy.models import Dish, Restaurant

logger = logging.getLogger(__name__)


async def seed_catalogue() -> None:
    async with session_scope() as session:
        if await session.scalar(select(func.count()).select_from(Dish)):
            return
        restaurants = json.loads((ROOT / "data" / "restaurants.json").read_text())
        dishes = json.loads((ROOT / "data" / "dishes.json").read_text())
        session.add_all(Restaurant(**row) for row in restaurants)
        await session.flush()
        session.add_all(Dish(**row) for row in dishes)
        logger.info("seeded %d restaurants and %d dishes", len(restaurants), len(dishes))


async def main() -> None:
    await create_schema()
    await seed_catalogue()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    asyncio.run(main())
