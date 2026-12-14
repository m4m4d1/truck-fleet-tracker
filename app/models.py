"""Data model for truck telemetry (GPS pings) and trips."""
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator

from .config import CORRIDOR_BY_ID, DRIVERS, TRUCK_BY_ID, TRUCK_IDS


class PingIn(BaseModel):
    """One position report from a truck's GPS tracker."""

    truck_id: str
    trip_id: str | None = Field(None, description="Trip the truck is on; empty while parked at a depot")
    timestamp: datetime | None = Field(None, description="Report time; defaults to now (UTC)")
    lat: float = Field(..., ge=-11.5, le=6.5, description="Latitude (Indonesia)")
    lon: float = Field(..., ge=94.5, le=141.5, description="Longitude (Indonesia)")
    speed_kmh: float = Field(..., ge=0, le=140)
    trip_km: float | None = Field(None, ge=0, le=3000, description="Distance driven since the trip started")
    fuel_l: float | None = Field(None, ge=0, le=5000, description="Fuel used since the trip started, litres")
    ignition: bool = True
    driver_id: str | None = Field(None, description="Driver at the wheel (from the driver card)")

    @field_validator("truck_id")
    @classmethod
    def known_truck(cls, v: str) -> str:
        if v not in TRUCK_IDS:
            raise ValueError(f"unknown truck '{v}'")
        return v

    @field_validator("driver_id")
    @classmethod
    def known_driver(cls, v: str | None) -> str | None:
        if v is not None and v not in DRIVERS:
            raise ValueError(f"unknown driver '{v}'")
        return v


class TripIn(BaseModel):
    """A planned trip: which truck, which way along which corridor, and its load."""

    id: str = Field(..., min_length=3, max_length=40, pattern=r"^[A-Za-z0-9_-]+$")
    truck_id: str
    corridor_id: str
    direction: Literal["forward", "reverse"] = "forward"
    cargo: str = Field("General cargo", max_length=80)
    payload_t: float = Field(..., ge=0, le=80, description="Payload from the weighbridge ticket, tonnes")
    departure_planned: datetime
    arrival_planned: datetime | None = Field(None, description="Defaults to the timetable for the corridor")
    drivers: list[str] = Field(default_factory=list)

    @field_validator("truck_id")
    @classmethod
    def known_truck(cls, v: str) -> str:
        if v not in TRUCK_IDS:
            raise ValueError(f"unknown truck '{v}'")
        return v

    @field_validator("corridor_id")
    @classmethod
    def known_corridor(cls, v: str) -> str:
        if v not in CORRIDOR_BY_ID:
            raise ValueError(f"unknown corridor '{v}'")
        return v

    @model_validator(mode="after")
    def check_drivers_and_times(self) -> "TripIn":
        for d in self.drivers:
            if d not in DRIVERS:
                raise ValueError(f"unknown driver '{d}'")
        if not self.drivers:
            self.drivers = list(TRUCK_BY_ID[self.truck_id]["drivers"])
        if self.arrival_planned and self.arrival_planned <= self.departure_planned:
            raise ValueError("arrival_planned must be after departure_planned")
        return self


class Ping(PingIn):
    timestamp: datetime
