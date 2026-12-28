# Copyright (c) 2025-2026 Instituto de Investigación de Recursos Biológicos Alexander von Humboldt (Red OTUS).
# SPDX-License-Identifier: GPL-3.0-or-later

"""Verifica el refinamiento visual de las gráficas principales."""

from __future__ import annotations

import os
import sys
from pathlib import Path

os.environ.setdefault("MPLBACKEND", "Agg")

MODULE_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(MODULE_ROOT / "src"))

import matplotlib  # noqa: E402

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from humboldt_viz.core.plots_mpl import (  # noqa: E402
    PRIMARY,
    plot_accumulation_curve_mpl,
    plot_presence_absence_mpl,
    plot_site_dates_mpl,
)
from humboldt_viz.core.sampling_completeness import estimate_sample_coverage  # noqa: E402


def sample_data() -> tuple[pd.DataFrame, pd.DataFrame]:
    deployments = pd.DataFrame(
        {
            "deployment_id": [f"DEP-{index:03d}" for index in range(60)],
            "placename": [f"EST-{index % 12:02d}" for index in range(60)],
            "start_date": pd.date_range("2025-01-01", periods=60, freq="2D"),
            "end_date": pd.date_range("2025-01-20", periods=60, freq="2D"),
        }
    )
    species = ("Leopardus pardalis", "Cuniculus paca", "Didelphis marsupialis")
    rows = []
    for index in range(180):
        rows.append(
            {
                "deployment_id": f"DEP-{index % 60:03d}",
                "timestamp": pd.Timestamp("2025-01-01")
                + pd.Timedelta(days=index % 100, hours=(index * 5) % 24),
                "scientific_name": species[index % len(species)],
            }
        )
    return pd.DataFrame(rows), deployments


def verify_sampling_completeness() -> None:
    dates = pd.date_range("2025-01-01", periods=8)
    units = [set(s) for s in ("AB", "AB", "AC", "AB", "AD", "BC", "", "")]
    images = pd.DataFrame(
        ("D1", date, species)
        for date, species_set in zip(dates, units)
        for species in sorted(species_set)
    ).set_axis(["deployment_id", "timestamp", "scientific_name"], axis=1)
    periods = pd.DataFrame({
        "deployment_id": ["D1", "D1"],
        "start_date": [dates[0], dates[2]],
        "end_date": [dates[-1], dates[4]],
    })
    estimate = estimate_sample_coverage(pd.concat([images, images]), periods)
    assert (estimate.units, estimate.incidences, estimate.uniques, estimate.duplicates) == (8, 12, 1, 1)
    expected = 100 * (1 - 1 / 12 * 7 / 9)
    assert np.isclose(estimate.percent, expected)

    no_doubletons = images.loc[
        images["scientific_name"].ne("B")
        & ~((images["scientific_name"] == "C") & (images["timestamp"] == dates[2]))
    ]
    estimate = estimate_sample_coverage(no_doubletons, periods)
    assert (estimate.uniques, estimate.duplicates) == (2, 0)
    assert np.isclose(estimate.percent, 100 * (1 - 2 / 7 * 7 / 9))
    all_repeated = images.loc[images["scientific_name"].ne("D")]
    assert estimate_sample_coverage(all_repeated, periods).percent == 100

    fig, ax = plt.subplots(figsize=(9, 4.8))
    plot_accumulation_curve_mpl(images, periods, ax, smooth_curve=False)
    fig.canvas.draw()
    summary = next(text for text in ax.texts if "Cobertura muestral" in text.get_text())
    assert "Cobertura muestral (Chao y Jost)  93,5 %" in summary.get_text()
    assert "Datos observados" in ax.get_legend_handles_labels()[1]
    box = summary.get_window_extent()
    assert ax.bbox.contains(box.x0, box.y0) and ax.bbox.contains(box.x1, box.y1)
    plt.close(fig)

    short = periods.iloc[:1].assign(end_date=dates[0])
    assert estimate_sample_coverage(images[images["timestamp"] == dates[0]], short).percent is None


def verify() -> None:
    verify_sampling_completeness()
    images, deployments = sample_data()

    fig, ax = plt.subplots(figsize=(9, 4.8))
    plot_accumulation_curve_mpl(images, deployments, ax, smooth_curve=False)
    fig.canvas.draw()
    assert ax.get_title(loc="left") == "Curva de acumulación de especies"
    assert ax._left_title.get_ha() == "left"
    assert ax.lines[0].get_color().lower() == PRIMARY.lower()
    assert all("registros" not in text.get_text() for text in ax.texts)
    assert any("Cobertura muestral (Chao y Jost)  N/D" in text.get_text() for text in ax.texts)
    assert not ax.spines["top"].get_visible()
    plt.close(fig)

    fig, ax = plt.subplots(figsize=(9, 4.8))
    plot_site_dates_mpl(deployments, ax)
    fig.canvas.draw()
    assert ax.get_title(loc="left") == "Periodo operativo por estación"
    assert ax.get_ylabel() == "Estación de muestreo"
    assert len(ax.get_yticklabels()) <= 24
    assert len(ax.patches) >= len(deployments)  # Barras y bandas alternas.
    assert len(ax.collections) == 0  # La duración se comunica únicamente con las barras.
    bars = ax.containers[0].patches
    plotted_deployments = deployments.sort_values(
        ["placename", "start_date", "end_date", "deployment_id"]
    )
    colors_by_station: dict[str, set[tuple[float, ...]]] = {}
    for station, bar in zip(plotted_deployments["placename"], bars):
        colors_by_station.setdefault(str(station), set()).add(
            tuple(np.round(bar.get_facecolor(), 6))
        )
    assert all(len(colors) == 1 for colors in colors_by_station.values())
    assert len({next(iter(colors)) for colors in colors_by_station.values()}) == len(
        colors_by_station
    )
    expected_ends = matplotlib.dates.date2num(pd.to_datetime(deployments["end_date"]))
    rendered_ends = [bar.get_x() + bar.get_width() for bar in bars]
    assert np.allclose(sorted(rendered_ends), sorted(expected_ends))
    assert all("estaciones de muestreo" not in text.get_text() for text in ax.texts)
    durations = (
        plotted_deployments["end_date"] - plotted_deployments["start_date"]
    ).dt.days + 1
    bar_labels = [text for text in ax.texts if text.get_transform() == ax.transData]
    assert [text.get_text() for text in bar_labels] == [f"{days} d" for days in durations]
    assert all(
        np.isclose(text.get_position()[0], bar.get_x() + bar.get_width() / 2)
        for text, bar in zip(bar_labels, bars)
    )
    plt.close(fig)

    fig, ax = plt.subplots(figsize=(9, 4.8))
    species = str(images["scientific_name"].iloc[0])
    plot_presence_absence_mpl(images, deployments, species, ax)
    fig.canvas.draw()
    assert ax.get_title(loc="left").startswith("Presencia diaria")
    assert ax.get_ylabel() == "Estación de muestreo"
    assert len(ax.get_yticklabels()) == deployments["placename"].nunique()
    operation_bars = ax.containers[0].patches
    assert len(operation_bars) == len(deployments)
    assert all(bar.get_alpha() < 0.5 for bar in operation_bars)
    assert all(text.get_transform() != ax.transData for text in ax.texts)
    assert len(ax.collections) >= 1
    assert [text.get_text() for text in ax.get_legend().get_texts()] == [
        "Color claro:\nevento de muestreo\nactivo",
        "Color oscuro:\ndetección de la\nespecie",
    ]
    plt.close(fig)


if __name__ == "__main__":
    verify()
    print("Verificación de gráficas: estilo común, contexto y legibilidad de las gráficas.")
