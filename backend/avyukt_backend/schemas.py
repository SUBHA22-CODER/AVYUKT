"""Request payloads. Unknown fields are rejected so mistakes are not hidden."""

from enum import Enum
from typing import Annotated, Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator

Latitude = Annotated[float, Field(ge=-90, le=90)]
Longitude = Annotated[float, Field(ge=-180, le=180)]
Heading = Annotated[float, Field(ge=0, lt=360)]
Identifier = Annotated[str, Field(pattern=r"^[A-Za-z0-9_.-]{1,80}$")]
ShortText = Annotated[str, Field(max_length=80)]
Count = Annotated[int, Field(ge=0)]
NonNegative = Annotated[float, Field(ge=0)]


class EventType(str, Enum):
    VISIBILITY = "visibility_degradation"
    OBSTRUCTION = "stationary_obstruction"


class EventState(str, Enum):
    CANDIDATE = "CANDIDATE"
    CONFIRMED = "CONFIRMED"
    CLEARED = "CLEARED"
    RETRACTED = "RETRACTED"


class _Payload(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class EventIn(_Payload):
    schema_version: Literal["1.0"]
    event_id: Identifier
    node_id: Identifier
    event_type: EventType
    source_type: Literal["roadside_camera"]
    latitude: Latitude
    longitude: Longitude
    # Direction of travel of the affected traffic, in degrees from north.
    road_direction_deg: Heading | None = None
    affects_all_directions: bool = False
    confidence: Annotated[float, Field(ge=0, le=1)]
    validation_state: EventState
    visibility_class: Literal["REDUCED", "SEVERE"] | None = None
    object_label: ShortText | None = None
    lane_occupied: bool | None = None
    detector_version: ShortText
    observed_at: AwareDatetime
    created_at: AwareDatetime
    expires_at: AwareDatetime

    @model_validator(mode="after")
    def _consistent(self):
        if self.created_at < self.observed_at:
            raise ValueError("created_at is before observed_at")
        if self.expires_at <= self.created_at:
            raise ValueError("expires_at must be after created_at")
        if (self.event_type is EventType.VISIBILITY) != (self.visibility_class is not None):
            raise ValueError("visibility_class belongs to visibility events only")
        return self


class SensorReading(_Payload):
    sensor_id: ShortText | None
    temperature_c: float | None
    pressure_hpa: float | None
    timestamp: AwareDatetime | None
    status: Literal["OK", "STALE", "IMPLAUSIBLE", "UNAVAILABLE"]


class Heartbeat(_Payload):
    schema_version: Literal["1.0"]
    node_id: Identifier
    label: ShortText = ""
    latitude: Latitude
    longitude: Longitude
    software_version: ShortText
    detector_version: ShortText | None = None
    sent_at: AwareDatetime
    camera_state: Literal[
        "UNKNOWN", "ONLINE", "DEGRADED", "DISCONNECTED", "FROZEN",
        "UNDEREXPOSED", "OVEREXPOSED",
    ]
    camera_reasons: Annotated[list[ShortText], Field(max_length=10)] = []
    last_frame_age_s: NonNegative | None = None
    received_fps: NonNegative | None = None
    camera_reconnects: Count = 0
    processing_ms_median: NonNegative | None = None
    processing_ms_p95: NonNegative | None = None
    process_cpu_percent: NonNegative | None = None
    process_memory_mb: NonNegative | None = None
    visibility_class: Literal["CLEAR", "REDUCED", "SEVERE", "UNKNOWN"] = "UNKNOWN"
    visibility_trend: Literal["IMPROVING", "STABLE", "DETERIORATING", "UNKNOWN"] = "UNKNOWN"
    visibility_score: float | None = None
    visibility_reason: ShortText = ""
    pending_events: Count = 0
    publish_failures: Count = 0
    rejected_events: Count = 0
    discarded_events: Count = 0
    sensor: SensorReading | None = None


class RiderPosition(_Payload):
    latitude: Latitude
    longitude: Longitude
    accuracy_m: Annotated[float, Field(gt=0)]
    heading_deg: Heading | None = None
    speed_mps: NonNegative | None = None
