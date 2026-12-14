from datetime import timedelta

DEFAULT_BASELINE_DELTA = timedelta(seconds=1.0)
DEFAULT_AFTER_DELTA = timedelta(seconds=25.0)
SAMPLING_PERIOD = 0.02  # 1 sample every 0.02 second


# key is the pattern pyphotometry of column name, value is column wanted
# key is a pattern, not a string match. Some column names are malformed and can have spaces before, after them
column_name_mappping_from_pyphotometry = {
    "Analog1": "CH1-410",
    "Analog2": "CH1-470",
}
