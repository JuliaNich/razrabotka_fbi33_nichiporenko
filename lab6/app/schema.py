import logging
from datetime import datetime
from decimal import Decimal

import strawberry
from graphql import GraphQLError

from typing import AsyncGenerator

from app import db, events, services   

from strawberry.dataloader import DataLoader
from strawberry.types import Info

log = logging.getLogger(__name__)

OrderStatus = strawberry.enum(db.OrderStatus)


# вспомогательное 

def parse_id(value: str) -> int:
    try:
        return int(value)
    except ValueError:
        raise GraphQLError(
            f"Некорректный идентификатор: {value}",
            extensions={"code": "NOT_FOUND"},
        )


ERROR_CODES = {
    services.NotFound: "NOT_FOUND",
    services.TransitionNotAllowed: "TRANSITION_NOT_ALLOWED",
    services.OrderValidationError: "VALIDATION_ERROR",
}


async def call(operation):
    try:
        return await operation
    except tuple(ERROR_CODES) as exc:
        raise GraphQLError(str(exc), extensions={"code": ERROR_CODES[type(exc)]})
    except Exception:
        log.exception("Ошибка при выполнении операции")
        raise GraphQLError("Internal error", extensions={"code": "INTERNAL_ERROR"})

async def load_restaurants(ids: list[int]) -> list[db.RestaurantRow | None]:
    found = await db.get_restaurants(ids)
    return [found.get(i) for i in ids]


async def load_dishes(ids: list[int]) -> list[db.DishRow | None]:
    found = await db.get_dishes(ids)
    return [found.get(i) for i in ids]


async def load_items(order_ids: list[int]) -> list[list[db.OrderItemRow]]:
    found = await db.get_items_by_orders(order_ids)
    return [found.get(i, []) for i in order_ids]


async def get_context() -> dict:
    # вызывается на каждый GraphQL-запрос, поэтому загрузчики новые
    return {
        "restaurants": DataLoader(load_fn=load_restaurants),
        "dishes": DataLoader(load_fn=load_dishes),
        "items": DataLoader(load_fn=load_items),
    }

# типы 

@strawberry.type
class Restaurant:
    id: strawberry.ID
    name: str
    address: str

    @strawberry.field
    async def dishes(self) -> list["Dish"]:       
        rows = await db.list_dishes(int(self.id))
        return [to_dish(r) for r in rows]


@strawberry.type
class Dish:
    id: strawberry.ID
    name: str
    price: Decimal
    restaurant_id: strawberry.Private[int]

    @strawberry.field
    async def restaurant(self, info: Info) -> Restaurant:      
        row = await info.context["restaurants"].load(self.restaurant_id)
        return to_restaurant(row)


@strawberry.type
class OrderItem:
    quantity: int
    price: Decimal
    dish_id: strawberry.Private[int]

    @strawberry.field
    def amount(self) -> Decimal:
        return self.price * self.quantity

    @strawberry.field
    async def dish(self, info: Info) -> Dish:                  
        row = await info.context["dishes"].load(self.dish_id)
        return to_dish(row)


@strawberry.type
class Order:
    id: strawberry.ID
    status: OrderStatus
    total: Decimal
    created_at: datetime
    customer_name: str
    delivery_address: str
    cancel_reason: str | None
    restaurant_id: strawberry.Private[int]

    @strawberry.field
    async def restaurant(self, info: Info) -> Restaurant:      
        row = await info.context["restaurants"].load(self.restaurant_id)
        return to_restaurant(row)

    @strawberry.field
    async def items(self, info: Info) -> list[OrderItem]:      
        rows = await info.context["items"].load(int(self.id))
        return [to_item(r) for r in rows]

# преобразование строк БД в типы схемы 

def to_restaurant(row: db.RestaurantRow) -> Restaurant:
    return Restaurant(id=strawberry.ID(str(row.id)), name=row.name, address=row.address)


def to_dish(row: db.DishRow) -> Dish:
    return Dish(
        id=strawberry.ID(str(row.id)),
        name=row.name,
        price=row.price,
        restaurant_id=row.restaurant_id,
    )


def to_item(row: db.OrderItemRow) -> OrderItem:
    return OrderItem(quantity=row.quantity, price=row.price, dish_id=row.dish_id)


def to_order(row: db.OrderRow) -> Order:
    return Order(
        id=strawberry.ID(str(row.id)),
        status=row.status,
        total=row.total,
        created_at=row.created_at,
        customer_name=row.customer_name,
        delivery_address=row.delivery_address,
        cancel_reason=row.cancel_reason,
        restaurant_id=row.restaurant_id,
    )


# ---------- входные типы ----------

@strawberry.input
class CreateOrderItemInput:
    dish_id: strawberry.ID
    quantity: int


@strawberry.input
class CreateOrderInput:
    restaurant_id: strawberry.ID
    customer_name: str
    delivery_address: str
    items: list[CreateOrderItemInput]


# запросы 

@strawberry.type
class Query:
    @strawberry.field
    async def order(self, id: strawberry.ID) -> Order | None:
        try:
            oid = int(id)
        except ValueError:
            return None
        row = await db.get_order(oid)
        return to_order(row) if row else None

    @strawberry.field
    async def orders(self, status: OrderStatus | None = None) -> list[Order]:
        return [to_order(r) for r in await db.list_orders(status)]

    @strawberry.field
    async def restaurants(self) -> list[Restaurant]:
        return [to_restaurant(r) for r in await db.list_restaurants()]


# мутации 

@strawberry.type
class Mutation:
    @strawberry.mutation
    async def create_order(self, input: CreateOrderInput) -> Order | None:
        items = [(parse_id(i.dish_id), i.quantity) for i in input.items]
        row = await call(
            services.create_order(
                parse_id(input.restaurant_id),
                input.customer_name,
                input.delivery_address,
                items,
            )
        )
        return to_order(row)

    @strawberry.mutation
    async def accept_order(self, id: strawberry.ID) -> Order | None:
        return to_order(await call(services.accept(parse_id(id))))

    @strawberry.mutation
    async def mark_order_ready(self, id: strawberry.ID) -> Order | None:
        return to_order(await call(services.mark_ready(parse_id(id))))

    @strawberry.mutation
    async def mark_order_delivered(self, id: strawberry.ID) -> Order | None:
        return to_order(await call(services.mark_delivered(parse_id(id))))

    @strawberry.mutation
    async def cancel_order(self, id: strawberry.ID, reason: str) -> Order | None:
        return to_order(await call(services.cancel(parse_id(id), reason)))

FINAL_STATES = {db.OrderStatus.DELIVERED, db.OrderStatus.CANCELLED}


@strawberry.type
class Subscription:
    @strawberry.subscription
    async def order_status_changed(
        self, order_id: strawberry.ID
    ) -> AsyncGenerator[Order, None]:
        oid = parse_id(order_id)
        # очередь регистрируем ДО чтения текущего состояния,
        # иначе событие между чтением и регистрацией потеряется
        queue = events.subscribe(oid)
        try:
            row = await db.get_order(oid)
            if row is None:
                raise GraphQLError(
                    f"Заказ {oid} не найден",
                    extensions={"code": "NOT_FOUND"},
                )
            yield to_order(row)  # текущее состояние сразу при подключении
            status = row.status
            while status not in FINAL_STATES:
                event = await queue.get()
                status = event.status  # состояние берём из события, не из БД
                fresh = await db.get_order(oid)
                order = to_order(fresh)
                order.status = status
                yield order
        finally:
            events.unsubscribe(oid, queue)

schema = strawberry.Schema(query=Query, mutation=Mutation, subscription=Subscription)