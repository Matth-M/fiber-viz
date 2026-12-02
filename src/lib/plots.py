import logging
from pathlib import Path

import plotly.express as px
from plotly import graph_objects as go

from src.lib.constants import DEFAULT_AFTER_DELTA, DEFAULT_BASELINE_DELTA
from src.lib.fiber_data_format import CHANNELS, FiberAcquisitionMode
from src.lib.FiberLogReader import FiberLogReader
from src.lib.processing import auc_data, channel_means, get_baseline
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
    baseline_event: EventCode,
    end_event: EventCode,
    mode: FiberAcquisitionMode,
    baseline_delta=DEFAULT_BASELINE_DELTA,
    after_delta=DEFAULT_AFTER_DELTA,
):
    _, recording_number, err_msg = validate_recording(recording_path, log_reader, mode)
    if err_msg:
        logger.debug(err_msg)
        return None, None, None, err_msg

    df, auc_between, auc_after, err_msg = auc_data(
        recording_path,
        mode,
        log_reader,
        baseline_event,
        end_event,
        baseline_delta,
        after_delta,
    )
    if err_msg:
        logger.debug(err_msg)
        return None, None, None, err_msg

    fig = go.Figure()
    time_series_s = df["TimeStamp"].dt.total_seconds()
    fig.add_trace(go.Scatter(x=time_series_s, y=df["delta_f"], name="Delta f"))

    # Baseline horizontal line
    baseline_opt = get_baseline(
        df, recording_number, log_reader, baseline_event, baseline_delta
    )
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
    baseline_event_datetime = log_reader.events[recording_number][baseline_event][0]
    door_open_x = (baseline_event_datetime - recording_start).total_seconds()
    fig.add_vline(
        x=door_open_x,
        line_width=3,
        line_dash="dash",
        line_color="green",
        annotation_text="door_open",
    )

    # End event
    end_event_datetime = log_reader.events[recording_number][end_event][0]
    end_event_x = (end_event_datetime - recording_start).total_seconds()
    fig.add_vline(
        x=end_event_x,
        line_width=3,
        line_dash="dash",
        line_color="red",
        annotation_text="animal_out",
    )

    # After out end
    after_end_event_x = (
        end_event_datetime + after_delta - recording_start
    ).total_seconds()
    fig.add_vline(
        x=after_end_event_x,
        line_width=3,
        line_dash="dash",
        line_color="brown",
        annotation_text=f"animal_out + {after_delta.total_seconds()}s",
    )

    fig.update_layout(
        title="Area under curve Delta f",
        xaxis_title="Time (s)",
        yaxis_title="Deltaf",
    )
    return fig, auc_between, auc_after, None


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
        baseline_event = 8
        end_event = 12
        fig, auc_between, auc_after, err_msg = auc_plot(
            recording,
            log_reader,
            baseline_event,
            end_event,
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
