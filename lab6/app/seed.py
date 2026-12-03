import asyncio
import random
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from app.db import (
    Base,
    DishRow,
    OrderItemRow,
    OrderRow,
    OrderStatus,
    RestaurantRow,
    SessionLocal,
    engine,
)

RESTAURANTS = [
    ("Пицца Рома", "ул. Ленина, 10"),
    ("Суши Токио", "пр. Карла Маркса, 25"),
    ("Бургерная №1", "ул. Гоголя, 7"),
    ("Хинкальная", "ул. Серебренниковская, 14"),
    ("Вок и лапша", "Красный пр., 50"),
]
DISH_NAMES = [
    "Фирменное блюдо", "Салат", "Суп дня", "Горячее", "Гарнир",
    "Десерт", "Лимонад", "Кофе", "Закуска", "Сет",
]
CUSTOMERS = ["Иван", "Мария", "Пётр", "Анна", "Сергей", "Ольга", "Дмитрий", "Елена"]
REASONS = ["Передумал", "Долгое ожидание", "Ошибся адресом", "Заказал в другом месте"]

# 100 заказов, в каждом состоянии есть заказы
STATUS_PLAN = (
    [OrderStatus.CREATED] * 15
    + [OrderStatus.ACCEPTED] * 20
    + [OrderStatus.READY] * 15
    + [OrderStatus.DELIVERED] * 35
    + [OrderStatus.CANCELLED] * 15
)


async def seed() -> None:
    random.seed(42)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)

    async with SessionLocal() as s:
        restaurants: list[RestaurantRow] = []
        dishes_by_rest: dict[int, list[DishRow]] = {}
        for name, address in RESTAURANTS:
            r = RestaurantRow(name=name, address=address)
            s.add(r)
            await s.flush()
            restaurants.append(r)
            dishes = []
            for i, dname in enumerate(DISH_NAMES, start=1):
                d = DishRow(
                    restaurant_id=r.id,
                    name=f"{dname} ({r.name})",
                    price=Decimal(random.randrange(150, 1500, 10)) + Decimal("0.00"),
                )
                s.add(d)
                dishes.append(d)
            await s.flush()
            dishes_by_rest[r.id] = dishes

        now = datetime.now(timezone.utc)
        for n, status in enumerate(STATUS_PLAN):
            r = random.choice(restaurants)
            picked = random.sample(dishes_by_rest[r.id], k=random.randint(1, 5))
            lines = [(d, random.randint(1, 5)) for d in picked]
            total = sum((d.price * q for d, q in lines), start=Decimal("0.00"))
            order = OrderRow(
                restaurant_id=r.id,
                customer_name=random.choice(CUSTOMERS),
                delivery_address=f"ул. Тестовая, {random.randint(1, 120)}",
                status=status,
                cancel_reason=random.choice(REASONS)
                if status == OrderStatus.CANCELLED
                else None,
                total=total,
                created_at=now - timedelta(minutes=n * 7),
            )
            s.add(order)
            await s.flush()
            for d, q in lines:
                s.add(OrderItemRow(order_id=order.id, dish_id=d.id, quantity=q, price=d.price))
        await s.commit()
    print("Готово: 5 ресторанов, 50 блюд, 100 заказов")


if __name__ == "__main__":
    asyncio.run(seed())