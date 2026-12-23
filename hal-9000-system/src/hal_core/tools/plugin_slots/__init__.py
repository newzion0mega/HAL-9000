"""Disabled v2 plugin slots package."""
from .base import HALPluginSlot
from .calendar_mail import CalendarMailPluginSlot
from .smart_home import SmartHomePluginSlot

__all__ = ["HALPluginSlot", "SmartHomePluginSlot", "CalendarMailPluginSlot"]
