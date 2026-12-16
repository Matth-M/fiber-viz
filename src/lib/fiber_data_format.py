import argparse
import io
import logging
import re
import tomllib
from datetime import datetime, timedelta
from enum import Enum
from pathlib import Path

import numpy as np
import pandas as pd

from src.lib.constants import column_name_mappping_from_pyphotometry

logger = logging.getLogger(__name__)

SAMPLE_RATE = 100
SCALE_ANALOG_VALUE = 1 / 100

CHANNELS = ["CH1-410", "CH1-470"]
PYPHOTOMETRY_CHANNEL_NAME_FILE = "pyphotometry_channel_names.toml"


class FiberAcquisitionMode(Enum):
    PYPHOTOMETRY = "PYPHOTOMETRY"
    RWD = "RWD"


def parse_rwd_csv(filepath: Path) -> pd.DataFrame:
    df = pd.read_csv(
        filepath,
        skiprows=1,
        index_col=False,
    )
    df = df.loc[:, ~df.columns.str.contains("^Unnamed")]
    return df


def parse_pyphotometry_csv(
    filepath: Path,
    sample_rate=SAMPLE_RATE,
    scale=SCALE_ANALOG_VALUE,
) -> pd.DataFrame:
    with filepath.open("r") as f:
        raw_content = f.readlines()
        # 1st line is json metadata
        # this data is malformed, don't read it
        content = raw_content[1:]

    # Remove timestamp and events lines in the csv
    # Use the first timestamp line to get the start of recording
    # Store events with the timestamps, then re add a column events
    # with events inserted at the right time from their absolute timestamp
    # and the start timestamp
    cleaned_content: list[str] = []
    events = []
    first_timestamp_read = False
    start = None
    for line in content:
        if line.startswith("timestamp") and not first_timestamp_read:
            first_timestamp_read = True
            start_str = line.strip().split(",")[-1]
            start = datetime.fromisoformat(start_str)

        if line.startswith("ExternalEvent"):
            # event line example:
            # ExternalEvent,poke sugar ok,2026-10-26 17:32:33.997770
            _, event, timestamp = line.strip().split(",")
            evt_timestamp = datetime.fromisoformat(timestamp)
            events.append((event, evt_timestamp))

        if not line.startswith(("timestamp", "ExternalEvent")):
            cleaned_content.append(line.strip())

    # Pyphotomtry adds a column with sample index
    cleaned_content[0] = cleaned_content[0] + ",sample_index"
    df = pd.read_csv(
        io.StringIO("\n".join(cleaned_content)),
        index_col=False,  # There is no index column in the csv file
        dtype=np.float64,
    )
    df = df.loc[:, ~df.columns.str.contains("^Unnamed|Digital")]
    df = df.astype({"sample_index": "int64"})

    # Rename AnalogX columns to meaningful channel names with their wavelength
    channel_count = len(df.columns[df.columns.str.contains("Analog")])
    with Path.cwd().joinpath(PYPHOTOMETRY_CHANNEL_NAME_FILE).open("rb") as f:
        mapping = tomllib.load(f)

    rename_dict = {}
    for pattern, expected in mapping[str(channel_count)].items():
        cols_matching = df.columns[df.columns.str.contains(pattern)]
        if len(cols_matching) == 1:
            rename_dict[cols_matching[0]] = expected
            continue
        if len(cols_matching) > 1:
            logger.warning(
                f"More than 1 column matching {pattern} in {df.columns} ({recording})"
            )
    df = df.rename(columns=rename_dict)

    # Construct TimeStamp column
    # Channels are sampled sequentially, each row data corresponds to a full round of sample of
    # every channels. So 'row period' is sample_period * channel_count
    channels = len(df.columns)
    sample_period = 1 / sample_rate
    row_period = sample_period * channels
    df["TimeStamp"] = df.index * timedelta(microseconds=row_period * 10e6)

    # Add events column
    event_column = [None] * len(df)
    sample_rate_us = sample_rate / 10e6
    for text, timestamp in events:
        delta_us = (timestamp - start).microseconds
        event_idx = round(delta_us * sample_rate_us)
        event_column[event_idx] = text
    df["Events"] = event_column
    for col in df.columns:
        if re.search("Analog", col):
            # RWD software cannot read values too high, scale it down to prevent crash
            df[col] *= scale

    return df


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "directory",
        nargs="?",
        type=Path,
        help="directory containing the input files (CSV)",
    )
    parser.add_argument("--debug", "-d", action="store_true")
    parser.add_argument("--dry-run", "-n", action="store_true")

    args = parser.parse_args()

    loglevel = logging.DEBUG if args.debug else logging.WARNING
    logging.basicConfig(level=loglevel)

    if False:
        mouse_folder = Path.cwd().joinpath("data/autres_manip/Sh2KO28_26_10_26")
        recording = mouse_folder.joinpath(
            "SSFibermaleSh2KO28_26_10_26 sugar Phase.PHASE1 28_0-2026-10-26-162923.csv"
        )
        df = parse_pyphotometry_csv(recording)

    if False:
        recording = Path(
            "C:/Users/Matthieu/Documents/mmatsima/fiber/claire/Claire/portfolio/data/autres_manip/Sh2KO28_26_10_26/SSFibermaleSh2KO28_26_10_26 housing Phase.PHASE2 134_0-2026-10-27-130000.csv"
        )
        df = parse_pyphotometry_csv(recording)
        breakpoint()

    if True:
        # Test 3 channels
        recording = Path(
            "C:/Users/Matthieu/Documents/mmatsima/fiber/claire/Claire/portfolio/data/autres_manip/test_3channels/SSFibermaleSh2Het78_GCaMP8m+rDa3m_14_12_26 housing Phase.PHASE1 15_0-2026-12-14-181544.csv"
        )
        df = parse_pyphotometry_csv(recording)
        breakpoint()
