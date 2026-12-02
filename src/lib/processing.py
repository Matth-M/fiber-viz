import logging
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

from src.lib.constants import DEFAULT_AFTER_DELTA, DEFAULT_BASELINE_DELTA, SAMPLING_PERIOD
from src.lib.fiber_data_format import CHANNELS, FiberAcquisitionMode
from src.lib.FiberLogReader import FiberLogReader
from src.lib.recordings import (
    RecordingId,
    find_log_from_mouse_folder,
    get_recordings_mouse_folder,
    parse_recording,
    validate_recording,
)
from src.lib.types import EventCode
from src.utils import setup_logging

logger = logging.getLogger(__name__)


def mouse_export_auc_data(
    mouse_folder: Path,
    mode: FiberAcquisitionMode,
    baseline_event: EventCode,
    end_event: EventCode,
    baseline_delta=DEFAULT_BASELINE_DELTA,
    after_delta=DEFAULT_AFTER_DELTA,
) -> pd.DataFrame:
    data = {"recording_number": [], "auc_between": [], "auc_after_door_exit": []}
    log_reader = FiberLogReader(find_log_from_mouse_folder(mouse_folder))
    for recording_number, _, recording_path in get_recordings_mouse_folder(
        mouse_folder, mode
    ):
        _, auc_between, auc_after, err_msg = auc_data(
            recording_path,
            mode,
            log_reader,
            baseline_event,
            end_event,
            baseline_delta,
            after_delta,
        )
        if err_msg:
            logger.warning(err_msg)
            continue

        data["recording_number"].append(recording_number)
        data["auc_between"].append(auc_between)
        data["auc_after_door_exit"].append(auc_after)

    return pd.DataFrame(data)


def auc_data(
    recording_path: Path,
    mode: FiberAcquisitionMode,
    log_reader: FiberLogReader,
    baseline_event: EventCode,
    end_event: EventCode,
    baseline_delta=DEFAULT_BASELINE_DELTA,
    after_delta=DEFAULT_AFTER_DELTA,
    dx=SAMPLING_PERIOD,
):
    _, recording_number, err_msg = validate_recording(
        recording_path,
        log_reader,
        mode,
    )
    if err_msg:
        return None, None, None, err_msg

    # Get recording as DataFrame
    df = parse_recording(recording_path, mode, log_reader)
    if df is None:
        return None, None, None, err_msg

    df["delta_f"] = delta_f(df["CH1-410"], df["CH1-470"])

    # Baseline
    baseline_opt = get_baseline(
        df, recording_number, log_reader, baseline_event, baseline_delta
    )
    if baseline_opt:
        _, baseline_value = baseline_opt
    else:
        err_msg = f"Could not get baseline: {recording_number}, log: {log_reader.path}"
        logger.debug(err_msg)
        return None, None, None, err_msg
    df["delta_f_baseline"] = df["delta_f"] - baseline_value
    df["delta_f_baseline_clipped"] = df["delta_f_baseline"].clip(lower=0)

    # AUC between 2 selected events
    baseline_event_datetime = log_reader.events[recording_number][baseline_event][0]
    end_event_datetime = log_reader.events[recording_number][end_event][0]
    df_between_events = df[
        df["date"].between(baseline_event_datetime, end_event_datetime)
    ]
    auc_between = np.trapezoid(df_between_events["delta_f_baseline_clipped"], dx=dx)
    between_events_duration = (
        end_event_datetime - baseline_event_datetime
    ).total_seconds()
    normalized_auc_between = auc_between / between_events_duration

    # AUC after end event
    df_after = df[
        df["date"].between(end_event_datetime, end_event_datetime + after_delta)
    ]
    auc_after = np.trapezoid(df_after["delta_f_baseline_clipped"], dx=dx)
    after_duration = (
        end_event_datetime - end_event_datetime + after_delta
    ).total_seconds()
    normalized_auc_after = auc_after / after_duration

    return df, auc_between, auc_after, None


def delta_f(ch410, ch470):
    fit_coeffs = np.polyfit(ch410, ch470, 1)
    isofit = np.polyval(fit_coeffs, ch410)
    return ((ch470 - isofit) / isofit) * 100


def get_baseline_date(
    recording_number: RecordingId,
    log_reader: FiberLogReader,
    baseline_event_code: EventCode,
    baseline_delta=DEFAULT_BASELINE_DELTA,
) -> datetime:
    door_open_datetime: datetime = log_reader.events[recording_number][
        baseline_event_code
    ][0]
    return door_open_datetime - baseline_delta


def get_baseline(
    df: pd.DataFrame,
    recording_number: RecordingId,
    log_reader: FiberLogReader,
    baseline_event_code: EventCode,
    baseline_delta=timedelta(seconds=1.0),
) -> tuple[datetime, float] | None:
    # Baseline
    baseline_datetime = get_baseline_date(
        recording_number, log_reader, baseline_event_code, baseline_delta
    )
    if "delta_f" not in df:
        df["delta_f"] = delta_f(df["CH1-410"], df["CH1-470"])

    if not all(df["date"]):
        logger.debug("No date for samples for recordings: {recording_number}")
        return None

    after_baseline_time_df = df[df["date"] >= baseline_datetime]
    if len(after_baseline_time_df) == 0:
        logger.debug(
            f"No samples after baseline: {recording_number} {baseline_datetime.isoformat()}"
        )
        return None

    baseline_value = after_baseline_time_df.iloc[0]["delta_f"]

    return baseline_datetime, baseline_value


def area_under_curve(
    df: pd.DataFrame,
    recording_number: int,
    log_reader: FiberLogReader,
    baseline_event: EventCode,
    end_event: EventCode,
    baseline_delta=DEFAULT_BASELINE_DELTA,
    after_delta=DEFAULT_AFTER_DELTA,
    dx=0.02,  # 1 sample every 0.02 second
):

    df["delta_f"] = delta_f(df["CH1-410"], df["CH1-470"])

    # Baseline
    baseline_opt = get_baseline(
        df, recording_number, log_reader, baseline_event, baseline_delta
    )
    if baseline_opt:
        _, baseline_value = baseline_opt
    else:
        err_msg = f"Could not get baseline: {recording_number}, log: {log_reader.path}"
        logger.debug(err_msg)
        return None, None, None, err_msg
    df["delta_f_baseline"] = df["delta_f"] - baseline_value
    df["delta_f_baseline_clipped"] = df["delta_f_baseline"].clip(lower=0)

    # AUC between 2 selected events
    baseline_event_datetime = log_reader.events[recording_number][baseline_event][0]
    end_event_datetime = log_reader.events[recording_number][end_event][0]
    df_between_events = df[
        df["date"].between(baseline_event_datetime, end_event_datetime)
    ]
    auc_between = np.trapezoid(df_between_events["delta_f_baseline_clipped"], dx=dx)
    between_events_duration = (
        end_event_datetime - baseline_event_datetime
    ).total_seconds()
    normalized_auc_between = auc_between / between_events_duration

    # AUC after end event
    df_after = df[
        df["date"].between(end_event_datetime, end_event_datetime + after_delta)
    ]
    auc_after = np.trapezoid(df_after["delta_f_baseline_clipped"], dx=dx)
    after_duration = (
        end_event_datetime - end_event_datetime + after_delta
    ).total_seconds()
    normalized_auc_after = auc_after / after_duration

    return df, normalized_auc_between, normalized_auc_after, None


def channel_means(
    mouse_folder: Path,
    mode: FiberAcquisitionMode,
    channels=CHANNELS,
):
    """
    Get means of each channel for every recording in mouse_folder
    """
    means = {"recording_number": []} | {channel: [] for channel in channels}

    log_reader = FiberLogReader(find_log_from_mouse_folder(mouse_folder))
    recordings = get_recordings_mouse_folder(mouse_folder, mode)
    for recording_number, _, recording_path in recordings:
        df = parse_recording(recording_path, mode, log_reader)
        if df is None:
            continue
        try:
            for c in channels:
                means[c].append(np.mean(df[c]))
        except Exception as e:
            logger.debug(f"Error computing means for each channel: {e}")
        means["recording_number"].append(recording_number)

    return pd.DataFrame(means)


if __name__ == "__main__":
    setup_logging(debug=True)

    if False:
        log = Path.cwd().joinpath(
            "data/autres_manip/Manip_souris83/testLog - 2026-04-27Sh2Het83SSFiber.log.txt"
        )
        recording_csv = Path.cwd().joinpath(
            "./data/autres_manip/Manip_souris83/Sh2Het86SSfiber270426 9/2026_04_27-16_50_59/Fluorescence.csv"
        )
        recording = 9

        log_reader = FiberLogReader(log)
        df = parse_recording(recording_csv, FiberAcquisitionMode.RWD)
        be, af = area_under_curve(df, log_reader, recording)

    if True:
        mouse_folder = Path.cwd().joinpath("./data/autres_manip/Manip_souris83")
        mouse_folder = Path.cwd().joinpath("./data/autres_manip/Manip_souris87")
        mode = FiberAcquisitionMode.PYPHOTOMETRY
        baseline = 8
        end = 12
        df = mouse_export_auc_data(
            mouse_folder,
            mode,
            baseline,
            end,
        )
        print(df)

    if False:
        mouse_folder = Path.cwd().joinpath("./data/autres_manip/Manip_souris87")
        mode = FiberAcquisitionMode.PYPHOTOMETRY

        mouse_folder = Path.cwd().joinpath("./data/autres_manip/Manip_souris88")
        mode = FiberAcquisitionMode.RWD

        means = channel_means(mouse_folder, mode)
        breakpoint()

    if False:
        recording_csv = Path.cwd().joinpath(
            "./data/autres_manip/Manip_souris83/Sh2Het86SSfiber270426 9/2026_04_27-16_50_59/Fluorescence.csv"
        )
        mode = FiberAcquisitionMode.RWD
        log = Path.cwd().joinpath(
            "data/autres_manip/Manip_souris83/testLog - 2026-04-27Sh2Het83SSFiber.log.txt"
        )
        log_reader = FiberLogReader(log)
        recording_id = 9
        events = log_reader.events[recording_id]
        baseline_event = 8
        end_event = 12
        result = auc_data(
            recording_csv,
            mode,
            log_reader,
            baseline_event,
            end_event,
        )
        print(result)
