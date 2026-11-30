# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

This is a Python package (`moderne-visualizations-misc`) that provides data visualizations for the Moderne platform. The package consists of 50+ Jupyter notebooks that create interactive visualizations for code analysis, dependency management, and codebase insights.

## Development Setup

1. **Package Manager**: This project uses `uv` (not pip or poetry directly)
   ```bash
   # Install dependencies
   uv sync --dev
   
   # Activate virtual environment
   source .venv/bin/activate
   ```

2. **Python Version**: Requires Python 3.11+. The Moderne platform's notebook runtime (`mod-cli-base`) ships CPython 3.14, so 3.14 is the version that must stay green.

## Essential Development Commands

### Code Quality Checks
```bash
# Run all checks (recommended before committing)
poe check-all

# Individual checks
poe format          # Auto-format code with ruff
poe lint            # Lint code with ruff  
poe fix             # Auto-fix linting issues with ruff
poe check-types     # Type checking with mypy
poe check-options   # Validate notebook parameters match spec files
poe check-sentence-casing  # Validate proper naming conventions
poe check-png-filenames    # Validate downloaded PNG names match spec dataTable/name
poe check-sonar-specs      # Validate Sonar specs/notebooks match scripts/generate_sonar_specs.py
```

### From a data table to a visualization

**Start here when you have a data table (CSV) and want to know which visualization renders it, or when adding a visualization for a new data table.**

Every visualization is fed by an OpenRewrite **data table** (identified by a fully-qualified id such as `org.openrewrite.table.CallGraph`). That id is the semantic link between data on disk and a notebook. The mapping lives in two generated, CI-checked CSVs at the repo root — query them with `duckdb`/`sqlite` like any other data table (GitHub also renders them as sortable tables):

- **`catalog.csv`** — one row per visualization: `displayName`, `name`, `notebook`, `spec`, `recipe`, `dataTable` (primary), `sample`, `additionalDataTables` (`param=id` pairs), `description`.
- **`catalog_columns.csv`** — long form, one row per `(dataTable, columnIndex, column)` across every referenced data table (primary and additional). Join it to `catalog.csv` on `dataTable`.

Both are generated from the spec files by `scripts/generate_catalog.py`. **Do not edit them by hand.** After changing any spec, regenerate and commit:

```bash
poe generate-catalog   # rewrites catalog.csv + catalog_columns.csv
poe check-catalog      # CI check: fails if they are stale
```

**Discovery procedure:**

1. **Know the data table id?** Filter `catalog.csv` on `dataTable`. Sample files under `samples/v2/` are named after their data table id, so `samples/v2/<id>.csv` is the ready-to-use input.
2. **Only have a raw CSV?** Match its header against `catalog_columns.csv`, then join to `catalog.csv` to find the notebook. For example, to find visualizations whose data table has both a `wmc` and an `lcom4` column:

   ```bash
   duckdb -c "
     SELECT v.displayName, v.notebook, c.dataTable
     FROM 'catalog_columns.csv' c
     JOIN 'catalog.csv' v ON v.dataTable = c.dataTable
     WHERE c.column IN ('wmc', 'lcom4')
     GROUP BY ALL HAVING count(DISTINCT c.column) = 2;
   "
   ```

3. **Render it** using the papermill flow below, passing the sample (or your own CSV) via `NB_DATA_TABLE`.
4. **No visualization fits?** Author a new one (see "Adding a New Visualization" below); the catalog will pick it up on the next `poe generate-catalog`.

Worked example (data table → rendered HTML):

```bash
# 1. Find the entry, e.g. CallGraph -> call_graph_uml.ipynb (from catalog.csv)
# 2. Run the notebook against the sample named after the data table id
NB_DATA_TABLE="samples/v2/org.openrewrite.table.CallGraph.csv" \
  uv run papermill moderne_visualizations_misc/call_graph_uml.ipynb /tmp/output.ipynb
# 3. View it
uv run jupyter nbconvert --to html /tmp/output.ipynb --output /tmp/output.html
open /tmp/output.html
```

### Running Individual Notebooks

**Important:** Notebooks use `dt.read_csv("../samples/file.csv")` with paths relative to the notebook directory. When running via papermill from the repo root, set `NB_DATA_TABLE` to override the primary CSV path:

```bash
# Run a notebook with its primary data table
NB_DATA_TABLE="samples/dependency_tree_view.csv" \
  uv run papermill moderne_visualizations_misc/dependency_tree_view.ipynb /tmp/output.ipynb

# For notebooks that load multiple CSVs (e.g., executive dashboard),
# NB_DATA_TABLE overrides the primary table; pass others as parameters:
NB_DATA_TABLE="samples/class_quality_metrics.csv" \
  uv run papermill moderne_visualizations_misc/code_quality_executive_dashboard.ipynb /tmp/output.ipynb \
  -p data_file_classes "samples/class_quality_metrics.csv" \
  -p data_file_methods "samples/method_quality_metrics.csv" \
  -p data_file_packages "samples/package_quality_metrics.csv" \
  -p data_file_smells "samples/code_smells.csv" \
  -p data_file_gaps "samples/test_gaps.csv"

# Convert to HTML for viewing in a browser
uv run jupyter nbconvert --to html /tmp/output.ipynb --output /tmp/output.html
open /tmp/output.html

# Or run interactively in Jupyter
jupyter notebook
```

**Gotchas when running notebooks via papermill:**
- `NB_DATA_TABLE` env var overrides ALL `dt.read_csv()` calls in the notebook. If a notebook loads multiple CSVs, use `pd.read_csv()` directly for secondary files (not `dt.read_csv()`).
- The package must be installed in dev mode (`uv pip install -e .`) for `from moderne_visualizations_misc.reusable import ...` imports to work.
- The `reusable/` directory needs an `__init__.py` file to be importable as a Python package.
- String utility functions in `quality_utils.py` must handle NaN values from CSVs (use `isinstance(x, str)` guards).
- Color values for plotly must be valid CSS colors. To convert hex to rgba: `f"rgba({int(c[1:3],16)},{int(c[3:5],16)},{int(c[5:7],16)},0.15)"`.

### Testing
There are no traditional unit tests. Instead, the project uses:
- Validation scripts to ensure consistency between notebooks and specs
- Sample CSV files in `samples/` for manual testing
- CI/CD checks on pull requests

## Architecture and Structure

### Key Directories
- `moderne_visualizations_misc/` - Main package directory
  - `*.ipynb` - Jupyter notebooks (one per visualization type)
  - `specs/*.yml` - YAML specifications defining metadata for each visualization
  - `images/` - Preview images (300px PNGs) for each visualization
  - `reusable/` - Shared Python modules for common functionality
  - `resources/` - External resources (e.g., plantuml.jar)
- `samples/` - CSV data files for testing visualizations
- `scripts/` - Utility scripts for validation

### Important Patterns

1. **Adding a New Visualization**:
   - Create a new `.ipynb` file in `moderne_visualizations_misc/`
   - Create a corresponding `.yml` spec file in `moderne_visualizations_misc/specs/`
   - Add a preview image in `moderne_visualizations_misc/images/`
   - Ensure the notebook parameters match the spec file options

2. **Notebook Structure**:
   - Each notebook should have parameters defined in the first cell (these are extracted by `papermill`)
   - Parameters must match the options defined in the corresponding spec file (validated by `poe check-options`)
   - Use the reusable modules for common functionality (e.g., `moderne_visualizations_misc.reusable.tree_view_nodejs`)
   - Follow the pattern: data loading → processing → visualization output

3. **Common Imports and Patterns**:
   ```python
   from code_data_science import (
       data_table as dt,
       unique_dictionaries as ud,
       tree_data_grid,
   )
   import pandas as pd
   import plotly.express as px
   # For tree visualizations
   from moderne_visualizations_misc.reusable import tree_view_nodejs, violin_nodejs
   ```

4. **Spec File Format**:
   ```yaml
   ---
   type: specs.moderne.io/v1beta/visualization
   name: io.moderne.YourVisualizationName
   displayName: Your visualization name  # Must be sentence case
   description: >
     Brief description of the visualization.
   recipe: org.openrewrite.recipe.Name
   dataTable: org.openrewrite.recipe.table.TableName
   options:  # Must match notebook parameters
     - paramName:
         displayName: Parameter display name
         description: Parameter description
   ```

## Key Dependencies

- `code-data-science==2.2.3` - Core utilities for Moderne visualizations (data_table, tree_data_grid, etc.)
- `pandas>=2.2,<3.0` - Data manipulation
- `plotly>=5.14.1` - Interactive visualizations
- `matplotlib>=3.9` - Static plotting
- `graphviz==0.20.1` - Graph visualizations
- `networkx>=3.2` - Network analysis
- `papermill` - Notebook execution and parameterization
- `nbqa` - Code quality tools for notebooks (ruff, mypy)

### Development Tools
- `uv` - Fast Python package manager (replaces pip/poetry)
- `poethepoet` (poe) - Task runner for development commands
- `ruff` - Fast Python linter and formatter
- `mypy` (via nb_mypy) - Type checking for notebooks

## CI/CD and Publishing

- PRs to main branch trigger automated checks
- Version bumping uses semantic versioning (major/minor/patch)
- Package is published to the Code Genome Project as `moderne-visualizations-misc`
- Publishing is done via GitHub Actions workflow (manual trigger)

## Validation and Quality Checks

The project uses custom validation scripts instead of traditional unit tests:

1. **`poe check-options`**: Validates that notebook parameters match spec file options using `papermill.inspect_notebook()`
2. **`poe check-sentence-casing`**: Ensures all `displayName` fields in spec files use sentence case
3. **`poe check-types`**: Runs mypy type checking on notebooks via `nbqa`
4. **`poe format`**: Auto-formats notebooks with ruff via `nbqa`
5. **`poe check-catalog`**: Verifies `catalog.csv` and `catalog_columns.csv` are up to date with the spec files (regenerate with `poe generate-catalog`)
6. **`poe check-png-filenames`**: Verifies every plotly visualization passes `config={"toImageButtonOptions": {"filename": ...}}` to `show()`, named `<dataTable>-<name>` from the last dotted segment of each spec field (e.g. `TestGaps-TestGapRiskHeatmap`). Without it, the toolbar's "Download plot as png" saves every chart as `newplot.png`. Notebooks that only use matplotlib, tree data grids, or PlantUML are skipped.
7. **`poe check-sonar-specs`**: The "Sonar issues by severity" spec, notebook and preview for each Sonar recipe are generated by `scripts/generate_sonar_specs.py` (one per recipe, because a spec's `recipe` must match the run's top-level recipe exactly). Edit `RECIPES` or the templates there and run `poe generate-sonar-specs`, then `poe generate-catalog`; do not edit the generated files by hand.

## Common Issues and Solutions

1. **Import Errors**: Ensure you've activated the virtual environment (`source .venv/bin/activate`)
2. **Type Checking Failures**: Run `poe format` first, as ruff may fix import ordering issues
3. **Spec/Notebook Mismatch**: Use `poe check-options` to identify parameter mismatches between notebooks and spec files
4. **PlantUML Visualizations**: Require `plantuml.jar` in `resources/` directory
5. **Missing Dependencies**: Always use `uv sync --dev` instead of pip install
6. **Notebook Parameter Errors**: Parameters in the first cell must match exactly with spec file options (case-sensitive)