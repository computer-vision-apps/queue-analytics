"""Shared validation and immutable run snapshots."""

from typing import Annotated, Literal, Self
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from queue_analytics.domain.engine import QueueRules
from queue_analytics.domain.geometry import EntrySide, OrientedLine, Point
from queue_analytics.domain.region import GeometryError


class Payload(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, str_strip_whitespace=True, allow_inf_nan=False, strict=True)


SampleId = Annotated[str, Field(pattern=r"^[a-z0-9_]{1,40}$")]
ResourceId = Annotated[str, Field(pattern=r"^[0-9a-f]{32}$")]


class Coordinate(Payload):
    x: float = Field(ge=0, le=1)
    y: float = Field(ge=0, le=1)

    def point(self) -> Point:
        return Point(self.x, self.y)


class ExitLine(Payload):
    a: Coordinate
    b: Coordinate
    serviceSide: Literal["left", "right"] = "left"


class QueueConfig(Payload):
    sourceId: SampleId
    name: str = Field(min_length=1, max_length=80)
    roiPolygon: list[Coordinate] = Field(min_length=3, max_length=16)
    exitLine: ExitLine
    timezone: str = Field(default="UTC", min_length=1, max_length=80)
    detector: Literal["motion", "frozen", "exposure_frozen", "reference", "yolox"] = "yolox"
    tracker: Literal["greedy", "sort", "bytetrack"] = "bytetrack"
    confidence: float = Field(default=0.30, ge=0.05, le=0.99)
    nmsIou: float = Field(default=0.45, ge=0.05, le=0.95)
    frameStride: int = Field(default=1, ge=1, le=15)
    waitWindowSeconds: float = Field(default=60.0, ge=10.0, le=600.0)

    @field_validator("timezone")
    @classmethod
    def zone(cls, value: str) -> str:
        try:
            ZoneInfo(value)
        except (ValueError, ZoneInfoNotFoundError) as error:
            raise ValueError("choose a valid IANA time zone") from error
        return value

    @model_validator(mode="after")
    def geometry(self) -> Self:
        try:
            self.rules()
        except ValueError as error:
            raise GeometryError("invalid queue polygon or service line") from error
        return self

    def rules(self) -> QueueRules:
        line = self.exitLine
        return QueueRules(
            tuple(v.point() for v in self.roiPolygon),
            OrientedLine(line.a.point(), line.b.point(), EntrySide(line.serviceSide)),
        )


class StartRun(Payload):
    queueId: ResourceId
    clipId: SampleId
    speed: float = Field(default=4, ge=1, le=32)


class Annotation(Payload):
    mediaSeconds: float = Field(ge=0, le=1800)
    outcome: Literal["ENTERED_QUEUE", "REACHED_SERVICE", "LEFT_UNSERVED", "LOST"]
    reason: str = Field(min_length=1, max_length=300)
    actor: str = Field(default="local operator", min_length=1, max_length=80)
