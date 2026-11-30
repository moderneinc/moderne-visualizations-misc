"""Count and chart the outcome of a Sonar recipe run: its Sonar issues, by severity.

Every Sonar recipe composes one recipe per Sonar severity, named
``<library>.sonar.Blocker`` through ``<library>.sonar.Info``, and each of those
composes the rules of that severity. In ``org.openrewrite.table.SourcesFileResults``
a rule's row names its severity recipe as ``parentRecipe``, so one row whose
``parentRecipe`` ends in ``.sonar.<Severity>`` is one issue: one file that one
Sonar rule fixed or flagged. Many rules are search recipes that only mark the
code, and a file with several violations of one rule counts once, so the counts
are not SonarQube's issue counts.

A severity recipe can also compose a group of rules, a recipe of its own in
the library's ``.sonar.`` package (for example
``org.openrewrite.thirdparty.sonar.StringRulesJava11``). The rules of a group
count in its place, under the group's severity.

A data table can hold the same row more than once, so each issue is counted
once per repository, branch, file, severity and rule. A file a rule created has
no ``sourcePath``, so it is told apart by its ``afterSourcePath``.

Rows further down the stack (the recipes a rule itself composes) and the rows of
the severity recipes themselves are left out, so a rule counts once per file
however it is built. The severity recipes of every library match, so the
chart works for each library's ``SonarRules`` and for a recipe that composes
several of them.

A rule a library lists under two severities counts under whichever severity
fixed or flagged the file, so its bar in the rule view can be split between them.

A run of one severity recipe on its own, such as ``<library>.sonar.Major``,
shows no issues. The table leaves out a run's top-level recipe and records its
direct children with no ``parentRecipe``, so in such a run the rules' rows name
no severity. (In a ``SonarRules`` run that is what keeps the severity recipes'
own rows out of the count.) Point a spec at a ``SonarRules`` recipe, or at a
recipe that composes one, not at a single severity recipe.
"""

from __future__ import annotations

import math
import re

import pandas as pd
import plotly.graph_objects as go

from moderne_visualizations_misc.reusable import quality_utils as qu

SEVERITY_ORDER = ["Blocker", "Critical", "Major", "Minor", "Info"]

# One blue ramp, darkest for the most severe. Checked for color vision
# deficiency separation and contrast on a white surface.
SEVERITY_COLORS = {
    "Blocker": "#104281",
    "Critical": "#1c5cab",
    "Major": "#2a78d6",
    "Minor": "#5598e7",
    "Info": "#86b6ef",
}

VIEWS = ("severity", "repository", "rule")

_SEVERITY_PARENT = re.compile(r"\.sonar\.(Blocker|Critical|Major|Minor|Info)$")
# A recipe in a library's ``.sonar.`` package: a severity recipe or a group.
_SONAR_PACKAGE = re.compile(r"\.sonar\.[^.]+$")

_FILE_KEY = ["repositoryOrigin", "repositoryPath", "repositoryBranch", "file"]

_INK = "#1f2937"
_MUTED_INK = "#6b7280"
_GRID = "#e5e7eb"
_HEAT_LOW = "#e3eefc"

# Layout properties newer than the oldest Plotly this package allows.
_HAS_BAR_CORNER_RADIUS = hasattr(go.Layout, "barcornerradius")
_HAS_TICK_LABEL_STANDOFF = hasattr(go.layout.YAxis, "ticklabelstandoff")

# Room to the right of the heatmap for its column of repository totals.
_TOTAL_COLUMN_PX = 60

# The share of issues the rule view's Pareto chart marks.
_PARETO_SHARE = 0.8


def sonar_issues(df: pd.DataFrame) -> pd.DataFrame:
    """One row per Sonar issue: repository, severity and rule.

    Returns an empty frame with the same columns when ``df`` holds no rows of
    a Sonar severity recipe, as for a run of a recipe that is not a Sonar one.
    """
    columns = ["repository", "severity", "rule", "ruleId"]
    if df.empty or "parentRecipe" not in df.columns or "recipe" not in df.columns:
        return pd.DataFrame(columns=columns)

    df = df.copy()
    for column in _FILE_KEY[:3]:
        if column not in df.columns:
            df[column] = ""
    df["file"] = _file_paths(df)
    df["parentRecipe"] = df["parentRecipe"].fillna("").astype(str)
    df["recipe"] = df["recipe"].fillna("").astype(str)

    severity = df["parentRecipe"].str.extract(_SEVERITY_PARENT, expand=False)
    rows = df[severity.notna()].assign(severity=severity[severity.notna()])
    if rows.empty:
        return pd.DataFrame(columns=columns)

    # A child of a severity recipe in the ``.sonar.`` package is a group: count
    # its rules instead, under the group's severity for the same file.
    is_group = rows["recipe"].str.contains(_SONAR_PACKAGE)
    groups = rows.loc[is_group, _FILE_KEY + ["recipe", "severity"]].rename(
        columns={"recipe": "parentRecipe"}
    )
    in_group = df[df["parentRecipe"].isin(groups["parentRecipe"])].merge(
        groups, on=_FILE_KEY + ["parentRecipe"], how="inner"
    )
    rows = pd.concat([rows[~is_group], in_group], ignore_index=True)

    rows["ruleId"] = rows["recipe"]
    rows = rows.drop_duplicates(subset=_FILE_KEY + ["severity", "ruleId"])
    rows["rule"] = _rule_labels(rows["ruleId"])
    rows["repository"] = _repository_labels(rows)
    return rows[columns].reset_index(drop=True)


def _file_paths(df: pd.DataFrame) -> pd.Series:
    """A row's file: its ``sourcePath``, or ``afterSourcePath`` for a file a rule created."""
    blank = pd.Series("", index=df.index, dtype="string")
    before = df["sourcePath"].astype("string") if "sourcePath" in df.columns else blank
    after = (
        df["afterSourcePath"].astype("string")
        if "afterSourcePath" in df.columns
        else blank
    )
    before = before.where(before.fillna("").str.len() > 0)
    return before.fillna(after).fillna("")


def _rule_labels(rule_ids: pd.Series) -> pd.Series:
    """A rule's simple name, or its full id where two rules share the simple name."""
    short = rule_ids.map(qu.short_class)
    ids_per_short = (
        pd.DataFrame({"short": short, "id": rule_ids})
        .groupby("short")["id"]
        .transform("nunique")
    )
    return short.where(ids_per_short <= 1, rule_ids)


def _repository_labels(rows: pd.DataFrame) -> pd.Series:
    """A repository's path, told apart where the run covered more than one of it.

    The origin goes in front when two origins share the path, and the branch
    after it, with a ``/`` as the repository filter expects, when the run
    covered several branches of it.
    """
    origin = rows["repositoryOrigin"].fillna("").astype(str)
    path = rows["repositoryPath"].fillna("").astype(str)
    branch = rows["repositoryBranch"].fillna("").astype(str)
    keys = pd.DataFrame({"origin": origin, "path": path, "branch": branch})
    origins_per_path = keys.groupby("path")["origin"].transform("nunique")
    branches_per_repo = keys.groupby(["origin", "path"])["branch"].transform("nunique")
    label = path.where(origins_per_path <= 1, origin + "/" + path)
    return label.where(branches_per_repo <= 1, label + "/" + branch)


def figure(
    df: pd.DataFrame,
    view: str = "severity",
    top_n: int | str = 20,
    repository_filter: list[str] | None = None,
) -> go.Figure:
    """The chart for ``view``: severity (default), repository or rule.

    The severity view is a bar per severity, the repository view a heatmap of
    repositories by severity, and the rule view a Pareto chart of the rules.

    A view that is none of those shows the severity view.
    """
    df = qu.filter_repos(df, repository_filter or [])
    issues = sonar_issues(df)
    if issues.empty:
        return qu.empty_figure("No Sonar issues in this run for the selected filters.")

    view = (view or "severity").strip().lower()
    view = {
        "severities": "severity",
        "repositories": "repository",
        "rules": "rule",
    }.get(view, view)
    n = _top_n(top_n)
    if view == "repository":
        return repository_figure(issues, n)
    if view == "rule":
        return rule_figure(issues, n)
    return severity_figure(issues)


def _top_n(top_n: int | str) -> int:
    try:
        n = int(str(top_n).strip())
    except ValueError:
        n = 20
    return max(n, 1)


def _title(issues: pd.DataFrame, detail: str) -> dict:
    total = len(issues)
    repositories = issues["repository"].nunique()
    noun = "issue" if total == 1 else "issues"
    repo_noun = "repository" if repositories == 1 else "repositories"
    return dict(
        text=f"{total:,} Sonar {noun} in {repositories:,} {repo_noun}"
        f"<br><sup style='color:{_MUTED_INK}'>{detail}</sup>",
        x=0,
        xanchor="left",
        font=dict(color=_INK),
    )


def _base_layout(fig: go.Figure, title: dict, height: int, legend: bool) -> go.Figure:
    """Title, size, legend and fonts shared by every view."""
    fig.update_layout(
        title=title,
        template="plotly_white",
        height=height,
        margin=dict(l=20, r=40, t=90, b=50),
        showlegend=legend,
        legend=dict(
            orientation="h",
            yanchor="bottom",
            y=1.0,
            xanchor="left",
            x=0,
            traceorder="normal",
            title=None,
        ),
        hoverlabel=dict(bgcolor="white", font=dict(color=_INK)),
        font=dict(color=_INK),
    )
    # Rounded bar ends (Plotly 5.19+) and the gap between labels and the plot
    # (a later 5.x) are newer than the oldest Plotly this package allows, so set
    # them only where the installed Plotly has them.
    if _HAS_BAR_CORNER_RADIUS:
        fig.update_layout(barcornerradius=4)
    if _HAS_TICK_LABEL_STANDOFF:
        fig.update_yaxes(ticklabelstandoff=8)
    return fig


def _layout(fig: go.Figure, title: dict, height: int, legend: bool) -> go.Figure:
    """The layout of a horizontal bar chart of issue counts."""
    _base_layout(fig, title, height, legend)
    fig.update_layout(bargap=0.35)
    fig.update_xaxes(title="Issues", gridcolor=_GRID, zeroline=False)
    fig.update_yaxes(title=None, showgrid=False, automargin=True, ticks="")
    return fig


def _count_ticks(max_count: int) -> dict:
    """Axis settings that keep a count axis on whole numbers.

    Plotly picks steps such as 0.5 for a short axis, which ``,d`` would print
    as repeated labels, so a short axis steps by 1.
    """
    settings: dict = dict(tickformat=",d", rangemode="tozero")
    if max_count < 10:
        settings.update(tick0=0, dtick=1)
    return settings


def severity_figure(issues: pd.DataFrame) -> go.Figure:
    """One bar per severity, most severe on top, every severity shown even at zero."""
    total = len(issues)
    counts = issues.groupby("severity").size().reindex(SEVERITY_ORDER, fill_value=0)
    repos = (
        issues.groupby("severity")["repository"]
        .nunique()
        .reindex(SEVERITY_ORDER, fill_value=0)
    )
    rules = (
        issues.groupby("severity")["ruleId"]
        .nunique()
        .reindex(SEVERITY_ORDER, fill_value=0)
    )

    fig = go.Figure(
        go.Bar(
            y=SEVERITY_ORDER,
            x=counts.values,
            orientation="h",
            marker=dict(color=[SEVERITY_COLORS[s] for s in SEVERITY_ORDER]),
            text=[f"{c:,}" for c in counts.values],
            textposition="outside",
            textfont=dict(color=_INK),
            cliponaxis=False,
            customdata=[
                [c / total if total else 0, r, k]
                for c, r, k in zip(counts.values, repos.values, rules.values)
            ],
            hovertemplate="<b>%{y}</b><br>%{x:,} issues (%{customdata[0]:.1%})"
            "<br>%{customdata[1]:,} repositories<br>%{customdata[2]:,} rules<extra></extra>",
        )
    )
    fig.update_yaxes(
        categoryorder="array", categoryarray=SEVERITY_ORDER, autorange="reversed"
    )
    _layout(
        fig,
        _title(issues, "Each issue is one file that one Sonar rule fixed or flagged"),
        380,
        legend=False,
    )
    fig.update_xaxes(**_count_ticks(int(counts.max())))
    return fig


def _severity_counts(
    issues: pd.DataFrame, group: str, order: list[str]
) -> pd.DataFrame:
    """Issues per value of ``group`` (rows, in ``order``) and severity (columns)."""
    counts = (
        issues[issues[group].isin(order)]
        .groupby([group, "severity"])
        .size()
        .unstack(fill_value=0)
    )
    return counts.reindex(index=order, columns=SEVERITY_ORDER, fill_value=0)


def _ranked(issues: pd.DataFrame, group: str) -> pd.Series:
    """Issues per value of ``group``, most first, ties in name order."""
    totals = issues.groupby(group).size()
    return totals.sort_index().sort_values(ascending=False, kind="stable")


def _log_ticks(max_count: int) -> tuple[list[float], list[str]]:
    """Colorbar ticks at 1, 10, 100, ... for a ``log10(1 + count)`` scale.

    The largest count gets a tick of its own only when it is at least twice the
    last power of ten, so the two labels don't overlap.
    """
    values = [1]
    while values[-1] * 10 <= max_count:
        values.append(values[-1] * 10)
    if max_count >= 2 * values[-1]:
        values.append(max_count)
    return [math.log10(1 + v) for v in values], [f"{v:,}" for v in values]


def repository_figure(issues: pd.DataFrame, top_n: int = 20) -> go.Figure:
    """A heatmap of the repositories with the most issues, by severity.

    Each cell shows its count. The shading is on a log scale, so a repository
    with far more issues than the rest doesn't wash out the others. Cells
    with no issues are left blank.
    """
    totals = _ranked(issues, "repository")
    shown = totals.head(top_n)
    order = shown.index.tolist()
    counts = _severity_counts(issues, "repository", order)

    values = counts.to_numpy()
    shade = [[math.log10(1 + v) if v else None for v in row] for row in values]
    text = [[f"{v:,}" if v else "" for v in row] for row in values]
    hover = [[[int(t), int(v)] for v in row] for t, row in zip(shown.values, values)]
    max_count = int(values.max())
    tickvals, ticktext = _log_ticks(max_count)

    fig = go.Figure(
        go.Heatmap(
            z=shade,
            x=SEVERITY_ORDER,
            y=order,
            text=text,
            texttemplate="%{text}",
            customdata=hover,
            hovertemplate="<b>%{y}</b><br>%{x}: %{customdata[1]:,} issues"
            "<br>%{customdata[0]:,} issues in all<extra></extra>",
            hoverongaps=False,
            colorscale=[[0, _HEAT_LOW], [1, SEVERITY_COLORS["Blocker"]]],
            zmin=0,
            zmax=math.log10(1 + max_count),
            xgap=2,
            ygap=2,
            colorbar=dict(
                title=dict(text="Issues", side="top"),
                tickvals=tickvals,
                ticktext=ticktext,
                thickness=12,
                outlinewidth=0,
                x=1.0,
                xanchor="left",
                xpad=_TOTAL_COLUMN_PX,
            ),
        )
    )
    for name, value in shown.items():
        fig.add_annotation(
            x=1.0,
            xref="paper",
            y=name,
            text=f"{value:,}",
            showarrow=False,
            xanchor="left",
            xshift=8,
            font=dict(color=_MUTED_INK),
        )
    fig.add_annotation(
        x=1.0,
        xref="paper",
        y=1.0,
        yref="paper",
        yanchor="bottom",
        text="Total",
        showarrow=False,
        xanchor="left",
        xshift=8,
        font=dict(color=_MUTED_INK),
    )
    rest = len(totals) - len(shown)
    detail = f"Top {len(shown):,} repositories by issues" + (
        f", {rest:,} more not shown" if rest > 0 else ""
    )
    detail += " · shading on a log scale"
    _base_layout(fig, _title(issues, detail), max(320, len(order) * 30 + 170), False)
    fig.update_layout(margin=dict(l=20, r=_TOTAL_COLUMN_PX + 80, t=110, b=30))
    fig.update_xaxes(side="top", showgrid=False, ticks="", title=None)
    fig.update_yaxes(
        title=None,
        showgrid=False,
        ticks="",
        automargin=True,
        categoryorder="array",
        categoryarray=order,
        autorange="reversed",
    )
    return fig


def rule_figure(issues: pd.DataFrame, top_n: int = 20) -> go.Figure:
    """A Pareto chart of the rules with the most issues.

    Bars show each rule's issues, most first, split by severity: a rule
    normally sits under one severity, so its bar is a single color, but a rule
    its library lists under two severities shows both. The line is the
    cumulative share of all the run's issues, so it shows how few rules account
    for most of them. The hover shows each rule's full recipe id.
    """
    total = len(issues)
    totals = _ranked(issues, "rule")
    cumulative = totals.cumsum() / total
    shown = totals.head(top_n)
    order = shown.index.tolist()
    counts = _severity_counts(issues, "rule", order)
    full_names = dict(zip(issues["rule"], issues["ruleId"]))
    hover = [[full_names[r], int(t)] for r, t in zip(order, shown.values)]

    fig = go.Figure()
    for severity in SEVERITY_ORDER:
        values = counts[severity]
        if values.sum() == 0:
            continue
        fig.add_trace(
            go.Bar(
                x=order,
                y=values.values,
                name=severity,
                marker=dict(
                    color=SEVERITY_COLORS[severity], line=dict(color="white", width=1)
                ),
                customdata=hover,
                hovertemplate="<b>%{x}</b><br>%{customdata[0]}"
                f"<br>{severity}: %{{y:,}} of %{{customdata[1]:,}} issues<extra></extra>",
            )
        )
    fig.add_trace(
        go.Scatter(
            x=order,
            y=cumulative.head(top_n).values,
            name="Cumulative share",
            yaxis="y2",
            mode="lines+markers",
            line=dict(color=_INK, width=2),
            marker=dict(size=6, color=_INK),
            customdata=list(range(1, len(order) + 1)),
            hovertemplate="Top %{customdata} rules: %{y:.0%} of all issues<extra></extra>",
        )
    )
    fig.add_shape(
        type="line",
        xref="paper",
        x0=0,
        x1=1,
        yref="y2",
        y0=_PARETO_SHARE,
        y1=_PARETO_SHARE,
        line=dict(color=_MUTED_INK, width=1, dash="dot"),
    )

    reach = int((cumulative < _PARETO_SHARE).sum()) + 1
    rule_noun = "rule" if reach == 1 else "rules"
    detail = (
        f"{reach:,} of {len(totals):,} {rule_noun} account for "
        f"{_PARETO_SHARE:.0%} of issues"
    )
    rest = len(totals) - len(shown)
    if rest > 0:
        detail += f" · top {len(shown):,} shown"

    _base_layout(fig, _title(issues, detail), 560, True)
    fig.update_layout(
        barmode="stack",
        bargap=0.25,
        margin=dict(l=20, r=20, t=110, b=40),
        yaxis2=dict(
            overlaying="y",
            side="right",
            range=[0, 1.04],
            tickformat=".0%",
            showgrid=False,
            zeroline=False,
            title=None,
        ),
    )
    fig.update_xaxes(
        title=None,
        categoryorder="array",
        categoryarray=order,
        tickangle=-40,
        automargin=True,
        ticks="",
    )
    fig.update_layout(
        yaxis=dict(
            title="Issues",
            gridcolor=_GRID,
            zeroline=False,
            **_count_ticks(int(shown.max())),
        )
    )
    return fig
