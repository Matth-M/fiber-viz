from datetime import timedelta

DEFAULT_BASELINE_DELTA = timedelta(seconds=1.0)
DEFAULT_AFTER_DELTA = timedelta(seconds=25.0)
SAMPLING_PERIOD = 0.02  # 1 sample every 0.02 second


# Map pyphotometry recordings' names to the actual channel used
column_name_mappping_from_pyphotometry = {
    2: {
        "Analog1": "CH1-410",
        "Analog2": "CH1-470",
    },
    3: {
        "Analog1": "CH1-410",
        "Analog2": "CH1-470",
        "Analog3": "CH1-470",
    }
}
