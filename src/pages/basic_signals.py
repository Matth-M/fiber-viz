import logging
from pathlib import Path

import dash
import numpy as np
import pandas as pd
from dash import Input, Output, callback, dcc, html
from plotly import graph_objects as go

from src.lib.plots import recording_plot
from src.lib.recordings import (
    FiberAcquisitionMode,
    get_recordings_mouse_folder,
    parse_recording,
)
from src.utils import DATA_ROOT

experiments_root_folder = DATA_ROOT.joinpath("autres_manip")


logger = logging.getLogger(__file__)

dash.register_page(__name__, path="/basic_signals")


layout = html.Div(
    [
        html.Div(
            [
                html.P("Experiment root folder:"),
                dcc.Input(
                    id="root_folder",
                    value=str(experiments_root_folder.absolute()),
                ),
                dcc.Dropdown(
                    id="mouse_folders",
                    placeholder="Select a mouse folder",
                ),
                dcc.Dropdown(
                    id="experiment_file",
                    placeholder="select a mouse file",
                ),
            ],
            style={"color": "black"},
        ),
        html.Div(
            [
                dcc.Graph(id="signal_graph"),
                # dcc.Checklist(options=['CH1-410','CH1-470','CH1-410 isofit','deltaf/f'], id='signal_checklist' ),
            ]
        ),
    ],
    style={"padding": "20px"},
)


@callback(
    Output("mouse_folders", "options"),
    Input("root_folder", "value"),
)
def experiment_folders(root_folder):
    if not root_folder:
        return []
    root_folder = Path(root_folder)
    if not root_folder.exists():
        return []
    # Return all mouse folders in root folder
    return [
        {"label": child.name, "value": str(child.absolute())}
        for child in root_folder.iterdir()
        if child.is_dir()
    ]


@callback(
    Output("experiment_file", "options"),
    Input("mouse_folders", "value"),
    Input("mode_selection", "value"),
)
def experiment_file(folder, mode):
    if folder is None:
        return []

    mouse_folder = Path(folder)
    if not mouse_folder.exists():
        return []

    files = [
        {
            "label": f"{recording_info.mousename}_{recording_info.id}",
            "value": str(recording_path.absolute()),
        }
        for recording_path, recording_info in get_recordings_mouse_folder(
            mouse_folder, FiberAcquisitionMode(mode)
        )
    ]
    return files


@callback(
    Output("signal_graph", "figure"),
    Input("experiment_file", "value"),
    Input("mode_selection", "value"),
)
def display_graph_from_csv(csv, mode):

    if csv is None:
        return go.Figure()

    recording = Path(csv)
    if not recording.exists():
        return go.Figure()

    mode = FiberAcquisitionMode(mode)

    df = parse_recording(recording, mode)
    if df is None:
        return go.Figure()
    fig = recording_plot(df, mode)
    return fig
