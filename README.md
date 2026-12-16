Local website to view [fiber photometry](https://en.wikipedia.org/wiki/Fiber_photometry)  data interactively

# Usage
Run the server:
```sh
just run
```

In debug mode:
```sh
just debug
```

# Requirements:
- [uv](https://docs.astral.sh/uv/)
- [just](https://github.com/casey/just)


# Doc

- `pages` contains dash pages. `boxplots.py` uses precomputed graphs to display, the dynamic plotting is not implemented. `app.py` is the server entry point.

- `lib` contains everything needed to present the graphs:
  - `recordings` to find and parse events from a `mouse_folder`
  - `fiber_data_format` handles the different modes between `RWD` and `PYPHOTOMETRY`
  - `processing` for `auc` or the channels means
  - `plots` creates the actual `plotly` figures that are passed to the pages

- `PYPHOTOMETRY` naming convention: `mousename___date...` -> `___` to help parsing mousename at start of recording name.

# Dev

To run a `lib` file directly, use:
```bash
# Execute the main of src/lib/processing.py
uv run -m src.lib.processing # Notice the lack of '.py' and no '/' or '\'
```

This way, you can quickly test some specific code without having to start the dash server.
