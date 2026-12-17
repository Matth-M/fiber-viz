import itertools as it
import logging
from datetime import timedelta
from pathlib import Path

import numpy as np
import pandas as pd

from src.lib.constants import (
    DEFAULT_AFTER_DELTA,
    DEFAULT_BASELINE_DELTA,
    SAMPLING_PERIOD,
)
from src.lib.fiber_data_format import CHANNELS, FiberAcquisitionMode
from src.lib.FiberLogReader import FiberLogReader
from src.lib.recordings import (
    get_recording_events,
    get_recordings_mouse_folder,
    get_rows_matching_events,
    parse_recording,
    validate_recording,
)
from src.utils import get_time, setup_logging

logger = logging.getLogger(__name__)


def mouse_export_auc_data(
    mouse_folder: Path,
    mode: FiberAcquisitionMode,
    log_reader: FiberLogReader | None = None,
    baseline_delta=DEFAULT_BASELINE_DELTA,
    after_delta=DEFAULT_AFTER_DELTA,
) -> pd.DataFrame:
    data = {
        "recording_number": [],
        "zone": [],
        "phase": [],
        "event_before": [],
        "event_after": [],
        "auc": [],
        "channel": [],
        "duration(s)": [],
    }
    for recording_path, info in get_recordings_mouse_folder(
        mouse_folder, mode, log_reader
    ):
        events = get_recording_events(recording_path, mode)
        if events is None or len(events) == 0:
            continue
        df, pairs, err_msg = auc_data(
            recording_path,
            mode,
            list(events.index.values),
            baseline_delta,
            after_delta,
        )
        if err_msg:
            logger.debug(err_msg)
            continue

        for channel, channel_pairs in pairs.items():
            for auc, (evt_before, evt_after) in channel_pairs:
                data["recording_number"].append(info.id)
                data["zone"].append(info.zone)
                data["phase"].append(info.phase)
                data["event_before"].append(evt_before["Events"])

                evt_after_name = evt_after["Events"]
                # Last pair is (last_event, last_event+delta), so no event associated with
                # the second element of last pair
                # Check if no event name, pass empty string if nothing
                if pd.isna(evt_after_name):
                    data["event_after"].append("")
                else:
                    data["event_after"].append(evt_after_name)
                data["auc"].append(auc)
                data["channel"].append(channel)
                data["duration(s)"].append(
                    (
                        timestamp_from_row(evt_after) - timestamp_from_row(evt_before)
                    ).total_seconds()
                )

    return pd.DataFrame(data)


def timestamp_from_row(row: pd.Series) -> timedelta:
    return row["TimeStamp"].to_pytimedelta()


def auc_data(
    recording_path: Path,
    mode: FiberAcquisitionMode,
    events_idx: list[int],
    baseline_delta=DEFAULT_BASELINE_DELTA,
    after_delta=DEFAULT_AFTER_DELTA,
    dx=SAMPLING_PERIOD,
    debug=False,
):
    ###############################################################################################
    # Select all events from recording
    # Useful for debugging when events index are not known
    if debug:
        df_index = get_recording_events(recording_path, mode)
        if df_index is not None:
            events_idx = list(df_index.index.values)
        else:
            quit()
    ###############################################################################################

    if len(events_idx) == 0:
        err_msg = "No events selected."
        logger.debug(err_msg)
        return None, None, err_msg

    info, err_msg = validate_recording(recording_path, mode, events_idx)
    if err_msg:
        logger.debug(err_msg)
        return None, None, err_msg
    assert info is not None

    # Get recording as DataFrame
    df = parse_recording(recording_path, mode)
    if df is None:
        err_msg = f"Couldn't parse recording {recording_path}"
        logger.debug(err_msg)
        return None, None, err_msg

    channels = [("470", "CH1-470")]
    if "CH1-560" in df:
        channels.append(("560", "CH1-560"))
    pairs_auc = {channel: [] for channel, _ in channels}
    events_rows = get_rows_matching_events(df, events_idx)

    for channel, channel_column_name in channels:
        df[f"delta_f_{channel}"] = delta_f(df["CH1-410"], df[channel_column_name])
        # Baseline
        # rows are sorted chronologically
        baseline_event_timestamp = timestamp_from_row(events_rows[0])
        baseline_opt = get_baseline(
            df, channel, baseline_event_timestamp, baseline_delta
        )
        if baseline_opt:
            _, baseline_value = baseline_opt
        else:
            err_msg = f"Could not get baseline: {info.id}"
            logger.debug(err_msg)
            return None, None, err_msg
        df[f"delta_f_baseline_{channel}"] = df[f"delta_f_{channel}"] - baseline_value
        df[f"delta_f_baseline_clipped_{channel}"] = df[
            f"delta_f_baseline_{channel}"
        ].clip(lower=0)

        pairs_auc[channel] = []
        # AUC between pairs of elements
        for pair in it.pairwise(events_rows):
            first_event_timestamp = timestamp_from_row(pair[0])
            second_event_timestamp = timestamp_from_row(pair[1])
            df_between_events = df[
                df["TimeStamp"].between(first_event_timestamp, second_event_timestamp)
            ]
            auc_between = np.trapezoid(
                df_between_events[f"delta_f_baseline_clipped_{channel}"], dx=dx
            )
            between_events_duration = (
                second_event_timestamp - first_event_timestamp
            ).total_seconds()
            normalized_auc_between = auc_between / between_events_duration
            pairs_auc[channel].append((normalized_auc_between, pair))

        # AUC after last event + delta
        last_event = events_rows[-1]
        last_event_timestamp = timestamp_from_row(last_event)
        df_after = df[
            df["TimeStamp"].between(
                last_event_timestamp, last_event_timestamp + after_delta
            )
        ]
        auc_after = np.trapezoid(df_after[f"delta_f_baseline_clipped_{channel}"], dx=dx)
        after_duration = (
            last_event_timestamp - timestamp_from_row(df_after.iloc[-1])
        ).total_seconds()
        normalized_auc_after = auc_after / after_duration

        last_event_row = df_after.iloc[0]
        last_event_delta_row = df_after.iloc[-1]
        pairs_auc[channel].append(
            (normalized_auc_after, (last_event_row, last_event_delta_row))
        )
    return df, pairs_auc, None


def isofit(control_channel: pd.Series, channel_to_fit: pd.Series):
    fit_coeffs = np.polyfit(control_channel, channel_to_fit, 1)
    return np.polyval(fit_coeffs, control_channel)


def delta_f(control_channel: pd.Series, fluo_channel: pd.Series):
    fit = isofit(control_channel, fluo_channel)
    return ((fluo_channel - fit) / fit) * 100


def get_baseline(
    df: pd.DataFrame,
    channel: str,
    baseline_event_timestamp: timedelta,
    baseline_delta=timedelta(seconds=1.0),
) -> tuple[timedelta, float] | None:
    # Select first line matching baseline event, get its datetime
    if f"delta_f_{channel}" not in df:
        df[f"delta_f_{channel}"] = delta_f(df["CH1-410"], df[f"CH1-{channel}"])

    baseline_timestamp = baseline_event_timestamp - baseline_delta
    after_baseline_time_df = df[df["TimeStamp"] >= baseline_timestamp]
    if len(after_baseline_time_df) == 0:
        logger.debug(f"No samples after baseline: {baseline_event_timestamp}")
        return None

    baseline_value = after_baseline_time_df.iloc[0][f"delta_f_{channel}"]

    return baseline_timestamp, baseline_value


def channel_means(
    mouse_folder: Path,
    mode: FiberAcquisitionMode,
    channels=CHANNELS,
):
    """
    Get means of each channel for every recording in mouse_folder
    """
    means = {"recording_number": []} | {channel: [] for channel in channels}

    recordings = get_recordings_mouse_folder(mouse_folder, mode)
    for recording_path, info in recordings:
        df = parse_recording(recording_path, mode)
        if df is None:
            continue
        try:
            for c in channels:
                means[c].append(np.mean(df[c]))
        except Exception as e:
            logger.debug(f"Error computing means for each channel: {e}")
        means["recording_number"].append(info.id)

    return pd.DataFrame(means)


if __name__ == "__main__":
    setup_logging(debug=True)
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("--export", action="store_true")
    args = parser.parse_args()

    # if True:
    if False:
        from src.lib.recordings import find_log_from_mouse_folder

        mouse_folder = Path.cwd().joinpath("./data/autres_manip/Manip_souris83")
        mode = FiberAcquisitionMode.RWD
        log_reader = FiberLogReader(find_log_from_mouse_folder(mouse_folder))
        df = mouse_export_auc_data(
            mouse_folder,
            mode,
            log_reader=log_reader,
        )
        if args.export:
            time = get_time()
            df.to_csv(f"export_{mouse_folder.name}_{time}.csv", index=False)

        print(df)
        breakpoint()

    if False:
        mouse_folder = Path.cwd().joinpath("./data/autres_manip/Manip_souris87")
        mode = FiberAcquisitionMode.PYPHOTOMETRY

        mouse_folder = Path.cwd().joinpath("./data/autres_manip/Manip_souris88")
        mode = FiberAcquisitionMode.RWD

        means = channel_means(mouse_folder, mode)
        breakpoint()

    if False:
        mode = FiberAcquisitionMode.RWD
        rec = Path.cwd().joinpath(
            "data/autres_manip/Manip_souris83/Sh2Het86SSfiber270426 3/2026_04_27-16_42_54/Fluorescence.csv"
        )
        mouse_folder = Path.cwd().joinpath("data/autres_manip/Manip_souris83")
        log = Path.cwd().joinpath(
            "data/autres_manip/Manip_souris83/testLog - 2026-04-27Sh2Het83SSFiber.log.txt"
        )
        rec = mouse_folder.joinpath(
            "Sh2Het86SSfiber270426 30/2026_04_27-18_30_00/Fluorescence.csv"
        )

        events = [
            "poke sugar ok*1*0;poke sugar ok*1*1",
            "poke social ok*1*0;poke social ok*1*1",
            "enter in social*1*0;enter in social*1*1",
        ]
        result = auc_data(
            rec,
            mode,
            events,
        )
        breakpoint()

        print(result)

    # if True:
    if False:
        # mouse_folder = Path.cwd().joinpath("data/autres_manip/Manip_souris83")
        # rec = mouse_folder.joinpath(
        #     "Sh2Het86SSfiber270426 81/2026_04_28-00_30_00/Fluorescence.csv"
        # )
        # mode = FiberAcquisitionMode.RWD
        # evts_idx = [46, 477, 1290]

        mouse_folder = Path.cwd().joinpath("data/autres_manip/Manip_souris83")
        rec = mouse_folder.joinpath(
            "Sh2Het86SSfiber270426 64/2026_04_27-23_07_00/Fluorescence.csv"
        )
        evts_idx = [11502, 12825]
        mode = FiberAcquisitionMode.RWD

        df, auc_pairs, err_msg = auc_data(
            rec,
            mode,
            evts_idx,
            debug=True,
        )
        if err_msg:
            print(err_msg)
            quit()
        display = []
        for i, pair in enumerate(auc_pairs):
            auc, (row_before, row_after) = pair
            display.append(
                f"pair {i}: {row_before['Events']} - {row_after['Events']}: {auc}"
            )
        print("\n".join(display))

    if True:
        mouse_folder = Path.cwd().joinpath("data/autres_manip/test_3channels")
        mode = FiberAcquisitionMode.PYPHOTOMETRY
        recordings = get_recordings_mouse_folder(mouse_folder, mode)
        for path, _ in recordings:
            df, pairs, err_msg = auc_data(path, mode, [], debug=True)
            if err_msg:
                continue
    if True:
        mf = Path.cwd().joinpath("data/autres_manip/test_3channels")
        mode = FiberAcquisitionMode.PYPHOTOMETRY
        df = mouse_export_auc_data(mf, mode)
        breakpoint()
