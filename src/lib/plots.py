import logging
from pathlib import Path

import plotly.express as px
from plotly import graph_objects as go

from src.lib.constants import DEFAULT_AFTER_DELTA, DEFAULT_BASELINE_DELTA
from src.lib.fiber_data_format import CHANNELS, FiberAcquisitionMode
from src.lib.FiberLogReader import FiberLogReader
from src.lib.processing import auc_data, channel_means, datetime_from_row, get_baseline
from src.lib.recordings import (
    find_log_from_mouse_folder,
    validate_recording,
)
from src.lib.types import EventCode
from src.utils import setup_logging

logger = logging.getLogger(__name__)


def auc_plot(
    recording_path: Path,
    log_reader: FiberLogReader,
    events: list[str],
    mode: FiberAcquisitionMode,
    baseline_delta=DEFAULT_BASELINE_DELTA,
    after_delta=DEFAULT_AFTER_DELTA,
):
    _, recording_number, err_msg = validate_recording(recording_path, log_reader, mode)
    if err_msg:
        logger.debug(err_msg)
        return None, None, None, err_msg

    df, auc_pairs, err_msg = auc_data(
        recording_path,
        mode,
        log_reader,
        events,
        baseline_delta,
        after_delta,
    )
    if err_msg:
        logger.debug(err_msg)
        return None, None, None, err_msg

    fig = go.Figure()
    time_series_s = df["TimeStamp"].dt.total_seconds()
    fig.add_trace(go.Scatter(x=time_series_s, y=df["delta_f"], name="Delta f"))

    events_rows = [row for _, row in df[df["Events"].isin(events)].iterrows()]

    # Baseline horizontal line
    baseline_event = events_rows[0]
    baseline_event_datetime = datetime_from_row(baseline_event)
    baseline_opt = get_baseline(df, baseline_event_datetime, baseline_delta)
    if baseline_opt:
        baseline_time, baseline = baseline_opt
    else:
        err_msg = f"Could not get baseline for recording {recording_number}."
        logger.debug(err_msg)
        return None, None, None, err_msg

    # Check if date is present in the dataframe
    if not all(df["date"]):
        err_msg = f"No timestamps for samples for recording {recording_number}."
        logger.debug(err_msg)
        return None, None, None, err_msg

    time_baseline_s = df[df["date"] >= baseline_time]["TimeStamp"].dt.total_seconds()
    baseline_y = [baseline] * (len(time_baseline_s))
    fig.add_trace(
        go.Scatter(
            x=time_baseline_s,
            y=baseline_y,
            line={"dash": "dash", "color": "grey"},
            name="baseline",
        )
    )

    recording_start = log_reader.recording_start(recording_number)
    # Check if date is present in the dataframe
    if recording_start is None:
        err_msg = f"Could not find recording start for {recording_number}."
        logger.debug(err_msg)
        return None, None, None, err_msg

    # Baseline event
    baseline_event_x = (baseline_event_datetime - recording_start).total_seconds()
    fig.add_vline(
        x=baseline_event_x,
        line_width=3,
        line_dash="dash",
        line_color="green",
        annotation_text=baseline_event["Events"],
    )

    # Add vline for each intermediate events
    for row in events_rows[1:]:
        event_datetime = datetime_from_row(row)
        event_name = row["Events"]
        end_event_x = (event_datetime - recording_start).total_seconds()
        fig.add_vline(
            x=end_event_x,
            line_width=3,
            line_dash="dash",
            line_color="red",
            annotation_text=event_name,
        )

    # After out end
    end_event_row = events_rows[-1]
    end_event_datetime = datetime_from_row(end_event_row)
    after_end_event_x = (
        end_event_datetime + after_delta - recording_start
    ).total_seconds()
    fig.add_vline(
        x=after_end_event_x,
        line_width=3,
        line_dash="dash",
        line_color="brown",
        annotation_text=f"{end_event_row['Events']} + {after_delta.total_seconds()}s",
    )

    fig.update_layout(
        title="Area under curve Delta f",
        xaxis_title="Time (s)",
        yaxis_title="Deltaf",
    )
    return fig, auc_pairs, None


def photobleaching_plot(mouse_folder: Path, mode: FiberAcquisitionMode) -> go.Figure:
    means = channel_means(mouse_folder, mode)
    # Transform to wide format:
    # from
    # recording | channel1 | channel2 | ... |
    # to
    # recording | channel | mean
    long = means.melt(
        id_vars="recording_number",
        value_vars=CHANNELS,
        var_name="channel",
        value_name="mean",
    )
    fig = px.scatter(
        long,
        x="recording_number",
        y="mean",
        color="channel",
        trendline="ols",
    )
    return fig


if __name__ == "__main__":
    setup_logging(debug=True)

    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("--show", "-s", action="store_true")
    args = parser.parse_args()

    if True:
        mouse_folder = Path.cwd().joinpath("data/autres_manip/Manip_souris83")

        recording1 = mouse_folder.joinpath(
            "Sh2Het86SSfiber270426 1/2026_04_27-16_41_10/Fluorescence.csv"
        )
        recording209 = mouse_folder.joinpath(
            "Sh2Het86SSfiber270426 209/2026_04_29-03_00_00/Fluorescence.csv"
        )

        recording167 = mouse_folder.joinpath(
            "Sh2Het86SSfiber270426 167/2026_04_28-19_00_00/Fluorescence.csv"
        )

        recording = Path.cwd().joinpath(
            "data/autres_manip/Manip_souris88/Sh2wt88SSfiber040526 94/2026_05_05-07_22_38/Fluorescence.csv"
        )

        mode = FiberAcquisitionMode.RWD

        log = find_log_from_mouse_folder(mouse_folder)
        log_reader = FiberLogReader(log)
        events = ["enter in sugar*1*0;enter in sugar*1*1"]
        fig, auc_pairs, err_msg = auc_plot(
            recording,
            log_reader,
            events,
            mode,
        )

        if args.show:
            if fig:
                fig.show()
            else:
                logger.debug(err_msg)

    if False:
        mouse_folder = Path.cwd().joinpath("data/autres_manip/Manip_souris83")
        mode = FiberAcquisitionMode.RWD

        fig = photobleaching_plot(mouse_folder, mode)
        fig.show()
