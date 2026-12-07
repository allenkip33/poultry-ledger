from marshmallow import Schema, fields

class StockSummarySchema(Schema):
    received = fields.Int()
    alive = fields.Int()
    dead = fields.Int()
    stolen = fields.Int()
    sold = fields.Int()
    culled = fields.Int()
    transferred_out = fields.Int()
    balanced = fields.Bool()