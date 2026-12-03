import enum
import os
from datetime import datetime
from decimal import Decimal

from sqlalchemy import DateTime, Enum, ForeignKey, Integer, Numeric, String, func, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

DATABASE_URL = os.environ.get(
    "DATABASE_URL",
    "postgresql+asyncpg://app:app@localhost:5432/delivery",
)

engine = create_async_engine(DATABASE_URL, echo=True)
SessionLocal = async_sessionmaker(engine, expire_on_commit=False)


class OrderStatus(enum.Enum):
    CREATED = "CREATED"
    ACCEPTED = "ACCEPTED"
    READY = "READY"
    DELIVERED = "DELIVERED"
    CANCELLED = "CANCELLED"


class Base(DeclarativeBase):
    pass


class RestaurantRow(Base):
    __tablename__ = "restaurants"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(200))
    address: Mapped[str] = mapped_column(String(300))


class DishRow(Base):
    __tablename__ = "dishes"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    restaurant_id: Mapped[int] = mapped_column(ForeignKey("restaurants.id"), index=True)
    name: Mapped[str] = mapped_column(String(200))
    price: Mapped[Decimal] = mapped_column(Numeric(10, 2))


class OrderRow(Base):
    __tablename__ = "orders"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    restaurant_id: Mapped[int] = mapped_column(ForeignKey("restaurants.id"))
    customer_name: Mapped[str] = mapped_column(String(200))
    delivery_address: Mapped[str] = mapped_column(String(300))
    status: Mapped[OrderStatus] = mapped_column(
        Enum(OrderStatus, name="order_status"), default=OrderStatus.CREATED, index=True
    )
    cancel_reason: Mapped[str | None] = mapped_column(String(200), nullable=True)
    total: Mapped[Decimal] = mapped_column(Numeric(10, 2))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class OrderItemRow(Base):
    __tablename__ = "order_items"
    # составной ключ: одно блюдо входит в заказ только одной позицией
    order_id: Mapped[int] = mapped_column(ForeignKey("orders.id"), primary_key=True)
    dish_id: Mapped[int] = mapped_column(ForeignKey("dishes.id"), primary_key=True)
    quantity: Mapped[int] = mapped_column(Integer)
    price: Mapped[Decimal] = mapped_column(Numeric(10, 2))  # цена на момент заказа


async def create_tables() -> None:
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)


# чтение по одному идентификатору 

async def get_restaurant(id: int) -> RestaurantRow | None:
    async with SessionLocal() as s:
        return await s.get(RestaurantRow, id)


async def get_dish(id: int) -> DishRow | None:
    async with SessionLocal() as s:
        return await s.get(DishRow, id)


async def get_order(id: int) -> OrderRow | None:
    async with SessionLocal() as s:
        return await s.get(OrderRow, id)


async def get_items(order_id: int) -> list[OrderItemRow]:
    async with SessionLocal() as s:
        res = await s.execute(
            select(OrderItemRow)
            .where(OrderItemRow.order_id == order_id)
            .order_by(OrderItemRow.dish_id)
        )
        return list(res.scalars())


async def list_dishes(restaurant_id: int) -> list[DishRow]:
    async with SessionLocal() as s:
        res = await s.execute(
            select(DishRow).where(DishRow.restaurant_id == restaurant_id).order_by(DishRow.id)
        )
        return list(res.scalars())


# чтение по списку идентификаторов (для DataLoader) 

async def get_restaurants(ids: list[int]) -> dict[int, RestaurantRow]:
    if not ids:
        return {}
    async with SessionLocal() as s:
        res = await s.execute(select(RestaurantRow).where(RestaurantRow.id.in_(ids)))
        return {r.id: r for r in res.scalars()}


async def get_dishes(ids: list[int]) -> dict[int, DishRow]:
    if not ids:
        return {}
    async with SessionLocal() as s:
        res = await s.execute(select(DishRow).where(DishRow.id.in_(ids)))
        return {d.id: d for d in res.scalars()}


async def get_items_by_orders(order_ids: list[int]) -> dict[int, list[OrderItemRow]]:
    if not order_ids:
        return {}
    async with SessionLocal() as s:
        res = await s.execute(
            select(OrderItemRow)
            .where(OrderItemRow.order_id.in_(order_ids))
            .order_by(OrderItemRow.order_id, OrderItemRow.dish_id)
        )
        result: dict[int, list[OrderItemRow]] = {}
        for item in res.scalars():
            result.setdefault(item.order_id, []).append(item)
        return result


# список заказов 

async def list_orders(status: OrderStatus | None = None) -> list[OrderRow]:
    async with SessionLocal() as s:
        stmt = select(OrderRow).order_by(OrderRow.created_at.desc(), OrderRow.id.desc())
        if status is not None:
            stmt = stmt.where(OrderRow.status == status)
        res = await s.execute(stmt)
        return list(res.scalars())

async def list_restaurants() -> list[RestaurantRow]:
    async with SessionLocal() as s:
        res = await s.execute(select(RestaurantRow).order_by(RestaurantRow.id))
        return list(res.scalars())