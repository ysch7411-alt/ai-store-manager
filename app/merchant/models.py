"""Merchant data model.

Each merchant is a store that customers can call. The core
identifier is the phone_number — the original called number
that appears in the SIP Diversion header after call forwarding.
"""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional


@dataclass
class Merchant:
    """A merchant (store) in the AI Store Manager system.

    Attributes:
        id: Auto-increment primary key.
        name: Store display name.
        phone_number: Bound phone number (original called number). Unique.
        category: Industry category (餐饮/酒店/零售/...).
        business_hours: Daily business hours description.
        address: Physical store address.
        parking_info: Parking information.
        menu_or_services: Menu or services (JSON string or text).
        booking_rules: Booking/reservation rules.
        special_notes: Any special notes for the AI agent.
        greeting_template: Welcome greeting template, supports {name}.
        is_active: Whether this merchant is currently active.
        created_at: Record creation timestamp.
        updated_at: Last update timestamp.
    """

    id: int = 0
    name: str = ""
    phone_number: str = ""
    category: str = ""
    business_hours: str = ""
    address: str = ""
    parking_info: str = ""
    menu_or_services: str = ""
    booking_rules: str = ""
    special_notes: str = ""
    greeting_template: str = "您好，欢迎致电{name}，请问有什么可以帮您？"
    is_active: bool = True
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None

    def to_dict(self) -> dict:
        """Convert to dictionary for serialization."""
        return {
            "id": self.id,
            "name": self.name,
            "phone_number": self.phone_number,
            "category": self.category,
            "business_hours": self.business_hours,
            "address": self.address,
            "parking_info": self.parking_info,
            "menu_or_services": self.menu_or_services,
            "booking_rules": self.booking_rules,
            "special_notes": self.special_notes,
            "greeting_template": self.greeting_template,
            "is_active": self.is_active,
        }

    @classmethod
    def from_row(cls, row: dict) -> "Merchant":
        """Create Merchant from database row."""
        return cls(
            id=row["id"],
            name=row["name"],
            phone_number=row["phone_number"],
            category=row.get("category", ""),
            business_hours=row.get("business_hours", ""),
            address=row.get("address", ""),
            parking_info=row.get("parking_info", ""),
            menu_or_services=row.get("menu_or_services", ""),
            booking_rules=row.get("booking_rules", ""),
            special_notes=row.get("special_notes", ""),
            greeting_template=row.get("greeting_template", "您好，欢迎致电{name}，请问有什么可以帮您？"),
            is_active=row.get("is_active", True),
            created_at=row.get("created_at"),
            updated_at=row.get("updated_at"),
        )
