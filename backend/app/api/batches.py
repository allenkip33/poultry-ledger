from flask import Blueprint, jsonify
from app.models.batch import Batch
from app.services.stock import stock_summary
from app.schemas.stock import StockSummarySchema

bp = Blueprint("batches", __name__)

@bp.get("/batches/<string:code>/stock")
def get_batch_stock(code):
    # 1. Find the batch in the database
    batch = Batch.query.filter_by(code=code).first()
    
    # 2. If it doesn't exist, return a 404 error
    if not batch:
        return jsonify({"error": f"Batch {code} not found"}), 404

    # 3. Call your service layer (the brain)
    summary_data = stock_summary(batch)

    # 4. Serialize the dictionary to JSON using Marshmallow
    schema = StockSummarySchema()
    return jsonify(schema.dump(summary_data))