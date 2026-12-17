from pathlib import Path

import dash
import numpy as np
import pandas as pd
import plotly.graph_objects as go
from dash import Input, Output, callback, dcc, html

from src.lib.fiber_data_format import FiberAcquisitionMode
from src.lib.plots import smoothing_fig
from src.lib.recordings import get_recordings_mouse_folder, parse_recording
from src.utils import DATA_ROOT

dash.register_page(__name__, path="/peaks")


experiments_root_folder = DATA_ROOT.joinpath("autres_manip")

layout = html.Div(
    [
        html.Div(
            [
                html.H3("Effects of smoothing on peak detection"),
                html.Div(
                    [
                        html.P("Experiment root folder:"),
                        dcc.Input(
                            id="root_folder",
                            value=str(experiments_root_folder.absolute()),
                        ),
                        dcc.Dropdown(
                            id="dropdown_folders",
                            placeholder="Select a mouse folder",
                        ),
                        dcc.Dropdown(
                            id="dropdown_files",
                            placeholder="select a mouse file",
                        ),
                    ],
                    style={"color": "black"},
                ),
            ]
        ),
        # No peaks detection
        html.Div(
            [
                dcc.Graph(id="smoothing_graph3"),
                dcc.Slider(1, 30, 1, value=5, id="smoothing_slider3"),
            ]
        ),
        # Find peaks algorithm
        html.Div(
            [
                dcc.Graph(id="smoothing_graph"),
                dcc.Slider(1, 30, 1, value=5, id="smoothing_slider"),
            ],
        ),
        html.Div(
            [
                dcc.Markdown("""Distance"""),
                dcc.Markdown("""Prominence"""),
                dcc.Markdown("""Width"""),
            ],
            style={"display": "flex", "flexDirection": "row", "gap": " 185px"},
        ),
        html.Div(
            [
                dcc.Input(
                    type="number",
                    id="distance",
                    value=10,
                    placeholder="distance",
                    min=10,
                    step=1,
                ),
                dcc.Input(
                    type="number",
                    id="prominence",
                    value=0,
                    placeholder="prominence",
                    min=0,
                    step=0.1,
                ),
                dcc.Input(
                    type="number",
                    id="width",
                    value=1,
                    placeholder="peak width",
                    min=0,
                    step=0.1,
                ),
            ],
            style={"display": "flex", "flexDirection": "row", "gap": "10px"},
        ),
        html.Div(
            [
                dcc.Markdown("""*Please input values manually*  
        Parameters:  
        1)**distance** between peaks (try starting at 50)  
        2)**prominence** (how much a peak stands out)  
        3)**width of peaks** (how wide a peak should be)""")
            ]
        ),
        # peakutils
        html.Div(
            [
                dcc.Graph(id="smoothing_graph2"),
                dcc.Slider(1, 30, 1, value=5, id="smoothing_slider2"),
                html.Div(
                    [
                        dcc.Input(
                            type="number",
                            id="threshold",
                            placeholder="threshold",
                            step=0.01,
                        ),
                        dcc.Input(
                            type="number",
                            id="min_dist",
                            placeholder="min distance",
                            min=0,
                        ),
                    ],
                    style={"display": "flex", "flexDirection": "row", "gap": "10px"},
                ),
            ]
        ),
    ],
    style={"padding": "20px"},
)

# __________________callbacks / methods________________________


@callback(
    Output("dropdown_folders", "options"),
    Input("root_folder", "value"),
)
def experiment_folders(folder_selection):
    root_folder = Path(folder_selection)
    if not root_folder.exists():
        return []
    # Return all mouse folders in root folder
    return [
        {"label": child.name, "value": str(child.absolute())}
        for child in root_folder.iterdir()
        if child.is_dir()
    ]


@callback(
    Output("dropdown_files", "options"),
    Input("dropdown_folders", "value"),
    Input("mode_selection", "value"),
)
def experiment_files(folder_selection, mode):
    if folder_selection is None:
        return []
    mouse_folder = Path(folder_selection)
    mode = FiberAcquisitionMode(mode)
    files = [
        {
            "label": f"{recording_info.mousename}_{recording_info.id}",
            "value": str(recording_path.absolute()),
        }
        for recording_path, recording_info in get_recordings_mouse_folder(
            mouse_folder, mode
        )
    ]
    return files


@callback(
    Output("smoothing_graph", "figure"),
    Output("smoothing_graph2", "figure"),
    Output("smoothing_graph3", "figure"),
    Input("dropdown_files", "value"),
    Input("mode_selection", "value"),
    Input("smoothing_slider", "value"),  # value1
    Input("smoothing_slider2", "value"),  # value2
    Input("smoothing_slider3", "value"),  # value3
    Input("distance", "value"),
    Input("prominence", "value"),
    Input("width", "value"),
    Input("threshold", "value"),
    Input("min_dist", "value"),
)
def display_graph_from_csv(
    csv,
    mode,
    smoothing1,
    smoothing2,
    smoothing3,
    distance,
    prominence,
    width,
    min_dist,
    thres,
):
    if csv is None:
        return go.Figure(), go.Figure(), go.Figure()

    recording = Path(csv)
    if not recording.exists():
        return go.Figure(), go.Figure(), go.Figure()
    mode = FiberAcquisitionMode(mode)

    df = parse_recording(recording, mode)
    if df is None:
        return go.Figure(), go.Figure(), go.Figure()

    fig1 = smoothing_fig(
        df,
        smoothing1,
        find_peaks=True,
        distance=distance,
        prominence=prominence,
        width=width,
    )

    fig2 = smoothing_fig(df, smoothing2, peakutils=True, min_dist=min_dist, thres=thres)

    fig3 = smoothing_fig(df, smoothing3)

    return fig1, fig2, fig3
