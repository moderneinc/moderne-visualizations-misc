"""Generate the spec, notebook and preview of "Sonar issues by severity" for each Sonar recipe.

Moderne offers a visualization on a run only when its spec's ``recipe`` is ``*``
or exactly the run's top-level recipe id, so each library's ``SonarRules``
recipe needs a spec of its own. The specs and notebooks differ only in name and
recipe, so they are written from ``RECIPES`` below rather than edited by hand:
add a Sonar recipe to the list, or change the template, and run
``poe generate-sonar-specs``. All the counting and charting lives in
``moderne_visualizations_misc/reusable/sonar_severity.py``.

A missing preview image is copied from the static analysis one; an existing
image is left alone.

Run with ``--check`` to verify the committed specs, notebooks and previews
match (used by ``poe check-sonar-specs`` in CI). It exits non-zero and lists
the stale files.
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PKG = ROOT / "moderne_visualizations_misc"

# (spec name suffix, file name suffix, library as the spec describes it, recipe id)
RECIPES = [
    ("", "", "static analysis", "org.openrewrite.staticanalysis.sonar.SonarRules"),
    (
        "Testing",
        "_testing",
        "testing frameworks",
        "org.openrewrite.java.testing.sonar.SonarRules",
    ),
    (
        "Migrate",
        "_migrate",
        "Java migration",
        "org.openrewrite.java.migrate.sonar.SonarRules",
    ),
    ("Java", "_java", "Java", "org.openrewrite.java.sonar.SonarRules"),
    ("Maven", "_maven", "Maven", "org.openrewrite.maven.sonar.SonarRules"),
    (
        "ThirdParty",
        "_third_party",
        "third-party",
        "org.openrewrite.thirdparty.sonar.SonarRules",
    ),
    ("Spring", "_spring", "Spring", "io.moderne.java.spring.sonar.SonarRules"),
    (
        "ProgramAnalysis",
        "_program_analysis",
        "program analysis",
        "org.openrewrite.analysis.sonar.SonarRules",
    ),
    (
        "Security",
        "_security",
        "security",
        "org.openrewrite.java.security.sonar.SonarRules",
    ),
    (
        "ModerneStaticAnalysis",
        "_moderne_static_analysis",
        "Moderne static analysis",
        "io.moderne.staticanalysis.sonar.SonarRules",
    ),
]

SPEC = """---
type: specs.moderne.io/v1beta/visualization
name: io.moderne.SonarIssuesBySeverity{suffix}
displayName: Sonar issues by severity
description: >
  The outcome of a run of the {library} Sonar rules: the Sonar issues it fixed or flagged,
  counted by Sonar severity from blocker to info. Each issue is one file that one Sonar rule
  fixed or flagged, so a file with several violations of one rule counts once, and the
  counts are not SonarQube issue counts.
  Switch the view to a heatmap of the repositories with the most issues by severity, or to
  a Pareto chart of the rules with the most issues and their cumulative share of all issues.
  A rule the library lists under two severities counts under whichever one fixed or flagged the file.
recipe: {recipe}
dataTable: org.openrewrite.table.SourcesFileResults
options:
  - repository_filter:
      displayName: Repository filter
      description: >
        Only include data where the repository contains one of the following terms (case insensitive).
        Branch names are appended to the repository name with a `/` separator.
      required: false
  - view:
      displayName: View
      description: >
        The chart to show: severity (default), a bar per severity; repository, a heatmap of
        the repositories with the most issues by severity; or rule, a Pareto chart of the
        rules with the most issues.
      valid:
        - severity
        - repository
        - rule
      required: false
  - top_n:
      displayName: Top N
      type: Integer
      description: >
        How many repositories (repository view) or rules (rule view) to show, the most issues first. (default: 20)
      required: false
"""

PARAMETERS = """repository_filter: list[str] = []
view: str = "severity"
top_n: int = 20"""

CODE = """from moderne_visualizations_misc.reusable.data_loader import read_data_table
from moderne_visualizations_misc.reusable import sonar_severity
import warnings

warnings.simplefilter("ignore")

df = read_data_table("../samples/v2/org.openrewrite.table.SourcesFileResults.csv")
fig = sonar_severity.figure(
    df, view=view, top_n=top_n, repository_filter=repository_filter
)
fig.show(
    config={{
{image_options}
    }}
)"""

# ruff's line length; the download option is written the way ``poe format``
# leaves it, so a generated notebook is already formatted.
_LINE_LENGTH = 88

NOTEBOOK_METADATA = {
    "kernelspec": {
        "display_name": "moderne-visualizations-misc",
        "language": "python",
        "name": "python3",
    },
    "language_info": {
        "codemirror_mode": {"name": "ipython", "version": 3},
        "file_extension": ".py",
        "mimetype": "text/x-python",
        "name": "python",
        "nbconvert_exporter": "python",
        "pygments_lexer": "ipython3",
        "version": "3.11.11",
    },
}

PREVIEW_SOURCE = PKG / "images" / "sonar_issues_by_severity.300.png"


def _image_options(png_name: str) -> str:
    compact = f'        "toImageButtonOptions": {{"filename": "{png_name}"}}'
    if len(compact) <= _LINE_LENGTH:
        return compact
    return (
        '        "toImageButtonOptions": {\n'
        f'            "filename": "{png_name}"\n'
        "        }"
    )


def _source_lines(text: str) -> list[str]:
    lines = text.split("\n")
    return [line + "\n" for line in lines[:-1]] + [lines[-1]]


def _cell(cell_id: str, metadata: dict, source: str) -> dict:
    # Keys in the order Jupyter writes them, so the files diff cleanly.
    return {
        "cell_type": "code",
        "execution_count": None,
        "id": cell_id,
        "metadata": metadata,
        "outputs": [],
        "source": _source_lines(source),
    }


def _notebook(index: int, suffix: str) -> str:
    png_name = f"SourcesFileResults-SonarIssuesBySeverity{suffix}"
    code = CODE.format(image_options=_image_options(png_name))
    notebook = {
        "cells": [
            _cell(f"sonar-{2 * index + 1}", {"tags": ["parameters"]}, PARAMETERS),
            _cell(f"sonar-{2 * index + 2}", {}, code),
        ],
        "metadata": NOTEBOOK_METADATA,
        "nbformat": 4,
        "nbformat_minor": 5,
    }
    return json.dumps(notebook, indent=1, ensure_ascii=False) + "\n"


def expected_files() -> dict[Path, str]:
    """Each generated text file and its content."""
    files: dict[Path, str] = {}
    for index, (suffix, file_suffix, library, recipe) in enumerate(RECIPES):
        stem = f"sonar_issues_by_severity{file_suffix}"
        files[PKG / "specs" / f"{stem}.yml"] = SPEC.format(
            suffix=suffix, library=library, recipe=recipe
        )
        files[PKG / f"{stem}.ipynb"] = _notebook(index, suffix)
    return files


def previews() -> list[Path]:
    return [
        PKG / "images" / f"sonar_issues_by_severity{file_suffix}.300.png"
        for _, file_suffix, _, _ in RECIPES
    ]


def _rel(path: Path) -> str:
    return str(path.relative_to(ROOT))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--check",
        action="store_true",
        help="Verify the committed files match instead of writing them.",
    )
    args = parser.parse_args()

    files = expected_files()
    if args.check:
        stale = [
            _rel(path)
            for path, content in files.items()
            if not path.exists() or path.read_text() != content
        ]
        stale += [_rel(path) for path in previews() if not path.exists()]
        if stale:
            print("❌ Sonar specs are out of date: " + ", ".join(stale))
            print("   Run `poe generate-sonar-specs` and commit the result.")
            return 1
        print(f"✅ Sonar specs are up to date ({len(RECIPES)} recipes)")
        return 0

    for path, content in files.items():
        if not path.exists() or path.read_text() != content:
            path.write_text(content)
            print(f"Wrote {_rel(path)}")
    for path in previews():
        if not path.exists():
            shutil.copyfile(PREVIEW_SOURCE, path)
            print(f"Copied {_rel(path)}")
    print(f"Sonar specs for {len(RECIPES)} recipes")
    return 0


if __name__ == "__main__":
    sys.exit(main())
