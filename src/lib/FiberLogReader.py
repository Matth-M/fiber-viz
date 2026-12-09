import itertools as it
import logging
import re
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd

from src.lib.types import Event, EventCode, RecordingId

logger = logging.getLogger(__name__)


class FiberLogReader(object):
    def __init__(self, log: Path):
        with log.open("r") as f:
            loglines = f.readlines()

        # Match for this line:
        # 2026-05-04 17:38:02.638: DeviceEvent *gate*<class 'blocks.autogate.Gate.Gate'>*social gate*[TraceLogic][social gate][012] LOG ANIMAL IS IN SIDE B*None
        event_re = re.compile(
            r"DeviceEvent\s*\*.*\*(?P<zone>[\w\s]+)\*.*\[(?P<event_code>\d+)\]\s*(?P<event_name>.+)\*"
        )

        # Matches: 2026-05-05 06:01:50.763: Starting phase: Phase.PHASE3
        phase_re = re.compile(r"Starting phase:\s*(?P<phase>[\w\.]+)")

        zones = []

        areas = {"timestamp": [], "area": []}
        recordings = {"timestamp": [], "recording_id": []}
        events = {}
        phases = {}
        recording_number = None
        for line in loglines:
            area_parse = parse_area_from_logline(line)
            if area_parse:
                timestamp = parse_timestamp_from_logline(line)
                if not timestamp:
                    logger.warning(f"Couldn't parse timestamp: {line}")
                area = area_parse
                areas["area"].append(area)
                areas["timestamp"].append(timestamp)
                continue

            record_parse = parse_mousename_record_from_logline(line)
            if record_parse:
                timestamp = parse_timestamp_from_logline(line)
                if not timestamp:
                    logger.warning(f"Couldn't parse timestamp: {line}")
                mouse_name, recording_number = record_parse
                recordings["recording_id"].append(recording_number)
                recordings["timestamp"].append(timestamp)
                continue

            event_match = event_re.search(line)
            if event_match and recording_number is not None:
                timestamp = parse_timestamp_from_logline(line)
                if not timestamp:
                    logger.warning(f"Couldn't parse timestamp: {line}")
                groups = event_match.groupdict()
                event_code = int(groups["event_code"])
                event_name = groups["event_name"]
                zone = groups["zone"]
                zones.append((timestamp, zone))
                if recording_number not in events:
                    events[recording_number] = {}
                events[recording_number][event_code] = Event(
                    timestamp,
                    event_code,
                    event_name,
                )
                continue

            phase_match = phase_re.search(line)
            if phase_match:
                timestamp = parse_timestamp_from_logline(line)
                if not timestamp:
                    logger.warning(f"Couldn't parse timestamp: {line}")
                phase = phase_match.groups()[0]
                if phase not in phases:
                    phases[phase] = timestamp

        self.areas = {
            "timestamp": np.array(areas["timestamp"], dtype="datetime64[us]"),
            "area": np.array(areas["area"]),
        }
        self.recordings = {
            "timestamp": np.array(recordings["timestamp"], dtype="datetime64[us]"),
            "recording_id": np.array(recordings["recording_id"]),
        }
        self.phases = phases
        self.zones = zones
        self.events: dict[RecordingId, dict[EventCode, Event]] = events
        self.path = log

    def zone_at(self, timestamp: datetime) -> str | None:
        # Is it before the 1st zone ?
        if timestamp < self.zones[0][0]:
            return None

        for pair in it.pairwise(self.zones):
            timestamp0, zone0 = pair[0]
            timestamp1, _ = pair[1]
            if timestamp0 >= timestamp and timestamp <= timestamp1:
                # During zone0 and before change to zone1
                return zone0

        # Return last zone if it's not between zones
        return self.zones[-1][1]

    def phase_at(self, timestamp: datetime) -> str | None:
        # Is it before the 1st phase ?
        phases = list(self.phases.items())
        initial_phase = phases[0]
        if timestamp < initial_phase[1]:
            return None

        for pair in it.pairwise(phases):
            phase0, timestamp0 = pair[0]
            _, timestamp1 = pair[1]
            if timestamp0 >= timestamp and timestamp <= timestamp1:
                return phase0

        # Return last phase if it's not between phases
        return phases[-1][0]

    def recording_events(self, recording: RecordingId) -> dict:
        return self.events[recording]

    def areas_from_timestamps(self, timestamps: pd.Series):
        query = timestamps.astype("datetime64[us]").to_numpy()
        # searchsorted returns indices such that if element were to be
        # inserted at those idx, the array would be sorted
        # We actually want the timestamp BEFORE the ones requested to know
        # where we are at the timestamp
        idx = np.searchsorted(self.areas["timestamp"], query, side="left") - 1
        return self.areas["area"][idx]

    def recordings_start(self) -> datetime:
        return self.recordings["timestamp"][0]

    def recording_start(self, recording: int) -> datetime | None:
        if recording in self.recordings["recording_id"]:
            index = np.where(self.recordings["recording_id"] == recording)[0][0]
            return self.recordings["timestamp"][index]
        return None


def parse_timestamp_from_logline(line: str) -> datetime | None:
    # "2026-04-27 16:41:09.623"
    match = re.match(r"(\d+-\d+-\d+\s\d+:\d+:\d+\.\d+):", line)
    if match:
        time = match.group(1)
        date = datetime.fromisoformat(time)
        return date
    return None


def parse_mousename_record_from_logline(line: str):
    # RWD mode example:
    # 2026-04-27 16:41:09.877: photometry control: starting with filename: Sh2Het86SSfiber270426 1
    # PYPHOTOMETRY mode example:
    # 2026-01-23 15:21:43.051: starting photometry record Sh2WT87SS1b 2
    record_re = re.compile(
        r"(?:photometry control: starting with filename:|starting photometry record)"
        r"\s*(?P<mouse_name>\w+)\s+(?P<recording_id>\d+)"
    )
    record_match = record_re.search(line)
    if not record_match:
        return None

    record_number = int(record_match["recording_id"])
    mouse_name = record_match["mouse_name"]
    timestamp = parse_timestamp_from_logline(line)
    if not timestamp:
        logger.warning(f"Couldn't parse timestamp: {line}")

    return mouse_name, record_number


def parse_area_from_logline(line: str):
    # Turret set position to : SOCIAL_BOX
    area = None
    area_re = re.compile(r"Turret set position to :\s*(?P<area>\w+)")
    area_match = area_re.search(line)
    if area_match:
        area = area_match["area"]
    else:
        return None

    return area


if __name__ == "__main__":
    logging.basicConfig(level=logging.DEBUG)

    if False:
        log87 = Path.cwd().joinpath("data/autres_manip/Manip_souris87/fullLog.txt")
        t = datetime.fromisoformat("2026-01-23 15:25:48.812")
        log_reader = FiberLogReader(log87)
        area = log_reader.areas_from_timestamps(pd.Series([t]))

        logger.debug(area)
        logger.debug(log_reader.events["door_open"].__len__())
        logger.debug(log_reader.events["door_open"].__len__())
        logger.debug(log_reader.events["door_open"].keys())
        logger.debug(log_reader.events["door_open"][6])

    # if True:
    if False:
        log87 = Path.cwd().joinpath("data/autres_manip/Manip_souris87/fullLog.txt")
        log83 = Path.cwd().joinpath(
            "data/autres_manip/Manip_souris83/testLog - 2026-04-27Sh2Het83SSFiber.log.txt"
        )
        reader83 = FiberLogReader(log83)
        reader87 = FiberLogReader(log87)
        reader = reader83
        id = reader.recordings["recording_id"][0]
        start = reader.recording_start(id)
        if start:
            phase = reader.phase_at(start)
            breakpoint()

    if True:
        log83 = Path.cwd().joinpath(
            "data/autres_manip/Manip_souris83/testLog - 2026-04-27Sh2Het83SSFiber.log.txt"
        )
        t = datetime(2026, 4, 29, 15, 58, 5, 711000)
        reader = FiberLogReader(log83)
        reader.zone_at(t)
        breakpoint()
