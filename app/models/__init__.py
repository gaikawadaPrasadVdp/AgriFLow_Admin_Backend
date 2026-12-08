"""
Importing this package registers every ORM model against
app.core.database.Base.metadata — required for Alembic autogenerate and
for `Base.metadata.create_all()` in tests/scripts.
"""
from app.models.crop import Crop, FarmVisit  # noqa: F401
from app.models.grain import CropInspection, GrainSale  # noqa: F401
from app.models.ledger import (  # noqa: F401
    AuditLog,
    BankChangeRequest,
    IdempotencyRecord,
    MarketRate,
    Notification,
    Transaction,
)
from app.models.sales import SalesOrder  # noqa: F401
from app.models.seed import Seed, SeedPurchase, SeedWarehouse  # noqa: F401
from app.models.user import (  # noqa: F401
    FarmerDocument,
    FarmerProfile,
    FcmDeviceToken,
    PushDelivery,
    RefreshToken,
    StaffProfile,
    User,
)
from app.models.visitor import Visitor  # noqa: F401
from app.models.warehouse import (  # noqa: F401
    BookingSlot,
    StockMovement,
    Warehouse,
    WarehouseBatch,
    WarehouseInventory,
    WarehouseSlot,
)

__all__ = [
    "User",
    "FarmerProfile",
    "StaffProfile",
    "RefreshToken",
    "FarmerDocument",
    "FcmDeviceToken",
    "PushDelivery",
    "Crop",
    "FarmVisit",
    "Seed",
    "SeedWarehouse",
    "SeedPurchase",
    "Warehouse",
    "WarehouseSlot",
    "WarehouseInventory",
    "WarehouseBatch",
    "StockMovement",
    "BookingSlot",
    "GrainSale",
    "CropInspection",
    "SalesOrder",
    "Visitor",
    "Transaction",
    "BankChangeRequest",
    "IdempotencyRecord",
    "Notification",
    "AuditLog",
    "MarketRate",
]
