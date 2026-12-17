import logging
from pathlib import Path

import pandas as pd
import plotly.express as px
import scipy.signal as signal
from plotly import graph_objects as go
from scipy.ndimage import gaussian_filter1d

from src.lib.constants import DEFAULT_AFTER_DELTA, DEFAULT_BASELINE_DELTA
from src.lib.fiber_data_format import CHANNELS, FiberAcquisitionMode
from src.lib.processing import (
    auc_data,
    channel_means,
    delta_f,
    get_baseline,
    isofit,
    timestamp_from_row,
)
from src.lib.recordings import (
    get_rows_matching_events,
    validate_recording,
)
from src.utils import setup_logging

logger = logging.getLogger(__name__)


def auc_plot(
    recording_path: Path,
    events_idx: list[int],
    mode: FiberAcquisitionMode,
    baseline_delta=DEFAULT_BASELINE_DELTA,
    after_delta=DEFAULT_AFTER_DELTA,
    debug=False,
):
    ###############################################################################################
    # Select all events from recording
    # Useful for debugging when events index are not known
    if debug:
        from src.lib.recordings import get_recording_events

        df_index = get_recording_events(recording_path, mode)
        if df_index is not None:
            events_idx = list(df_index.index.values)
        else:
            quit()
    ###############################################################################################

    info, err_msg = validate_recording(recording_path, mode, events_idx)
    if err_msg:
        logger.debug(err_msg)
        return None, None, err_msg
    assert info is not None

    df, auc_pairs, err_msg = auc_data(
        recording_path,
        mode,
        events_idx,
        baseline_delta,
        after_delta,
    )
    if err_msg:
        logger.debug(err_msg)
        return None, None, err_msg

    events_rows = get_rows_matching_events(df, events_idx)
    baseline_event = events_rows[0]
    baseline_event_timestamp = timestamp_from_row(baseline_event)
    fig = go.Figure()
    time_series_s = df["TimeStamp"].dt.total_seconds()
    channels = [("470", "CH1-470", "lightgreen", "grey")]
    if "CH1-560" in df:
        channels.append(("560", "CH1-560", "red", "lightgrey"))

    # Print delta_f for each channel
    for channel, channel_column_name, deltaf_color, baseline_dash_color in channels:
        fig.add_trace(
            go.Scatter(
                x=time_series_s,
                y=df[f"delta_f_{channel}"],
                name=f"Delta f {channel}",
                line_color=deltaf_color,
            )
        )
        # Baseline horizontal line
        baseline_opt = get_baseline(
            df, channel, baseline_event_timestamp, baseline_delta
        )
        if baseline_opt:
            baseline_timestamp, baseline = baseline_opt
        else:
            err_msg = f"Could not get baseline for recording {info.id}."
            logger.debug(err_msg)
            return None, None, err_msg

        time_baseline_s = df[df["TimeStamp"] >= baseline_timestamp][
            "TimeStamp"
        ].dt.total_seconds()
        baseline_y = [baseline] * (len(time_baseline_s))
        fig.add_trace(
            go.Scatter(
                x=time_baseline_s,
                y=baseline_y,
                line={"dash": "dash", "color": baseline_dash_color},
                name=f"baseline_{channel}",
            )
        )

    text_angle = 30
    line_width = 3
    annotation_position = "top right"

    # Baseline event
    baseline_event_x = baseline_event_timestamp.total_seconds()
    fig.add_vline(
        x=baseline_event_x,
        line_width=line_width,
        annotation_textangle=text_angle,
        annotation_position=annotation_position,
        line_dash="dash",
        line_color="green",
        annotation_text=baseline_event["Events"],
    )

    # Add vline for each intermediate events
    for row in events_rows[1:]:
        event_datetime = timestamp_from_row(row)
        event_name = row["Events"]
        if event_name is None or pd.isna(event_name):
            event_name = ""
        end_event_x = event_datetime.total_seconds()
        fig.add_vline(
            x=end_event_x,
            line_width=line_width,
            annotation_textangle=text_angle,
            annotation_position=annotation_position,
            line_dash="dash",
            line_color="red",
            annotation_text=event_name,
        )

    # After out end
    end_event_row = events_rows[-1]
    end_event_timestamp = timestamp_from_row(end_event_row)
    df_after = df[
        df["TimeStamp"].between(end_event_timestamp, end_event_timestamp + after_delta)
    ]

    after_end_event_timestamp = timestamp_from_row(df_after.iloc[-1])
    after_end_event_x = after_end_event_timestamp.total_seconds()
    fig.add_vline(
        x=after_end_event_x,
        line_width=line_width,
        annotation_textangle=text_angle,
        annotation_position=annotation_position,
        line_dash="dash",
        line_color="brown",
        annotation_text=f"{end_event_row['Events']} + {(after_end_event_timestamp - end_event_timestamp).total_seconds()}s",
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


def recording_plot(df: pd.DataFrame, mode: FiberAcquisitionMode) -> go.Figure:
    X = df["TimeStamp"].dt.total_seconds()
    fig = go.Figure()

    # 470nm
    df["isofit-470"] = isofit(df["CH1-410"], df["CH1-470"])
    df["delta_f-470"] = delta_f(df["CH1-410"], df["CH1-470"])
    fig.add_trace(go.Scatter(x=X, y=df["CH1-410"], name="CH1-410", line_color="purple"))
    fig.add_trace(go.Scatter(x=X, y=df["CH1-470"], name="CH1-470", line_color="blue"))
    fig.add_trace(
        go.Scatter(x=X, y=df["isofit-470"], name="CH1-470 isofit", line_color="#fc03a1")
    )
    fig.add_trace(
        go.Scatter(
            x=X, y=df["delta_f-470"], name="deltaf/f 470nm", line_color="lightgreen"
        )
    )

    # 560nm
    if "CH1-560" in df:
        df["isofit-560"] = isofit(df["CH1-410"], df["CH1-560"])
        df["delta_f-560"] = delta_f(df["CH1-410"], df["CH1-560"])
        fig.add_trace(
            go.Scatter(x=X, y=df["CH1-560"], name="CH1-560", line_color="orange")
        )
        fig.add_trace(
            go.Scatter(
                x=X, y=df["isofit-560"], name="CH1-560 isofit", line_color="#ed6baa"
            )
        )
        fig.add_trace(
            go.Scatter(
                x=X, y=df["delta_f-560"], name="deltaf/f 560nm", line_color="red"
            )
        )

    fig.update_layout(
        title="Fluorescent signals", xaxis_title="time (s)", yaxis_title="percentage"
    )
    return fig


def smoothing_fig(
    df: pd.DataFrame,
    sigma,
    find_peaks=False,
    rel_height=None,
    distance=None,
    prominence=None,
    width=None,
    peakutils=False,
    thres=None,
    min_dist=None,
) -> go.Figure:

    X = df["TimeStamp"].dt.total_seconds()

    data_channels = [("470", "CH1-470", "lightgreen", "black")]
    if "CH1-560" in df:
        data_channels.append(("560", "CH1-560", "red", "gray"))
    fig = go.Figure()
    for channel, channel_column_name, deltaf_color, smoothed_color in data_channels:
        deltaf = delta_f(df["CH1-410"], df[channel_column_name])
        smoothed = gaussian_filter1d(deltaf, sigma=sigma)
        fig.add_trace(
            go.Scatter(
                x=X,
                y=deltaf,
                name=f"deltaf/f {channel}nm",
                line_color=deltaf_color,
                mode="lines",
                line=dict(width=3),
            )
        )
        fig.add_trace(
            go.Scatter(
                x=X,
                y=smoothed,
                name=f"smoothed deltaf/f {channel}nm",
                line_color=smoothed_color,
            )
        )
        fig.update_layout(
            title="Smoothed signals",
            xaxis_title="time (ms)",
        )

        # Only add peaks when requested
        if find_peaks:
            T, _ = signal.find_peaks(
                smoothed, distance=distance, prominence=prominence, width=width
            )
            peaks_X = X.iloc[T]
            peaks_Y = smoothed[T]
            numberofpeaks = len(T)
            fig.add_trace(
                go.Scatter(
                    x=peaks_X,
                    y=peaks_Y,
                    mode="markers",
                    name=f"{channel}nm Peaks : {numberofpeaks}",
                    marker=dict(size=4, color="yellow"),
                )
            )
            fig.update_layout(
                title="Find_peaks algorithm",
                xaxis_title="time (ms)",
            )

        if peakutils:
            import peakutils

            T = peakutils.indexes(smoothed, thres=0.3, min_dist=20, thres_abs=False)
            peaks_X = X.iloc[T]
            peaks_Y = smoothed[T]
            numberofpeaks = len(T)
            fig.add_trace(
                go.Scatter(
                    x=peaks_X,
                    y=peaks_Y,
                    mode="markers",
                    name=f"{channel}nm Peaks : {numberofpeaks}",
                    marker=dict(size=4, color="yellow"),
                )
            )
            fig.update_layout(
                title="PeakUtils algorithm",
                xaxis_title="time (ms)",
            )
    return fig


if __name__ == "__main__":
    setup_logging(debug=True)

    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("--show", "-s", action="store_true")
    args = parser.parse_args()

    if False:
        from src.lib.recordings import get_recording_events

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
        events = ["enter in sugar*1*0;enter in sugar*1*1"]

        mouse_folder = Path.cwd().joinpath("data/autres_manip/Manip_souris83")
        recording = mouse_folder.joinpath(
            "Sh2Het86SSfiber270426 59/2026_04_27-22_30_00/Fluorescence.csv"
        )
        mode = FiberAcquisitionMode.RWD

        events_idx = get_recording_events(recording, mode)
        fig, auc_pairs, err_msg = auc_plot(
            recording,
            list(events_idx.index.values),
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

    # Test 3 channels
    if False:
        recording = Path(
            "C:/Users/Matthieu/Documents/mmatsima/fiber/claire/Claire/portfolio/data/autres_manip/test_3channels/SSFibermaleSh2Het78_GCaMP8m+rDa3m_14_12_26 housing Phase.PHASE1 15_0-2026-12-14-181544.csv"
        )
        recording = Path(
            "C:/Users/Matthieu/Documents/mmatsima/fiber/claire/Claire/portfolio/data/autres_manip/test_3channels/SSFibermaleSh2Het78_GCaMP8m+rDa3m_14_12_26 social Phase.PHASE1 5_0-2026-12-14-175728.csv"
        )
        recording = Path(
            "C:/Users/Matthieu/Documents/mmatsima/fiber/claire/Claire/portfolio/data/autres_manip/Sh2KO28_26_10_26/SSFibermaleSh2KO28_26_10_26 housing Phase.PHASE2 70_0-2026-10-26-190000.csv"
        )
        recording = Path(
            "C:/Users/Matthieu/Documents/mmatsima/fiber/claire/Claire/portfolio/data/autres_manip/test_3channels/SSFibermaleSh2Het78_GCaMP8m+rDa3m_14_12_26 sugar Phase.PHASE1 1_0-2026-12-14-175155.csv"
        )
        mode = FiberAcquisitionMode.PYPHOTOMETRY
        fig = recording_plot(recording, mode)
        fig.show()

    # Test 3 channels AUC
    if True:
        from src.lib.recordings import get_recordings_mouse_folder

        recording = Path(
            "C:/Users/Matthieu/Documents/mmatsima/fiber/claire/Claire/portfolio/data/autres_manip/test_3channels/SSFibermaleSh2Het78_GCaMP8m+rDa3m_14_12_26 housing Phase.PHASE1 15_0-2026-12-14-181544.csv"
        )
        recording = Path(
            "C:/Users/Matthieu/Documents/mmatsima/fiber/claire/Claire/portfolio/data/autres_manip/test_3channels/SSFibermaleSh2Het78_GCaMP8m+rDa3m_14_12_26 social Phase.PHASE1 5_0-2026-12-14-175728.csv"
        )
        recording = Path(
            "C:/Users/Matthieu/Documents/mmatsima/fiber/claire/Claire/portfolio/data/autres_manip/Sh2KO28_26_10_26/SSFibermaleSh2KO28_26_10_26 housing Phase.PHASE2 70_0-2026-10-26-190000.csv"
        )
        recording = Path(
            "C:/Users/Matthieu/Documents/mmatsima/fiber/claire/Claire/portfolio/data/autres_manip/test_3channels/SSFibermaleSh2Het78_GCaMP8m+rDa3m_14_12_26 sugar Phase.PHASE1 1_0-2026-12-14-175155.csv"
        )
        mf = Path.cwd().joinpath("data/autres_manip/test_3channels")
        mode = FiberAcquisitionMode.PYPHOTOMETRY
        recordings = get_recordings_mouse_folder(mf, mode)
        for path, _ in recordings:
            fig, pairs, err_msg = auc_plot(path, [], mode, debug=True)
            if err_msg:
                continue
            breakpoint()
