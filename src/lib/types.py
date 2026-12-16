from datetime import datetime
from typing import NamedTuple

RecordingId = int
EventCode = int


class Event(NamedTuple):
    time: datetime
    code: EventCode
    name: str


class RecordingInfo(NamedTuple):
    id: RecordingId
    mousename: str
    zone: str | None
    phase: str | None
    time: datetime
    recording_device_id: int | None
