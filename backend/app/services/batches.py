from datetime import date, timedelta
from typing import List, Optional

from sqlalchemy import select

from app.errors import ApiError
from app.extensions import db
from app.models.batch import Batch
from app.models.enums import BatchStatus, ExpenseCategory, PaymentMethod, Role, TaskKind
from app.models.money import Expense
from app.models.ops import Task
from app.services import money, stock
from app.services.audit import audit
from app.utils import money as to_money, today, utcnow


def create_batch(data: dict, user_id: int) -> Batch:
    code = data["code"].strip().upper()
    if db.session.execute(select(Batch.id).where(Batch.code == code)).first():
        raise ApiError(f"Batch {code} already exists. Choose another code.", 409, "duplicate_code")
    batch = Batch(code=code, placed_on=data["placed_on"], chicks_received=data["chicks_received"],
                  cost_per_bird=to_money(data.get("cost_per_bird") or 400),
                  target_price_per_bird=to_money(data["target_price_per_bird"]),
                  status=BatchStatus.OPEN)
    db.session.add(batch)
    db.session.flush()
    audit("batch", batch.id, "create", user_id, code=code, chicks=batch.chicks_received)

    # The chick purchase is the batch's first cost; record it so profit is right.
    if data.get("record_chick_cost", True):
        method = data.get("chick_payment_method") or "cash"
        expense = Expense(batch_id=batch.id, category=ExpenseCategory.CHICKS,
                          amount=to_money(batch.cost_per_bird * batch.chicks_received),
                          supplier=data.get("supplier"), payment_method=PaymentMethod(method),
                          spent_on=batch.placed_on, created_by_id=user_id,
                          note=f"{batch.chicks_received} chicks x {batch.cost_per_bird}")
        db.session.add(expense)
        db.session.flush()
        audit("expense", expense.id, "create", user_id, batch=code, category="chicks",
              amount=str(expense.amount))
    return batch


def set_status(batch: Batch, close: bool, reason: Optional[str], user_id: int) -> None:
    if close == (batch.status == BatchStatus.CLOSED):
        raise ApiError(f"Batch {batch.code} is already {'closed' if close else 'open'}.", 409)
    if close:
        summary = stock.stock_summary(batch)
        if summary["alive"] > 0 and not reason:
            raise ApiError(f"{summary['alive']} birds are still alive in {batch.code}. "
                           f"Record them as sold, culled or transferred, or give a reason "
                           f"for closing anyway.", code="birds_remaining",
                           extra={"alive": summary["alive"]})
    elif not reason:
        raise ApiError("Give a reason for reopening this batch.", code="reason_required")
    batch.status = BatchStatus.CLOSED if close else BatchStatus.OPEN
    batch.closed_at = utcnow() if close else None
    audit("batch", batch.id, "close" if close else "reopen", user_id, reason=reason)


def visible_batches(user, include_closed: bool = True) -> List[Batch]:
    stmt = select(Batch).order_by(Batch.status, Batch.placed_on.desc())
    if user.role == Role.ATTENDANT or not include_closed:
        stmt = stmt.where(Batch.status == BatchStatus.OPEN)
    return list(db.session.execute(stmt).scalars())


def batch_cards(user, batches: List[Batch]) -> List[dict]:
    """One card per batch (spec 4.1), computed with grouped queries."""
    sums = stock.summaries(batches)
    mort = stock.week_mortality(batches, today())
    profit = (money.batch_money(batches, {i: s["alive"] for i, s in sums.items()})
              if user.sees_money else {})
    cards = []
    for b in batches:
        card = {"code": b.code, "status": b.status.value, "placed_on": b.placed_on,
                "age_days": (today() - b.placed_on).days,
                "stock": sums[b.id], "mortality_week": mort[b.id]}
        if user.sees_money:
            card["money"] = profit[b.id]
            card["target_price_per_bird"] = b.target_price_per_bird
            card["cost_per_bird"] = b.cost_per_bird
        cards.append(card)
    return cards


def create_task(batch: Batch, data: dict, user_id: int) -> Task:
    task = Task(batch_id=batch.id, kind=TaskKind(data["kind"]), title=data["title"],
                due_on=data["due_on"])
    db.session.add(task)
    db.session.flush()
    audit("task", task.id, "create", user_id, title=task.title, due_on=str(task.due_on))
    return task


def tasks_due(user, day: date, horizon_days: int = 0) -> List[dict]:
    stmt = (select(Task, Batch.code).join(Batch, Batch.id == Task.batch_id)
            .where(Task.done_at.is_(None), Task.due_on <= day + timedelta(days=horizon_days),
                   Batch.status == BatchStatus.OPEN)
            .order_by(Task.due_on, Task.id))
    return [{"id": t.id, "batch": code, "kind": t.kind.value, "title": t.title,
             "due_on": t.due_on, "overdue": t.due_on < day}
            for t, code in db.session.execute(stmt)]


def complete_task(task: Task, user_id: int) -> None:
    if task.done_at:
        return
    task.done_at, task.done_by_id = utcnow(), user_id
    audit("task", task.id, "done", user_id)
