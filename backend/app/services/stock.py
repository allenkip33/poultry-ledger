from sqlalchemy import select, func
from app.extensions import db
from app.models.stock import StockEvent
from app.models.enums import StockEventType

def stock_summary(batch) -> dict:
    # 1. Ask the database for all events for this batch, grouped by type
    rows = db.session.execute(
        select(StockEvent.event_type, func.sum(StockEvent.count))
        .where(StockEvent.batch_id == batch.id, StockEvent.reversed_at.is_(None))
        .group_by(StockEvent.event_type)
    ).all()
    
    # 2. Turn the rows into a dictionary { "death": 21, "sale": 170 }
    by_type = {event_type: int(total) for event_type, total in rows}

    # 3. Grab the numbers we care about
    dead = by_type.get(StockEventType.DEATH, 0)
    stolen = by_type.get(StockEventType.THEFT, 0)
    sold = by_type.get(StockEventType.SALE, 0)
    culled = by_type.get(StockEventType.CULL, 0)
    out = by_type.get(StockEventType.TRANSFER_OUT, 0)

    # 4. The golden equation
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