"""Request validation. Messages say what is wrong and how to fix it."""
from marshmallow import EXCLUDE, Schema, ValidationError, fields, validate, validates_schema

from app.models.enums import (DeathCause, ExpenseCategory, FeedType, PaymentDirection,
                              PaymentMethod, ReportedTo, Role, StockEventType, TaskKind)


def one_of(enum, label):
    values = [e.value for e in enum]
    return validate.OneOf(values, error=f"Choose a {label}: {', '.join(values)}.")


def positive_int(label):
    return fields.Int(required=True, strict=False, validate=validate.Range(
        min=1, error=f"Enter a {label} of 1 or more."),
        error_messages={"invalid": f"Enter a whole number for {label}.",
                        "required": f"Enter the {label}."})


def amount_field(label="amount", required=True):
    return fields.Decimal(required=required, allow_none=not required, places=2, as_string=False,
                          error_messages={"invalid": f"Enter the {label} as a number.",
                                          "required": f"Enter the {label}."})


def date_field(label, required=True):
    return fields.Date(required=required, error_messages={
        "invalid": f"Enter the {label} as YYYY-MM-DD.", "required": f"Enter the {label}."})


class Base(Schema):
    class Meta:
        unknown = EXCLUDE

    client_uuid = fields.Str(load_default=None, validate=validate.Length(max=36))


class LoginIn(Schema):
    class Meta:
        unknown = EXCLUDE
    phone = fields.Str(required=True, error_messages={"required": "Enter your phone number."})
    password = fields.Str(required=True, error_messages={"required": "Enter your password."})


class UserIn(Schema):
    class Meta:
        unknown = EXCLUDE
    phone = fields.Str(required=True, validate=validate.Length(min=9, max=20))
    full_name = fields.Str(required=True, validate=validate.Length(min=2, max=100))
    role = fields.Str(required=True, validate=one_of(Role, "role"))
    password = fields.Str(required=True, validate=validate.Length(
        min=6, error="Use a password of at least 6 characters."))


class UserPatch(Schema):
    class Meta:
        unknown = EXCLUDE
    full_name = fields.Str(validate=validate.Length(min=2, max=100))
    role = fields.Str(validate=one_of(Role, "role"))
    password = fields.Str(validate=validate.Length(min=6, error="Use a password of at least 6 characters."))
    is_active = fields.Bool()


class BatchIn(Schema):
    class Meta:
        unknown = EXCLUDE
    code = fields.Str(required=True, validate=validate.Regexp(
        r"^[A-Za-z0-9-]{2,20}$", error="Use letters, numbers and dashes, for example 2026-B07."))
    placed_on = date_field("date the chicks arrived")
    chicks_received = positive_int("number of chicks received")
    cost_per_bird = amount_field("cost per chick", required=False)
    target_price_per_bird = amount_field("target selling price per bird")
    record_chick_cost = fields.Bool(load_default=True)
    chick_payment_method = fields.Str(load_default="cash", validate=one_of(PaymentMethod, "payment method"))
    supplier = fields.Str(load_default=None)


class ReasonIn(Schema):
    class Meta:
        unknown = EXCLUDE
    reason = fields.Str(required=True, validate=validate.Length(
        min=3, max=300, error="Give a reason of at least 3 characters."),
        error_messages={"required": "Give a reason."})


class OptionalReasonIn(Schema):
    class Meta:
        unknown = EXCLUDE
    reason = fields.Str(load_default=None, validate=validate.Length(max=300))


class StockEventIn(Base):
    batch = fields.Str(load_default=None)
    event_type = fields.Str(required=True, validate=one_of(StockEventType, "type"))
    count = positive_int("count")
    occurred_on = date_field("date")
    note = fields.Str(load_default=None, validate=validate.Length(max=500))
    cause = fields.Str(load_default=None, validate=one_of(DeathCause, "cause"))
    reported_to = fields.Str(load_default=None, validate=one_of(ReportedTo, "'reported to'"))
    report_reference = fields.Str(load_default=None, validate=validate.Length(max=60))
    offline = fields.Bool(load_default=False)

    @validates_schema
    def rules(self, data, **_):
        if data["event_type"] == "death" and not data.get("cause"):
            raise ValidationError("Choose a cause for the death.", field_name="cause")
        if data["event_type"] == "theft" and not data.get("reported_to"):
            raise ValidationError("Say whether the theft was reported: police, chief or not reported.",
                                  field_name="reported_to")


class TheftReferenceIn(Schema):
    class Meta:
        unknown = EXCLUDE
    reported_to = fields.Str(required=True, validate=validate.OneOf(
        ["police", "chief"], error="Choose police or chief."))
    report_reference = fields.Str(required=True, validate=validate.Length(
        min=2, max=60, error="Enter the report reference number."))


class ResolveConflictIn(ReasonIn):
    keep = fields.Bool(required=True)


class HeadCountIn(Base):
    counted_on = date_field("date of the count")
    count = fields.Int(required=True, validate=validate.Range(min=0, error="Enter 0 or more birds."))
    note = fields.Str(load_default=None)


class AllocationIn(Schema):
    sale_id = fields.Int(required=True)
    amount = amount_field()


class SaleIn(Base):
    batch = fields.Str(required=True, error_messages={"required": "Choose a batch."})
    buyer_id = fields.Int(load_default=None)
    buyer_name = fields.Str(load_default=None, validate=validate.Length(max=100))
    buyer_phone = fields.Str(load_default=None)
    sold_on = date_field("sale date")
    birds = fields.Int(load_default=None, validate=validate.Range(min=1, error="Enter 1 or more birds."))
    total_amount = amount_field("total amount", required=False)
    price_per_bird = amount_field("price per bird", required=False)
    payment_status = fields.Str(load_default="unpaid", validate=validate.OneOf(
        ["paid", "part_paid", "unpaid"], error="Choose paid in full, part paid or not yet paid."))
    amount_received = amount_field("amount received now", required=False)
    payment_method = fields.Str(load_default=None, validate=one_of(PaymentMethod, "payment method"))
    mpesa_code = fields.Str(load_default=None, validate=validate.Length(max=20))
    confirm_duplicate = fields.Bool(load_default=False)
    note = fields.Str(load_default=None)


class PaymentIn(Base):
    direction = fields.Str(load_default="in", validate=one_of(PaymentDirection, "direction"))
    method = fields.Str(load_default=None, validate=one_of(PaymentMethod, "payment method"))
    mpesa_code = fields.Str(load_default=None, validate=validate.Regexp(
        r"^[A-Za-z0-9]{6,20}$", error="An M-Pesa code is letters and numbers, like QWE1A2B3C4."))
    amount = amount_field()
    paid_on = date_field("payment date")
    payer = fields.Str(load_default=None, validate=validate.Length(max=100))
    buyer_id = fields.Int(load_default=None)
    note = fields.Str(load_default=None)
    confirm_duplicate = fields.Bool(load_default=False)
    allocations = fields.List(fields.Nested(AllocationIn), load_default=list)


class AllocationsIn(Schema):
    allocations = fields.List(fields.Nested(AllocationIn), required=True)


class ExpenseIn(Base):
    batch = fields.Str(load_default=None)
    general_overhead = fields.Bool(load_default=False)
    category = fields.Str(required=True, validate=one_of(ExpenseCategory, "category"))
    feed_type = fields.Str(load_default=None, validate=one_of(FeedType, "feed type"))
    bags = fields.Decimal(load_default=None, places=2)
    cost_per_bag = amount_field("cost per bag", required=False)
    amount = amount_field(required=False)
    supplier = fields.Str(load_default=None, validate=validate.Length(max=100))
    payment_method = fields.Str(load_default=None, validate=one_of(PaymentMethod, "payment method"))
    mpesa_code = fields.Str(load_default=None, validate=validate.Length(max=20))
    spent_on = date_field("date")
    note = fields.Str(load_default=None)
    task_id = fields.Int(load_default=None)


class AssignBatchIn(Schema):
    class Meta:
        unknown = EXCLUDE
    batch = fields.Str(load_default=None)
    general_overhead = fields.Bool(load_default=False)


class TaskIn(Schema):
    class Meta:
        unknown = EXCLUDE
    kind = fields.Str(required=True, validate=one_of(TaskKind, "task kind"))
    title = fields.Str(required=True, validate=validate.Length(min=2, max=120))
    due_on = date_field("due date")


class DismissIn(ReasonIn):
    key = fields.Str(required=True)


class BuyerIn(Schema):
    class Meta:
        unknown = EXCLUDE
    name = fields.Str(required=True, validate=validate.Length(min=2, max=100))
    phone = fields.Str(load_default=None)
