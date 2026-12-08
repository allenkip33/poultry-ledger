from enum import Enum


class Role(str, Enum):
    OWNER = "owner"
    ATTENDANT = "attendant"
    ACCOUNTANT = "accountant"


class BatchStatus(str, Enum):
    OPEN = "open"
    CLOSED = "closed"


class StockEventType(str, Enum):
    DEATH = "death"
    THEFT = "theft"
    SALE = "sale"
    CULL = "cull"
    TRANSFER_OUT = "transfer_out"
    SICK_RECOVERED = "sick_recovered"


# Event types that take birds out of the flock. SICK_RECOVERED is a health
# record only and never changes the alive count.
REMOVAL_TYPES = (
    StockEventType.DEATH,
    StockEventType.THEFT,
    StockEventType.SALE,
    StockEventType.CULL,
    StockEventType.TRANSFER_OUT,
)


class DeathCause(str, Enum):
    DISEASE = "disease"
    ACCIDENT = "accident"
    SICK = "sick"
    UNKNOWN = "unknown"


class ReportedTo(str, Enum):
    POLICE = "police"
    CHIEF = "chief"
    NOT_REPORTED = "not_reported"


class ExpenseCategory(str, Enum):
    CHICKS = "chicks"
    FEED = "feed"
    VACCINE = "vaccine"
    MEDICINE = "medicine"
    LABOUR = "labour"
    TRANSPORT = "transport"
    EQUIPMENT = "equipment"
    UTILITIES = "utilities"
    OTHER = "other"


class FeedType(str, Enum):
    STARTER = "starter"
    GROWER = "grower"
    FINISHER = "finisher"


class PaymentMethod(str, Enum):
    MPESA = "mpesa"
    CASH = "cash"
    BANK = "bank"
    CREDIT = "credit"  # bought on credit: owed, not yet paid


class PaymentDirection(str, Enum):
    IN = "in"    # money received (buyers paying for birds)
    OUT = "out"  # money paid out (suppliers)


class TaskKind(str, Enum):
    VACCINE = "vaccine"
    FEED = "feed"
    OTHER = "other"
