from datetime import date
from decimal import Decimal
from typing import List, Optional

from sqlalchemy import (Boolean, CheckConstraint, Date, Enum, ForeignKey, Index, Numeric,
                        String, false)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, LedgerEntryMixin, TimestampMixin
from app.models.enums import ExpenseCategory, FeedType, PaymentDirection, PaymentMethod

Money = Numeric(12, 2)


class Buyer(Base, TimestampMixin):
    __tablename__ = "buyers"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100), unique=True, index=True)
    phone: Mapped[Optional[str]] = mapped_column(String(20))


class Sale(Base, LedgerEntryMixin):
    __tablename__ = "sales"
    __table_args__ = (
        CheckConstraint("birds > 0", name="ck_sale_birds_positive"),
        CheckConstraint("price_per_bird > 0", name="ck_sale_price_positive"),
        Index("ix_sales_batch_date", "batch_id", "sold_on"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    batch_id: Mapped[int] = mapped_column(ForeignKey("batches.id"), index=True)
    buyer_id: Mapped[int] = mapped_column(ForeignKey("buyers.id"), index=True)
    sold_on: Mapped[date] = mapped_column(Date)
    birds: Mapped[int]
    price_per_bird: Mapped[Decimal] = mapped_column(Money)
    total: Mapped[Decimal] = mapped_column(Money)
    note: Mapped[Optional[str]] = mapped_column(String(500))

    buyer: Mapped["Buyer"] = relationship(lazy="joined")
    allocations: Mapped[List["PaymentAllocation"]] = relationship(back_populates="sale")


class Expense(Base, LedgerEntryMixin):
    """Every cost: chicks, feed, vaccines, labour and so on.

    batch_id is NULL only when is_overhead is True: General overhead is an
    explicit choice, never a default (spec 4.4)."""

    __tablename__ = "expenses"
    __table_args__ = (
        CheckConstraint("amount > 0", name="ck_expense_amount_positive"),
        Index("ix_expenses_batch_date", "batch_id", "spent_on"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    batch_id: Mapped[Optional[int]] = mapped_column(ForeignKey("batches.id"), index=True)
    is_overhead: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    category: Mapped[ExpenseCategory] = mapped_column(Enum(ExpenseCategory, native_enum=False, length=20))
    feed_type: Mapped[Optional[FeedType]] = mapped_column(Enum(FeedType, native_enum=False, length=20))
    bags: Mapped[Optional[Decimal]] = mapped_column(Numeric(10, 2))
    cost_per_bag: Mapped[Optional[Decimal]] = mapped_column(Money)
    amount: Mapped[Decimal] = mapped_column(Money)
    supplier: Mapped[Optional[str]] = mapped_column(String(100))
    payment_method: Mapped[PaymentMethod] = mapped_column(Enum(PaymentMethod, native_enum=False, length=20))
    mpesa_code: Mapped[Optional[str]] = mapped_column(String(20), index=True)
    spent_on: Mapped[date] = mapped_column(Date)
    note: Mapped[Optional[str]] = mapped_column(String(500))
    task_id: Mapped[Optional[int]] = mapped_column(ForeignKey("tasks.id"))

    @property
    def is_paid(self) -> bool:
        return self.payment_method != PaymentMethod.CREDIT


class Payment(Base, LedgerEntryMixin):
    """A receipt (money in) or a payout (money out), usually an M-Pesa
    transaction. Matched to sales through PaymentAllocation rows."""

    __tablename__ = "payments"
    __table_args__ = (CheckConstraint("amount > 0", name="ck_payment_amount_positive"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    direction: Mapped[PaymentDirection] = mapped_column(
        Enum(PaymentDirection, native_enum=False, length=10), default=PaymentDirection.IN
    )
    method: Mapped[PaymentMethod] = mapped_column(Enum(PaymentMethod, native_enum=False, length=20))
    mpesa_code: Mapped[Optional[str]] = mapped_column(String(20), index=True)
    amount: Mapped[Decimal] = mapped_column(Money)
    paid_on: Mapped[date] = mapped_column(Date, index=True)
    payer: Mapped[Optional[str]] = mapped_column(String(100))
    buyer_id: Mapped[Optional[int]] = mapped_column(ForeignKey("buyers.id"))
    note: Mapped[Optional[str]] = mapped_column(String(500))
    # Staff confirmed "yes, this is a second entry" for a repeated M-Pesa code.
    duplicate_confirmed: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())

    allocations: Mapped[List["PaymentAllocation"]] = relationship(
        back_populates="payment", cascade="all, delete-orphan"
    )

    @property
    def allocated(self) -> Decimal:
        return sum((a.amount for a in self.allocations), Decimal("0"))

    @property
    def match_status(self) -> str:
        allocated = self.allocated
        if allocated == 0:
            return "unmatched"
        return "matched" if allocated == self.amount else "partial"


class PaymentAllocation(Base, TimestampMixin):
    """How much of one payment settles one sale. A receipt can be split across
    several sales (a buyer paying for two batches)."""

    __tablename__ = "payment_allocations"
    __table_args__ = (
        CheckConstraint("amount > 0", name="ck_allocation_amount_positive"),
        Index("ix_alloc_payment_sale", "payment_id", "sale_id", unique=True),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    payment_id: Mapped[int] = mapped_column(ForeignKey("payments.id"), index=True)
    sale_id: Mapped[int] = mapped_column(ForeignKey("sales.id"), index=True)
    amount: Mapped[Decimal] = mapped_column(Money)

    payment: Mapped["Payment"] = relationship(back_populates="allocations")
    sale: Mapped["Sale"] = relationship(back_populates="allocations")
