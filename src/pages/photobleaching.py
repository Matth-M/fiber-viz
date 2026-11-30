import logging
from pathlib import Path

import dash
import numpy as np
import pandas as pd
import plotly.graph_objects as go
import scipy.signal as s
from dash import Input, Output, callback, dcc, html
from scipy.ndimage import gaussian_filter1d

from src.lib.fiber_data_format import FiberAcquisitionMode
from src.lib.plots import photobleaching_plot
from src.utils import DATA_ROOT

PAGE_NAME = "photobleaching"
dash.register_page(__name__, path=f"/{PAGE_NAME}")

experiments_root_folder = DATA_ROOT.joinpath("autres_manip")

logger = logging.getLogger(__name__)

layout = html.Div(
    [
        html.H3("Photobleaching over time"),
        html.H6("Definition"),
        dcc.Markdown(
            "Photobleaching is a phenomenon in which the fluorescence of a fluorophore (a fluorescent molecule or dye) is permanently reduced or eliminated upon prolonged exposure to light. This process occurs due to the photochemical destruction or alteration of the fluorophore molecules, rendering them non-fluorescent. - *Photonics.com*"
        ),
        html.H6("Materials & methods"),
        dcc.Markdown(
            "Neuronal activation causes an influx of calcium into the cell, Ca²⁺ then binds to calmodulin, causing a conformational change in calmodulin M13, which induces an increase in GFP fluorescence. - *Manon Moreau, PhD*"
        ),
        dcc.Markdown("Vizualize it below!"),
        html.Div(
            [
                dcc.Input(
                    id=f"{PAGE_NAME}_root_folder",
                    value=str(experiments_root_folder),
                ),
                dcc.Dropdown(
                    id=f"{PAGE_NAME}_mouse_folder",
                    placeholder="Select a mouse folder",
                ),
            ],
            style={"color": "black"},
        ),
        dcc.Graph(id=f"{PAGE_NAME}_graph"),
        dcc.Markdown(
            """**Traces depicting photobleaching across successive recordings.** The x-axis represents individual csv recordings from a single mouse, arranged in chronological order and therefore reflects the progression of mouse recordings over time. For each csv file, the mean signal amplitude was calculated independently for CH410 and CH470 and plotted on the y-axis. Both channels show an overall decrease in mean signal amplitude throughout the experiment, as indicated by the negative slopes of their linear regressions (cf.legend). The similar negative trends observed in both channels are consistent with progressive photobleaching over the course of the experiment."""
        ),
    ],
    style={"padding": "20px"},
)


@callback(
    Output(f"{PAGE_NAME}_graph", "figure"),
    Input(f"{PAGE_NAME}_mouse_folder", "value"),
    Input("mode_selection", "value"),
)
def update_boxplot(mouse_folder, mode):
    fig = go.Figure()
    if mouse_folder is None:
        return fig

    mouse_folder = Path(mouse_folder)
    if not mouse_folder.exists():
        return fig

    mode = FiberAcquisitionMode(mode)
    fig = photobleaching_plot(mouse_folder, mode)

    return fig


@callback(
    Output(f"{PAGE_NAME}_mouse_folder", "options"),
    Input(f"{PAGE_NAME}_root_folder", "value"),
)
def mouse_folder_options(root_folder):
    if root_folder is None:
        return []
    root = Path(root_folder)
    if not root.exists():
        logger.debug(f"{root} not found")
        return []

    return [
        {"label": child.name, "value": child.absolute().__str__()}
        for child in root.iterdir()
    ]
