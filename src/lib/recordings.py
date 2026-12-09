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
from src.lib.types import RecordingId, RecordingInfo
from src.utils import setup_logging

logger = logging.getLogger(__name__)


def validate_recording(
    recording: Path, mode: FiberAcquisitionMode, events_idx: list[int]
) -> tuple[RecordingInfo | None, str | None]:
    # Validate recording
    info = parse_recording_info_from_path(recording, mode)
    if not info:
        error_message = f"Could not parse recording number: {recording}"
        logger.debug(error_message)
        return None, error_message
    parsed_events = get_recording_events(recording, mode)
    if parsed_events is None:
        error_message = f"Recording has no parsed events: {recording}"
        logger.debug(error_message)
        return None, error_message

    if not any(parsed_events.index.isin(events_idx)):
        error_message = f"No events requested found in parsed events for this recording: {recording} {events_idx}"
        logger.debug(error_message)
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
    mousename = None
    recording_id = None
    zone = None
    phase = None
    recording_time = None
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
            logger.debug("PYPHOTOMETRY")
            recording_name = path.stem
            match = re.match(
                r"(?P<mousename>\w+)_[\d_]+\s*(?P<zone>\w+)\s*(?P<phase>[\w\.]+)\s*(?P<recording_id>\d+)_(?P<recording_device_id>\d+)-(?P<recording_time>\d{4}-\d\d-\d\d-\d+)",
                recording_name,
            )
            if match:
                mdict = match.groupdict()
                mousename = mdict["mousename"]
                recording_id = int(mdict["recording_id"])
                zone = mdict["zone"]
                phase = mdict["phase"]
                # 2026-10-26-170000
                recording_time = datetime.strptime(
                    mdict["recording_time"], "%Y-%m-%d-%H%M%S"
                )
            else:
                return None
    return RecordingInfo(recording_id, mousename, zone, phase, recording_time)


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
        if info:
            recordings.append((f, info))
        else:
            # Malformed filename, e.g. with recording_number == '10kk'
            # is it 10, 100, 1000 ? Skip it
            logger.debug(f"unexpected filename format: {f}")
            continue
    # Sort by recording number
    return sorted(recordings, key=lambda x: x[1].id)


def parse_samples_from_recordings(
    recordings: list[tuple[RecordingId, str, Path]],
    log_reader: FiberLogReader,
) -> pd.DataFrame:
    """
    Aggregate all samples froma all recordings into a single DataFrame. Use the
    log file to get the area

    """

    dfs = []
    latest_timestamp = 0
    for record_number, _, record_path in recordings:
        record_df = pd.read_csv(record_path, skiprows=1)
        record_df = record_df.loc[:, ~record_df.columns.str.contains("^Unnamed")]
        if "Events" in record_df.columns:
            del record_df["Events"]

        record_df["TimeStamp"] += latest_timestamp
        record_df["record_number"] = record_number
        # Each recording start their timestamp at 0, offset each recording
        # TODO: recording are not consecutive, should use the log to know the actual recording
        # start instead
        latest_timestamp = max(record_df["TimeStamp"])
        dfs.append(record_df)

    df = pd.concat(dfs)
    start = log_reader.recordings_start()  # Timestamp of the start of the 1st recording
    actual_timestamps = start + pd.to_timedelta(df["TimeStamp"], unit="ms")
    df["area"] = log_reader.areas_from_timestamps(actual_timestamps)
    return df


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

    if True:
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
