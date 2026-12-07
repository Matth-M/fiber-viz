import logging
from datetime import timedelta
from pathlib import Path

import dash
from dash import Input, Output, callback, dcc, html
from plotly import graph_objects as go

from src.lib.fiber_data_format import FiberAcquisitionMode
from src.lib.plots import auc_plot
from src.lib.processing import mouse_export_auc_data, timestamp_from_row
from src.lib.recordings import (
    get_recording_events,
    get_recordings_mouse_folder,
    parse_name_number_from_path,
)
from src.utils import DATA_ROOT, get_time

# namespace the ids so 2 elements with same id name in different page wont collide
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
                    id=f"{PAGE_NAME}root_folder",
                    value=str(experiments_root_folder.absolute()),
                ),
                dcc.Dropdown(
                    id=f"{PAGE_NAME}mouse_folder", placeholder="Select a mouse folder"
                ),
                dcc.Button("Export mouse data", id=f"{PAGE_NAME}export_btn"),
                # Used to know if the button was clicked or if it's the other input that trigger the export callback
                dcc.Store(id=f"{PAGE_NAME}last_export_click", data=0),
                dcc.Download(id=f"{PAGE_NAME}export_csv"),
                dcc.Dropdown(
                    id=f"{PAGE_NAME}recording_path",
                    placeholder="Select a recording",
                ),
                dcc.Checklist(
                    id=f"{PAGE_NAME}events",
                ),
            ],
            style={"color": "black"},
        ),
        html.Div(
            [
                dcc.Graph(id=f"{PAGE_NAME}graph"),
                html.Ul(id=f"{PAGE_NAME}auc"),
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
    Output(f"{PAGE_NAME}mouse_folder", "options"),
    Input(f"{PAGE_NAME}root_folder", "value"),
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
    Output(f"{PAGE_NAME}recording_path", "options"),
    Input(f"{PAGE_NAME}mouse_folder", "value"),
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
    Output(f"{PAGE_NAME}export_csv", "data"),
    Output(f"{PAGE_NAME}last_export_click", "data"),
    Input(f"{PAGE_NAME}root_folder", "value"),
    Input(f"{PAGE_NAME}mouse_folder", "value"),
    Input("mode_selection", "value"),
    Input(f"{PAGE_NAME}events", "value"),
    Input(f"{PAGE_NAME}last_export_click", "data"),
    Input(f"{PAGE_NAME}export_btn", "n_clicks"),
    Input("baseline_slider", "value"),
    Input("after_duration_slider", "value"),
    prevent_initial_callback=True,
)
def export_auc_csv(
    root_folder,
    mouse_folder,
    mode,
    events,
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
    Output(f"{PAGE_NAME}events", "options"),
    Input(f"{PAGE_NAME}recording_path", "value"),
    Input("mode_selection", "value"),
)
def update_events(recording_path, mode):
    if recording_path is None:
        return []
    recording_path = Path(recording_path)
    mode = FiberAcquisitionMode(mode)

    name_number_opt = parse_name_number_from_path(recording_path, mode)
    if name_number_opt:
        _, recording_number = name_number_opt
    else:
        return []

    events_df = get_recording_events(recording_path, mode)
    if events_df is None:
        return []
    else:
        return [
            {
                "label": f"{row['Events']}@{timestamp_from_row(row)}s",
                "value": index,
            }
            for index, row in events_df.iterrows()
        ]


@callback(
    Output(f"{PAGE_NAME}graph", "figure"),
    Output(f"{PAGE_NAME}auc", "children"),
    Output("warning", "children"),
    Input(f"{PAGE_NAME}recording_path", "value"),
    Input("mode_selection", "value"),
    Input(f"{PAGE_NAME}events", "value"),
    Input("baseline_slider", "value"),
    Input("after_duration_slider", "value"),
)
def update_boxplot(
    recording,
    mode,
    events,
    baseline_slider,
    after_slider,
):
    if not recording or not events or len(events) == 0:
        return go.Figure(), "", ""
    #TODO
    # Events from previous recording can be sent to new recording, but the index don't match anymore
    # so there's an error
    recording = Path(recording)

    mode = FiberAcquisitionMode(mode)

    # Plot Data
    baseline_slider = timedelta(seconds=float(baseline_slider))
    after_delta = timedelta(seconds=float(after_slider))

    fig, auc_pairs, error_msg = auc_plot(
        recording,
        events,
        mode,
        baseline_slider,
        after_delta,
    )

    if error_msg:
        logger.debug(f"{recording}, {mode}: {error_msg}")
        return go.Figure(), "", f"Error: {error_msg}"

    auc_list = []
    for i, pair in enumerate(auc_pairs):
        auc, (row_before, row_after) = pair
        auc_list.append(
            html.Li(
                f"pair {i}: {row_before['Events']} - {row_after['Events']}: {auc}"
            )
        )
    return (
        fig,
        auc_list,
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
