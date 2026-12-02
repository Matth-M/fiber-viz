from datetime import datetime
from typing import NamedTuple

RecordingId = int
EventCode = int


class Event(NamedTuple):
    time: datetime
    code: EventCode
    name: str
