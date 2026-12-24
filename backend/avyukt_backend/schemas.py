"""Request payloads. Unknown fields are rejected so mistakes are not hidden."""

from enum import Enum
from typing import Annotated, Literal
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator

Latitude = Annotated[float, Field(ge=-90, le=90)]
Longitude = Annotated[float, Field(ge=-180, le=180)]
Heading = Annotated[float, Field(ge=0, lt=360)]
NAME_PATTERN = r"^[A-Za-z0-9_.-]{1,80}$"
Identifier = Annotated[str, Field(pattern=NAME_PATTERN)]
# PostgreSQL cannot store the NUL character.
ShortText = Annotated[str, Field(max_length=80, pattern=r"^[^\x00]*$")]
Count = Annotated[int, Field(ge=0)]
NonNegative = Annotated[float, Field(ge=0)]


class EventType(str, Enum):
    VISIBILITY = "visibility_degradation"
    OBSTRUCTION = "stationary_obstruction"
    CAMERA_HEALTH = "camera_health"
    NODE_HEALTH = "node_health"


# Only these are ever shown to riders. Health events are for operators.
HAZARD_TYPES = (EventType.VISIBILITY, EventType.OBSTRUCTION)


class EventState(str, Enum):
    CANDIDATE = "CANDIDATE"
    CONFIRMED = "CONFIRMED"
    CLEARED = "CLEARED"
    RETRACTED = "RETRACTED"


class Severity(str, Enum):
    """How serious the hazard is. Confidence says how sure the system is."""

    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"


class LocationQuality(str, Enum):
    ESTIMATED = "ESTIMATED"  # position of the hazard, worked out by the node
    NODE_POSITION = "NODE_POSITION"  # position of the camera, not the hazard
    UNKNOWN = "UNKNOWN"  # no position; cannot alert riders


class _Payload(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class _Event(_Payload):
    """What both event formats share."""

    node_id: Identifier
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


def severity_of_old_event(state, visibility_class, lane_occupied) -> Severity:
    """Format 1.0 had no severity. The edge program uses the same rule."""
    if state == "CANDIDATE":
        return Severity.LOW
    if visibility_class == "SEVERE" or (visibility_class is None and lane_occupied):
        return Severity.HIGH
    return Severity.MEDIUM


class EventV1(_Event):
    """Format sent by nodes released before 2026-12-24."""

    schema_version: Literal["1.0"]
    event_id: Identifier
    event_type: Literal[EventType.VISIBILITY, EventType.OBSTRUCTION]
    source_type: Literal["roadside_camera"]
    latitude: Latitude
    longitude: Longitude

    def stored(self) -> dict:
        return self.model_dump(mode="json") | {
            "severity": severity_of_old_event(
                self.validation_state.value, self.visibility_class, self.lane_occupied).value,
            "location_quality": LocationQuality.NODE_POSITION.value,
            "location_accuracy_m": None, "camera_id": None, "health_state": None,
            "evidence": {}, "simulated": False,
        }


class EventIn(_Event):
    """Current event format, 2.0."""

    schema_version: Literal["2.0"]
    event_id: UUID
    camera_id: Identifier | None = None
    event_type: EventType
    source_type: Literal["roadside_camera", "mobile_camera"]
    severity: Severity
    latitude: Latitude | None
    longitude: Longitude | None
    location_quality: LocationQuality
    location_accuracy_m: Annotated[float, Field(gt=0)] | None = None
    health_state: ShortText | None = None
    # A few measured values that explain the decision. Never images.
    evidence: Annotated[
        dict[ShortText, bool | int | float | ShortText], Field(max_length=20)] = {}
    simulated: bool = False

    @model_validator(mode="after")
    def _location_and_health(self):
        if (self.latitude is None) != (self.longitude is None):
            raise ValueError("latitude and longitude belong together")
        if (self.latitude is None) != (self.location_quality is LocationQuality.UNKNOWN):
            raise ValueError("location_quality must be UNKNOWN exactly when there is no position")
        if self.latitude is None and self.location_accuracy_m is not None:
            raise ValueError("location_accuracy_m needs a position")
        if (self.event_type in HAZARD_TYPES) != (self.health_state is None):
            raise ValueError("health_state belongs to health events only")
        return self

    def stored(self) -> dict:
        return self.model_dump(mode="json")


AnyEvent = Annotated[EventV1 | EventIn, Field(discriminator="schema_version")]


class SensorReading(_Payload):
    sensor_id: ShortText | None
    temperature_c: float | None
    pressure_hpa: float | None
    timestamp: AwareDatetime | None
    status: Literal["OK", "STALE", "IMPLAUSIBLE", "UNAVAILABLE"]
    simulated: bool = False


class LightReading(_Payload):
    sensor_id: ShortText | None
    illuminance_lx: NonNegative | None
    timestamp: AwareDatetime | None
    status: Literal["OK", "STALE", "IMPLAUSIBLE", "UNAVAILABLE"]
    simulated: bool = False


class Heartbeat(_Payload):
    schema_version: Literal["1.0", "2.0"]
    node_id: Identifier
    label: ShortText = ""
    mode: Literal["roadside", "mobile"] = "roadside"
    camera_id: Identifier | None = None
    simulated: bool = False
    # A recorded video is not live, even when it shows a real road.
    input: Literal["live", "recorded"] | None = None
    machine: ShortText | None = None
    latitude: Latitude | None
    longitude: Longitude | None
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
    analysed_fps: NonNegative | None = None
    skipped_frames: Count = 0
    # From a picture's arrival at the node to its result.
    result_delay_ms: NonNegative | None = None
    # Objects in the latest picture by kind, for operators. Most are no hazard.
    objects: Annotated[dict[ShortText, Count], Field(max_length=20)] | None = None
    chip_temperature_c: Annotated[float, Field(ge=-60, le=200)] | None = None
    camera_reconnects: Count = 0
    # How well a moving node knows its position. The position itself is not wanted.
    location_state: Literal[
        "OK", "NO_SPEED", "MISSING", "STALE", "INVALID", "JUMPED",
        "NOT_CONFIGURED", "UNKNOWN"] | None = None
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
    light_sensor: LightReading | None = None

    @model_validator(mode="after")
    def _position_only_when_fixed(self):
        if self.mode == "mobile":
            if self.latitude is not None or self.longitude is not None:
                raise ValueError("a mobile heartbeat must not contain a position")
        elif self.latitude is None or self.longitude is None:
            raise ValueError("a roadside heartbeat needs a position")
        return self


class NodeRegistration(_Payload):
    node_id: Identifier


class StatusChange(_Payload):
    """Operators can close an event, but not make one more certain."""

    state: Literal["CLEARED", "RETRACTED"]


class RiderPosition(_Payload):
    latitude: Latitude
    longitude: Longitude
    accuracy_m: Annotated[float, Field(gt=0)]
    heading_deg: Heading | None = None
    speed_mps: NonNegative | None = None
