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

class DeathCause(str, Enum):
    DISEASE = "disease"
    ACCIDENT = "accident"
    SICK = "sick"
    UNKNOWN = "unknown"

class ReportedTo(str, Enum):
    POLICE = "police"
    CHIEF = "chief"
    NOT_REPORTED = "not_reported"