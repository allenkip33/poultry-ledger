from flask import Blueprint, Response, jsonify, request

from app.api import body, commit
from app.errors import ApiError
from app.schemas import DismissIn
from app.security import EVERYONE, MONEY_READERS, OWNER, current_user, roles
from app.services import attention, audit, reports
from app.services import batches as batch_svc
from app.utils import get_batch, today

bp = Blueprint("insights", __name__)


@bp.get("/dashboard")
@roles(*EVERYONE)
def dashboard():
    code = request.args.get("batch")
    open_batches = batch_svc.visible_batches(current_user, include_closed=False)
    batch = get_batch(code, current_user) if code else (open_batches[0] if open_batches else None)
    data = reports.dashboard(current_user, batch)
    data["batches"] = [b.code for b in open_batches]
    data["today"] = batch_svc.tasks_due(current_user, today())
    return jsonify(data)


@bp.get("/attention")
@roles(*EVERYONE)
def list_attention():
    return jsonify(attention.collect(current_user))


@bp.post("/attention/dismiss")
@roles(OWNER)
def dismiss():
    data = body(DismissIn)
    attention.dismiss(current_user, data["key"], data["reason"])
    commit()
    return jsonify(status="dismissed")


@bp.get("/search")
@roles(*EVERYONE)
def search():
    return jsonify(reports.search(current_user, request.args.get("q", "")))


@bp.get("/audit")
@roles(*MONEY_READERS)
def audit_log():
    return jsonify(audit.history(request.args.get("entity"),
                                 request.args.get("entity_id", type=int),
                                 min(request.args.get("limit", 200, type=int), 1000)))


@bp.get("/history/<string:entity>/<int:entity_id>")
@roles(*EVERYONE)
def entry_history(entity, entity_id):
    if not current_user.sees_money and entity not in ("stock_event", "head_count", "task"):
        raise ApiError("Your role cannot see this history.", 403, "forbidden")
    return jsonify(audit.history(entity, entity_id))


REPORTS = {
    "weekly": ("Weekly summary", lambda b: reports.weekly_summary(b)),
    "pnl": ("Batch P&L", lambda b: reports.batch_pnl(b)),
    "losses": ("Loss report", lambda b: reports.loss_report(b)),
    "cashflow": ("Cash flow", lambda b: reports.cash_flow()),
}


@bp.get("/reports/<string:name>")
@roles(*MONEY_READERS)
def report(name):
    if name not in REPORTS:
        raise ApiError("Unknown report.", 404, "not_found")
    code = request.args.get("batch")
    batch = get_batch(code) if code else None
    title, build = REPORTS[name]
    data = build(batch)
    if request.args.get("format") != "csv":
        return jsonify(data)

    filters = f"batch={code}" if code else "all batches"
    if name == "pnl":
        rows = data["categories"]
    elif name == "losses":
        rows = data["rows"]
    else:
        rows = data
    csv_text = reports.to_csv(title, rows, current_user, filters)
    filename = f"{name}-{code or 'all'}-{today():%Y%m%d}.csv"
    return Response(csv_text, mimetype="text/csv",
                    headers={"Content-Disposition": f'attachment; filename="{filename}"'})
