from sqlalchemy import select, func
from app.extensions import db
from app.models.stock import StockEvent
from app.models.enums import StockEventType

def stock_summary(batch) -> dict:
    rows = db.session.execute(
        select(StockEvent.event_type, func.sum(StockEvent.count))
        .where(StockEvent.batch_id == batch.id, StockEvent.reversed_at.is_(None))
        .group_by(StockEvent.event_type)
    ).all()
    
    by_type = {event_type: int(total) for event_type, total in rows}

    dead = by_type.get(StockEventType.DEATH, 0)
    stolen = by_type.get(StockEventType.THEFT, 0)
    sold = by_type.get(StockEventType.SALE, 0)
    culled = by_type.get(StockEventType.CULL, 0)
    out = by_type.get(StockEventType.TRANSFER_OUT, 0)

    alive = batch.chicks_received - dead - stolen - sold - culled - out

    return {
        "received": batch.chicks_received,
        "alive": alive,
        "dead": dead,
        "stolen": stolen,
        "sold": sold,
        "culled": culled,
        "transferred_out": out,
        "balanced": alive >= 0 
    }