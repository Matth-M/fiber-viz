import logging
from datetime import timedelta
from pathlib import Path

import dash
from dash import Input, Output, callback, dcc, html
from plotly import graph_objects as go

from src.lib.fiber_data_format import FiberAcquisitionMode
from src.lib.FiberLogReader import FiberLogReader
from src.lib.plots import auc_plot
from src.lib.processing import mouse_export_auc_data
from src.lib.recordings import (
    find_log_from_mouse_folder,
    get_recordings_mouse_folder,
    parse_name_number_from_path,
)
from src.utils import DATA_ROOT, get_time

PAGE_NAME = "events_auc"
dash.register_page(__name__, path=f"/{PAGE_NAME}")

logger = logging.getLogger(__name__)

experiments_root_folder = DATA_ROOT.joinpath("autres_manip")

warning = html.P(
    id="warning",
    style={
        "padding": "2em",
        "color": "red",
    },
)

layout = html.Div(
    [
        html.Div(
            [
                html.P("Experiment root folder:"),
                dcc.Input(
                    id=f"{PAGE_NAME}_root_folder",
                    value=str(experiments_root_folder.absolute()),
                ),
                dcc.Dropdown(
                    id=f"{PAGE_NAME}_mouse_folder", placeholder="Select a mouse folder"
                ),
                dcc.Dropdown(
                    id=f"{PAGE_NAME}_recording_path",
                    placeholder="Select a recording",
                ),
                dcc.Dropdown(
                    id=f"{PAGE_NAME}baseline_event",
                    placeholder="select an event",
                ),
                dcc.Dropdown(
                    id=f"{PAGE_NAME}end_event",
                    placeholder="select an event",
                ),
                dcc.Button("Export csv", id="export_btn"),
                # Used to know if the button was clicked or if it's the other input that trigger the export callback
                dcc.Store(id="last_export_click", data=0),
                dcc.Download(id="export_csv"),
            ],
            style={"color": "black"},
        ),
        html.Div(
            [
                dcc.Graph(id=f"{PAGE_NAME}_graph"),
                html.P(id="auc"),
                dcc.Slider(0, 5.0, 0.1, value=1.0, id="baseline_slider"),
                html.Br(),
                dcc.Slider(0, 60, 1, value=25.0, id="after_duration_slider"),
            ]
        ),
        warning,
    ],
    style={"padding": "20px"},
)


@callback(
    Output(f"{PAGE_NAME}_mouse_folder", "options"),
    Input(f"{PAGE_NAME}_root_folder", "value"),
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
    Output(f"{PAGE_NAME}_recording_path", "options"),
    Input(f"{PAGE_NAME}_mouse_folder", "value"),
    Input("mode_selection", "value"),
)
def graph_file(mouse_folder, mode):
    if mouse_folder is None:
        return []

    mouse_folder = Path(mouse_folder)

    files = [
        {
            "label": f"{mouse_name}_{recording_number}",
            "value": str(recording_path.absolute()),
        }
        for recording_number, mouse_name, recording_path in get_recordings_mouse_folder(
            mouse_folder, FiberAcquisitionMode(mode)
        )
    ]
    return files


@callback(
    Output("export_csv", "data"),
    Output("last_export_click", "data"),
    Input(f"{PAGE_NAME}_root_folder", "value"),
    Input(f"{PAGE_NAME}_mouse_folder", "value"),
    Input("mode_selection", "value"),
    Input(f"{PAGE_NAME}baseline_event", "value"),
    Input(f"{PAGE_NAME}end_event", "value"),
    Input("last_export_click", "data"),
    Input("export_btn", "n_clicks"),
    Input("baseline_slider", "value"),
    Input("after_duration_slider", "value"),
    prevent_initial_callback=True,
)
def export_auc_csv(
    root_folder,
    mouse_folder,
    mode,
    baseline_event,
    end_event,
    n_clicks_stored,
    n_clicks,
    baseline,
    after_out_duration,
):
    # Check that button has been clicked
    if (
        not n_clicks
        or n_clicks <= n_clicks_stored
        or not root_folder
        or not mouse_folder
        or not baseline_event
    ):
        return dash.no_update, n_clicks_stored

    # Check that mouse folder exists
    root_folder = Path(root_folder)
    mouse_folder = Path(mouse_folder)
    if not root_folder.exists() or not mouse_folder.exists():
        return dash.no_update, n_clicks_stored

    # Get data from all recordings
    baseline_delta = timedelta(seconds=float(baseline))
    after_out_delta = timedelta(seconds=float(after_out_duration))
    mode = FiberAcquisitionMode(mode)
    df = mouse_export_auc_data(
        mouse_folder,
        mode,
        baseline_event,
        baseline_delta,
        after_out_delta,
    )

    if df.empty:
        return dash.no_update, n_clicks_stored

    return dcc.send_data_frame(
        df.to_csv,
        f"{mouse_folder.stem}_{get_time()}.csv",
        index=False,
    ), n_clicks


@callback(
    Output(f"{PAGE_NAME}baseline_event", "options"),
    Output(f"{PAGE_NAME}end_event", "options"),
    Input(f"{PAGE_NAME}_mouse_folder", "value"),
    Input(f"{PAGE_NAME}_recording_path", "value"),
    Input("mode_selection", "value"),
    Input(f"{PAGE_NAME}baseline_event", "value"),
    Input(f"{PAGE_NAME}end_event", "value"),
)
def update_events(mouse_folder, recording_path, mode, baseline_event, end_event):
    if (
        mouse_folder is None
        or recording_path is None
        or baseline_event is None
        or end_event is None
    ):
        return [""]
    mouse_folder = Path(mouse_folder)
    recording_path = Path(recording_path)
    log_reader = FiberLogReader(find_log_from_mouse_folder(mouse_folder))
    mode = FiberAcquisitionMode(mode)

    name_number_opt = parse_name_number_from_path(recording_path, mode)
    if name_number_opt:
        _, recording_number = name_number_opt
    else:
        return [""]

    events = log_reader.recording_events(recording_number)
    # Sort event by their code
    sorted_events = sorted(
        [
            (event_code, timestamp, event_name)
            for event_code, (timestamp, event_name) in events.items()
        ],
        key=lambda x: x[0],
    )
    event_options = [
        {
            "label": f"[{event_code}]: {event_name}",
            "value": event_code,
        }
        for event_code, _, event_name in sorted_events
    ]
    return event_options, event_options


@callback(
    Output(f"{PAGE_NAME}_graph", "figure"),
    Output("auc", "children"),
    Output("warning", "children"),
    Input(f"{PAGE_NAME}_recording_path", "value"),
    Input(f"{PAGE_NAME}_mouse_folder", "value"),
    Input("mode_selection", "value"),
    Input(f"{PAGE_NAME}baseline_event", "value"),
    Input(f"{PAGE_NAME}end_event", "value"),
    Input("baseline_slider", "value"),
    Input("after_duration_slider", "value"),
)
def update_boxplot(
    recording,
    mouse_folder,
    mode,
    baseline_event,
    end_event,
    baseline_slider,
    after_slider,
):
    if not recording or not mouse_folder or not baseline_event or not end_event:
        return go.Figure(), "", ""
    recording = Path(recording)

    mode = FiberAcquisitionMode(mode)

    # Plot Data
    baseline_slider = timedelta(seconds=float(baseline_slider))
    after_delta = timedelta(seconds=float(after_slider))
    mouse_folder = Path(mouse_folder)

    log_reader = FiberLogReader(find_log_from_mouse_folder(mouse_folder))
    fig, auc_between, auc_after, error_msg = auc_plot(
        recording,
        log_reader,
        baseline_event,
        end_event,
        mode,
        baseline_slider,
        after_delta,
    )

    if error_msg:
        logger.debug(f"{recording}, {mode}: {error_msg}")
        return go.Figure(), "", f"Error: {error_msg}"

    return (
        fig,
        f"auc between events: {auc_between}\tauc after door out: {auc_after}",
        "",
    )


# @callback(
#     Output('signal_graph', 'figure'),
#     Input('dropdown_files','value'),
#     # Input('signal_checklist', "value")

# )

# def display_graph_from_csv(csv):
#     if csv is None:
#         return go.Figure()

#     df = pd.read_csv(csv, skiprows=1)
#     df = df.loc[:, ~df.columns.str.contains('^Unnamed')]
#     del df['Events']

#     X=df.iloc[:,0]
#     Y1=df.iloc[:,1]
#     Y2=df.iloc[:,2]
#     coeff_du_fit=np.polyfit(Y1,Y2,1)
#     isofit = np.polyval(coeff_du_fit, Y1) #pour isofit y1
#     deltaf_f= ((Y2 - isofit)/isofit)*100

#     fig=go.Figure()

#     # if checklist_option == []:
#     #     return fig
#     # if 'CH1-410' in checklist_option:
#     fig.add_trace(go.Scatter(x=X, y=Y1, name="CH1-410", line_color='red'))

#     # if 'CH1-470' in checklist_option:
#     fig.add_trace(go.Scatter(x=X, y=Y2, name='CH1-470', line_color='black'))
#     # if 'CH1-410 isofit' in checklist_option:
#     fig.add_trace(go.Scatter(x=X, y=isofit, name='CH1-410 isofit', line_color='blue'))
#     # if 'deltaf/f' in checklist_option:
#     fig.add_trace(go.Scatter(x=X, y=deltaf_f, name='deltaf/f', line_color='springgreen'))
#     fig.add_annotation(text='Click on the legend to display or remove signals', showarrow=False, xref='paper', yref='paper',x=1, y=1)
#     fig.update_layout(title='Fluorescent signals', xaxis_title='time (ms)', yaxis_title='percentage')
#     return fig
