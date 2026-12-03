from decimal import Decimal

from sqlalchemy import select

from app import events
from app.db import (
    DishRow,
    OrderItemRow,
    OrderRow,
    OrderStatus,
    RestaurantRow,
    SessionLocal,
)


class NotFound(Exception):
    pass


class TransitionNotAllowed(Exception):
    pass


class OrderValidationError(Exception):
    pass


# событие -> (допустимые исходные состояния, новое состояние)
TRANSITIONS: dict[str, tuple[set[OrderStatus], OrderStatus]] = {
    "accept": ({OrderStatus.CREATED}, OrderStatus.ACCEPTED),
    "mark_ready": ({OrderStatus.ACCEPTED}, OrderStatus.READY),
    "mark_delivered": ({OrderStatus.READY}, OrderStatus.DELIVERED),
    "cancel": ({OrderStatus.CREATED, OrderStatus.ACCEPTED}, OrderStatus.CANCELLED),
}

MAX_ITEMS = 10
MAX_QUANTITY = 20


async def create_order(
    restaurant_id: int,
    customer_name: str,
    delivery_address: str,
    items: list[tuple[int, int]],  # (dish_id, quantity)
) -> OrderRow:
    customer_name = customer_name.strip()
    delivery_address = delivery_address.strip()
    if not customer_name:
        raise OrderValidationError("Имя клиента не указано")
    if not delivery_address:
        raise OrderValidationError("Адрес доставки не указан")
    if not 1 <= len(items) <= MAX_ITEMS:
        raise OrderValidationError(f"В заказе должно быть от 1 до {MAX_ITEMS} позиций")
    dish_ids = [d for d, _ in items]
    if len(set(dish_ids)) != len(dish_ids):
        raise OrderValidationError("Одно блюдо может входить в заказ только одной позицией")
    for dish_id, qty in items:
        if not 1 <= qty <= MAX_QUANTITY:
            raise OrderValidationError(
                f"Количество блюда {dish_id} должно быть от 1 до {MAX_QUANTITY}"
            )

    async with SessionLocal() as s:
        if await s.get(RestaurantRow, restaurant_id) is None:
            raise NotFound(f"Ресторан {restaurant_id} не найден")

        res = await s.execute(select(DishRow).where(DishRow.id.in_(dish_ids)))
        dishes = {d.id: d for d in res.scalars()}
        for dish_id in dish_ids:
            dish = dishes.get(dish_id)
            if dish is None:
                raise NotFound(f"Блюдо {dish_id} не найдено")
            if dish.restaurant_id != restaurant_id:
                raise OrderValidationError(
                    f"Блюдо {dish_id} не принадлежит ресторану {restaurant_id}"
                )

        total = sum(
            (dishes[d].price * qty for d, qty in items), start=Decimal("0.00")
        )
        order = OrderRow(
            restaurant_id=restaurant_id,
            customer_name=customer_name,
            delivery_address=delivery_address,
            status=OrderStatus.CREATED,
            total=total,
        )
        s.add(order)
        await s.flush()  # получаем order.id
        for dish_id, qty in items:
            s.add(
                OrderItemRow(
                    order_id=order.id,
                    dish_id=dish_id,
                    quantity=qty,
                    price=dishes[dish_id].price,
                )
            )
        await s.commit()
        await s.refresh(order)
        return order


async def _transition(order_id: int, event: str, cancel_reason: str | None = None) -> OrderRow:
    allowed_from, new_status = TRANSITIONS[event]
    async with SessionLocal() as s:
        # блокируем строку, чтобы два конкурентных события не обошли проверку
        res = await s.execute(
            select(OrderRow).where(OrderRow.id == order_id).with_for_update()
        )
        order = res.scalar_one_or_none()
        if order is None:
            raise NotFound(f"Заказ {order_id} не найден")
        if order.status not in allowed_from:
            raise TransitionNotAllowed(
                f"Событие {event} недопустимо в состоянии {order.status.value}"
            )
        order.status = new_status
        if cancel_reason is not None:
            order.cancel_reason = cancel_reason
        await s.commit()
        await s.refresh(order)

    # публикуем только после успешного commit
    events.publish(events.OrderStatusChanged(order.id, order.status))
    return order


async def accept(order_id: int) -> OrderRow:
    return await _transition(order_id, "accept")


async def mark_ready(order_id: int) -> OrderRow:
    return await _transition(order_id, "mark_ready")


async def mark_delivered(order_id: int) -> OrderRow:
    return await _transition(order_id, "mark_delivered")


async def cancel(order_id: int, reason: str) -> OrderRow:
    reason = reason.strip()
    if not 3 <= len(reason) <= 200:
        raise OrderValidationError("Причина отмены должна быть длиной от 3 до 200 символов")
    return await _transition(order_id, "cancel", cancel_reason=reason)