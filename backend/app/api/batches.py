from flask import Blueprint, jsonify, request

from app.api import body, commit
from app.errors import ApiError
from app.models.ops import Task
from app.schemas import (BatchIn, HeadCountIn, OptionalReasonIn, ReasonIn, ResolveConflictIn,
                         StockEventIn, TaskIn, TheftReferenceIn)
from app.security import EVERYONE, OWNER, WRITERS, current_user, roles
from app.services import batches as batch_svc
from app.services import reports, stock
from app.utils import get_batch, get_or_404, lock_batch, today

bp = Blueprint("batches", __name__)


@bp.get("/batches")
@roles(*EVERYONE)
def list_batches():
    include_closed = request.args.get("include_closed", "1") != "0"
    batches = batch_svc.visible_batches(current_user, include_closed)
    return jsonify(batch_svc.batch_cards(current_user, batches))


@bp.post("/batches")
@roles(OWNER)
def create_batch():
    batch = batch_svc.create_batch(body(BatchIn), current_user.id)
    commit()
    return jsonify(batch_svc.batch_cards(current_user, [batch])[0]), 201


@bp.get("/batches/<string:code>")
@roles(*EVERYONE)
def batch_detail(code):
    batch = get_batch(code, current_user)
    card = batch_svc.batch_cards(current_user, [batch])[0]
    card["cost_per_bird"] = batch.cost_per_bird if current_user.sees_money else None
    card["tasks"] = [{"id": t.id, "kind": t.kind.value, "title": t.title, "due_on": t.due_on,
                      "done": t.done_at is not None}
                     for t in Task.query.filter_by(batch_id=batch.id).order_by(Task.due_on)]
    return jsonify(card)


@bp.post("/batches/<string:code>/close")
@roles(OWNER)
def close_batch(code):
    batch = get_batch(code)
    batch_svc.set_status(batch, True, body(OptionalReasonIn).get("reason"), current_user.id)
    commit()
    return jsonify(status=batch.status.value)


@bp.post("/batches/<string:code>/reopen")
@roles(OWNER)
def reopen_batch(code):
    batch = get_batch(code)
    batch_svc.set_status(batch, False, body(ReasonIn)["reason"], current_user.id)
    commit()
    return jsonify(status=batch.status.value)


# ---------------------------------------------------------------- stock

@bp.get("/batches/<string:code>/stock")
@roles(*EVERYONE)
def get_batch_stock(code):
    return jsonify(stock.stock_summary(get_batch(code, current_user)))


def _save_stock_event(code: str):
    data = body(StockEventIn)
    batch = get_batch(code or data.get("batch") or "", current_user, lock=True, must_be_open=True)
    event, warnings, created = stock.record_stock_event(batch, data, current_user.id,
                                                        offline=data["offline"])
    commit()
    return jsonify(entry=reports.stock_event_row(event, batch.code, current_user.full_name),
                   warnings=warnings, alive=stock.alive_count(batch),
                   status="conflict" if event.is_conflict else "saved"), (201 if created else 200)


@bp.post("/batches/<string:code>/stock")
@roles(*WRITERS)
def create_stock_event(code):
    return _save_stock_event(code)


@bp.post("/stock-events")
@roles(*WRITERS)
def create_stock_event_flat():
    return _save_stock_event(None)


@bp.get("/stock-events")
@roles(*EVERYONE)
def list_stock_events():
    code = request.args.get("batch")
    ids = [get_batch(code, current_user).id] if code else None
    kind = request.args.get("kind", "stock")
    if kind not in reports.STOCK_KIND_TYPES:
        raise ApiError("Unknown entry kind.")
    return jsonify(reports.stock_entries(ids, kind))


@bp.post("/stock-events/<int:event_id>/reverse")
@roles(OWNER)
def reverse_stock_event(event_id):
    stock.reverse_stock_event(stock.get_event(event_id), body(ReasonIn)["reason"], current_user.id)
    commit()
    return jsonify(status="reversed")


@bp.post("/stock-events/<int:event_id>/report")
@roles(*WRITERS)
def add_theft_reference(event_id):
    data = body(TheftReferenceIn)
    stock.add_theft_reference(stock.get_event(event_id), data["reported_to"],
                              data["report_reference"], current_user.id)
    commit()
    return jsonify(status="saved")


@bp.post("/stock-events/<int:event_id>/resolve")
@roles(OWNER)
def resolve_conflict(event_id):
    data = body(ResolveConflictIn)
    event = stock.get_event(event_id)
    batch = lock_batch(event.batch_id)
    stock.resolve_conflict(event, data["keep"], data["reason"], current_user.id, batch)
    commit()
    return jsonify(status="kept" if data["keep"] else "discarded", alive=stock.alive_count(batch))


@bp.post("/batches/<string:code>/headcounts")
@roles(*WRITERS)
def create_head_count(code):
    batch = get_batch(code, current_user, must_be_open=True)
    hc = stock.record_head_count(batch, body(HeadCountIn), current_user.id)
    commit()
    return jsonify(id=hc.id, stock=stock.stock_summary(batch)), 201


# ---------------------------------------------------------------- tasks

@bp.get("/tasks")
@roles(*EVERYONE)
def list_tasks():
    days = int(request.args.get("days", "0"))
    return jsonify(batch_svc.tasks_due(current_user, today(), days))


@bp.post("/batches/<string:code>/tasks")
@roles(OWNER)
def create_task(code):
    task = batch_svc.create_task(get_batch(code, must_be_open=True), body(TaskIn), current_user.id)
    commit()
    return jsonify(id=task.id), 201


@bp.post("/tasks/<int:task_id>/done")
@roles(*WRITERS)
def complete_task(task_id):
    batch_svc.complete_task(get_or_404(Task, task_id, "Task"), current_user.id)
    commit()
    return jsonify(status="done")
