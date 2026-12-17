import logging
import re
from datetime import datetime
from pathlib import Path

import pandas as pd

from src.lib.fiber_data_format import (
    FiberAcquisitionMode,
    parse_pyphotometry_csv,
    parse_rwd_csv,
)
from src.lib.FiberLogReader import FiberLogReader
from src.lib.types import RecordingInfo
from src.utils import setup_logging

logger = logging.getLogger(__name__)


def validate_recording(
    recording: Path, mode: FiberAcquisitionMode, events_idx: list[int]
) -> tuple[RecordingInfo | None, str | None]:
    info = parse_recording_info_from_path(recording, mode)
    if not info:
        error_message = f"Could not parse recording number: {recording}"
        return None, error_message
    parsed_events = get_recording_events(recording, mode)
    if parsed_events is None or len(parsed_events) == 0:
        error_message = f"Recording has no parsed events: {recording}"
        return None, error_message

    if not all(parsed_events):
        error_message = f"Selected events are not all valid: {recording} {events_idx}"
        return None, error_message

    if len(set(events_idx) - (set(parsed_events.index))) != 0:
        error_message = f"Some events requested are not present in recording: {recording} {events_idx}"
        return None, error_message

    return info, None


def get_rows_matching_events(df: pd.DataFrame, events_idx: list[int]):
    return [row for _, row in df[df.index.isin(events_idx)].iterrows()]


def get_recording_events(
    recording: Path, mode: FiberAcquisitionMode
) -> pd.DataFrame | None:
    df = parse_recording(recording, mode)
    if df is None:
        return None

    return df[df["Events"].notna()]


def parse_recording(
    filepath: Path,
    mode: FiberAcquisitionMode,
) -> pd.DataFrame | None:
    assert isinstance(mode, FiberAcquisitionMode)
    match mode:
        case FiberAcquisitionMode.PYPHOTOMETRY:
            df = parse_pyphotometry_csv(filepath)
        case FiberAcquisitionMode.RWD:
            df = parse_rwd_csv(filepath)

    df["Events"] = df["Events"].astype("string")
    df["TimeStamp"] = pd.to_timedelta(df["TimeStamp"], unit="ms")
    return df


def parse_recording_info_from_path(
    path: Path,
    mode: FiberAcquisitionMode,
    log_reader: FiberLogReader  # Needed to extract zone/phase in RWD mode
    | None = None,
) -> RecordingInfo | None:
    zone = None
    phase = None
    recording_time = None
    recording_device_id = None
    match mode:
        case FiberAcquisitionMode.RWD:
            recording_name = path.parent.parent.name
            match = re.match(r"(\w+)\s+(\d+)", recording_name)
            if match:
                mousename, recording_id = match.groups()
                recording_id = int(recording_id)
                # 2026_04_20-16_56_57
                recording_time = datetime.strptime(
                    path.parent.name, "%Y_%m_%d-%H_%M_%S"
                )
                if log_reader:
                    phase = log_reader.phase_at(recording_time)
                    zone = log_reader.zone_at(recording_time)
            else:
                return None
        case FiberAcquisitionMode.PYPHOTOMETRY:
            recording_name = path.stem
            # e.g. matches: SSFibermaleSh2KO28_26_10_26 housing Phase.PHASE2 64_0-2026-10-26-180024
            match = re.match(
                r"(?P<mousename>.+)___[\d_]+\s*(?P<zone>\w+)\s*(?P<phase>[\w\.]+)\s*(?P<recording_id>\d+)_(?P<recording_device_id>\d+)-(?P<recording_time>\d{4}-\d\d-\d\d-\d+)",
                recording_name,
            )
            if match:
                mdict = match.groupdict()
                mousename = mdict["mousename"]
                recording_id = int(mdict["recording_id"])
                zone = mdict["zone"]
                phase = mdict["phase"]
                recording_device_id = int(mdict["recording_device_id"])
                # 2026-10-26-170000
                recording_time = datetime.strptime(
                    mdict["recording_time"], "%Y-%m-%d-%H%M%S"
                )

            # Old pyphotometry name, e.g. Sh2WT87SS1 99
            old_match = re.match(r"(\w+)\s+(\d+)", recording_name)
            if old_match:
                mousename, recording_id = old_match.groups()
                recording_id = int(recording_id)
            if not match and not old_match:
                return None
    return RecordingInfo(
        recording_id, mousename, zone, phase, recording_time, recording_device_id
    )


def find_log_from_mouse_folder(mouse_folder: Path):
    log_match = list(mouse_folder.glob("*.txt"))
    if len(log_match) > 1:
        raise ValueError("Too many txt found, expect only 1")
    if len(log_match) == 0:
        raise ValueError("No log found")

    return log_match[0]


def get_recordings_mouse_folder(
    mouse_folder: Path,
    mode: FiberAcquisitionMode,
    log_reader: FiberLogReader | None = None,
) -> list[tuple[Path, RecordingInfo]]:
    recordings = []
    query = None
    match mode:
        case FiberAcquisitionMode.PYPHOTOMETRY:
            # Every recording are in same folder, name gives information on record number and
            # mouse name
            query = "*.csv"
        case FiberAcquisitionMode.RWD:
            # Each recording is in a separate directory, wich contains a timestamp folder,
            # then all the csv. The fiber samples are in Fluorescence.csv
            query = "**/Fluorescence.csv"

    for f in mouse_folder.glob(query):
        info = parse_recording_info_from_path(f, mode, log_reader)
        if (
            mode == FiberAcquisitionMode.PYPHOTOMETRY
            and info
            and info.recording_device_id == 0
        ):  # 3 channels -> interested in recording 0 only
            recordings.append((f, info))
        if mode == FiberAcquisitionMode.RWD and info:
            recordings.append((f, info))
        if not info:
            # Malformed filename, e.g. with recording_number == '10kk'
            # is it 10, 100, 1000 ? Skip it
            logger.warning(f"unexpected filename format: {f}")
            continue
    # Sort by recording number
    return sorted(recordings, key=lambda x: x[1].id)


if __name__ == "__main__":
    setup_logging(debug=True)

    if False:
        pyphotometry_path = Path("data/autres_manip/Manip_souris87/Sh2WT87SS1b 10.csv")
        rwd_path = Path.cwd().joinpath(
            "data/autres_manip/Manip_souris83/Sh2Het86SSfiber270426 1/2026_04_27-16_41_10/Fluorescence.csv"
        )

        print(
            parse_recording_info_from_path(rwd_path, FiberAcquisitionMode.RWD),
            parse_recording_info_from_path(
                pyphotometry_path, FiberAcquisitionMode.PYPHOTOMETRY
            ),
        )

    # if True:
    if False:
        mouse_folder = Path.cwd().joinpath("data/autres_manip/Manip_souris88")
        mode = FiberAcquisitionMode.RWD
        records = get_recordings_mouse_folder(mouse_folder, mode)

        log_reader = FiberLogReader(find_log_from_mouse_folder(mouse_folder))
        df = parse_recording(records[0][2], mode)

    if False:
        mouse_folder = Path.cwd().joinpath("data/autres_manip/Sh2KO28_26_10_26")
        mode = FiberAcquisitionMode.PYPHOTOMETRY
        recording = mouse_folder.joinpath(
            "SSFibermaleSh2KO28_26_10_26 housing Phase.PHASE2 54_0-2026-10-26-165058.csv"
        )

        mouse_folder = Path.cwd().joinpath("data/autres_manip/Manip_souris83")
        recording = mouse_folder.joinpath(
            "Sh2Het86SSfiber270426 1/2026_04_27-16_41_10/Fluorescence.csv"
        )
        mode = FiberAcquisitionMode.RWD
        log = find_log_from_mouse_folder(mouse_folder)
        log_reader = FiberLogReader(log)
        res = parse_recording_info_from_path(recording, mode, log_reader)
        print(res)

    if True:
        mouse_folder = Path.cwd().joinpath("data/autres_manip/test_3channels")
        mode = FiberAcquisitionMode.PYPHOTOMETRY
        r = get_recordings_mouse_folder(mouse_folder, mode)
        breakpoint()
