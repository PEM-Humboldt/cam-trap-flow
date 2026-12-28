# Copyright (c) 2025-2026 Instituto de Investigación de Recursos Biológicos Alexander von Humboldt (Red OTUS).
# SPDX-License-Identifier: GPL-3.0-or-later

"""Verifica filtros por estación, diálogos, colores y el índice RAI."""

from __future__ import annotations

import argparse
import codecs
import csv
import os
import sys
from datetime import date, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("MPLBACKEND", "Agg")

MODULE_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(MODULE_ROOT / "src"))

import pandas as pd  # noqa: E402
from matplotlib.figure import Figure  # noqa: E402
from PyQt5.QtCore import QDate, QStandardPaths, Qt  # noqa: E402
from PyQt5.QtWidgets import QApplication, QPushButton, QTextBrowser  # noqa: E402

from humboldt_viz.core.archive_loader import load_wildlife_insights_archive  # noqa: E402
from humboldt_viz.core.exclusion_details import (  # noqa: E402
    IMAGE_EVIDENCE,
    exclusion_details,
    summarize_exclusions,
)
from humboldt_viz.core.quality import (  # noqa: E402
    DEPLOYMENT_RULE_LABELS,
    IMAGE_RULE_LABELS,
    evaluate_data_quality,
)
from humboldt_viz.core.plots_mpl import (  # noqa: E402
    plot_presence_absence_mpl,
    plot_site_dates_mpl,
)
from humboldt_viz.core.visualization_data import filter_deployments  # noqa: E402
from humboldt_viz.core.seasons import (  # noqa: E402
    Season, original_seasons, project_bounds, seasonal_deployments, validate_season,
)
from humboldt_viz.dialogs import (  # noqa: E402
    CopyableTableWidget,
    DataSummaryDialog,
    SamplingStationSelectionDialog,
    SpeciesSelectionDialog,
)
from humboldt_viz.ui_main import MainWindow  # noqa: E402
from humboldt_viz.season_dialogs import SeasonEditorDialog, SeasonSelectionDialog  # noqa: E402


def synthetic_data() -> tuple[pd.DataFrame, pd.DataFrame]:
    deployments = pd.DataFrame(
        [
            ("1", "D1", "Estación A", "2025-01-01", "2025-01-10"),
            ("1", "D2", "Estación A", "2025-01-11", "2025-01-20"),
            ("1", "D3", "Estación B", "2025-01-01", "2025-01-20"),
        ],
        columns=["project_id", "deployment_id", "placename", "start_date", "end_date"],
    )
    images = pd.DataFrame(
        [
            ("1", "D1", "A a", "2025-01-03 08:00:00"),
            ("1", "D2", "A a", "2025-01-14 08:00:00"),
            ("1", "D3", "A a", "2025-01-08 08:00:00"),
        ],
        columns=["project_id", "deployment_id", "scientific_name", "timestamp"],
    )
    return images, deployments


def verify_station_filter_and_colors() -> None:
    images, deployments = synthetic_data()
    selected = filter_deployments(deployments, sampling_stations=["Estación A"])
    assert set(selected["deployment_id"]) == {"D1", "D2"}

    figure = Figure(figsize=(9, 5))
    axis = figure.add_subplot(111)
    plot_site_dates_mpl(deployments, axis)
    figure.canvas.draw()
    bar_colors = [tuple(patch.get_facecolor()) for patch in axis.patches[-3:]]
    assert bar_colors[0] == bar_colors[1]
    assert bar_colors[0] != bar_colors[2]
    assert all(text.get_color() in {"#172A32", "white"} for text in axis.texts[:3])

    figure = Figure(figsize=(9, 5))
    axis = figure.add_subplot(111)
    plot_presence_absence_mpl(images, deployments, "A a", axis)
    figure.canvas.draw()
    labels = [entry.get_text() for entry in axis.get_legend().get_texts()]
    assert labels == [
        "Color claro:\nevento de muestreo\nactivo",
        "Color oscuro:\ndetección de la\nespecie",
    ]


def verify_dialogs(app: QApplication) -> None:
    species = pd.DataFrame(
        {"scientific_name": ["A a", "B b"], "class_name": ["Aves", "Mammalia"]}
    )
    species_dialog = SpeciesSelectionDialog(species)
    assert not species_dialog.windowFlags() & Qt.WindowContextHelpButtonHint
    assert species_dialog.selection_status.wordWrap()
    assert "Seleccionar todas" in {
        button.text() for button in species_dialog.findChildren(QPushButton)
    }

    stations = [f"Estación {index:02}" for index in range(20)]
    station_dialog = SamplingStationSelectionDialog(stations)
    assert not station_dialog.windowFlags() & Qt.WindowContextHelpButtonHint
    assert station_dialog.selection_status.wordWrap()
    station_dialog._select_visible()
    assert station_dialog.selected_stations() == stations[:15]
    station_dialog.search.setText("19")
    item = station_dialog.list_widget.item(0)
    item.setCheckState(Qt.Checked)
    assert item.checkState() == Qt.Unchecked
    assert station_dialog.selected_stations() == stations[:15]
    station_dialog._clear_selection()
    item = station_dialog.list_widget.item(0)
    item.setCheckState(Qt.Checked)
    station_dialog.search.clear()
    assert station_dialog.selected_stations() == [stations[-1]]

    quality = SimpleNamespace(
        total_records=17,
        included_records=2,
        excluded_records=15,
        included_deployments=2,
        excluded_deployments=1,
    )
    indicators = {
        "images": 2,
        "independent_records": 2,
        "sampling_stations": 1,
        "camera_nights": 20,
        "species": 1,
        "mammals": 0,
        "birds": 1,
        "hill_0": 1,
        "hill_1": 1.25,
        "hill_2": 1,
    }
    source_rows = list(range(8, 38, 2))
    excluded = pd.DataFrame(
        {
            "_source_file": "images_1.csv",
            "_source_row": source_rows,
            "_quality_code": "TIMESTAMP_INVALID",
            "_quality_reason": IMAGE_RULE_LABELS["TIMESTAMP_INVALID"],
            "timestamp": pd.NaT,
        }
    )
    source = pd.DataFrame({"timestamp": [f"fecha incorrecta {row}" for row in source_rows]})
    excluded_event = pd.DataFrame(
        {
            "_source_file": ["deployments.csv"],
            "_source_row": [12],
            "_quality_code": ["DEPLOYMENT_DATE_INVALID"],
            "_quality_reason": [DEPLOYMENT_RULE_LABELS["DEPLOYMENT_DATE_INVALID"]],
        },
        index=[10],
    )
    summary = DataSummaryDialog(
        "2003750 - DCT_Monitoreo Participativo / Río Claro",
        quality,
        indicators,
        excluded_images=excluded,
        excluded_deployments=excluded_event,
        source_images=source,
        source_deployments=pd.DataFrame({"start_date": ["fecha de prueba"]}, index=[10]),
        image_filename="images_1.csv",
    )
    assert summary.windowFlags() & Qt.WindowMaximizeButtonHint
    assert not summary.windowFlags() & Qt.WindowContextHelpButtonHint
    table = summary.findChild(CopyableTableWidget)
    assert table is not None and table.textElideMode() == Qt.ElideNone
    assert table.rowCount() == 2
    sample = int(table.item(0, 1).text())
    assert sample in source_rows
    assert table.item(0, 2).text().startswith(IMAGE_RULE_LABELS["TIMESTAMP_INVALID"])
    assert f"fecha incorrecta {sample}»" in table.item(0, 2).text()
    assert table.item(0, 3).text() == "15"
    assert table.item(1, 0).text() == "deployments.csv"
    assert table.item(1, 1).text() == "12"

    buttons = {button.text(): button for button in summary.findChildren(QPushButton)}
    criteria_dialogs = []

    def capture_dialog(dialog):
        criteria_dialogs.append(dialog)

    with patch("humboldt_viz.dialogs.QDialog.exec_", new=capture_dialog):
        buttons["Conocer criterios de exclusión…"].click()
        guide = "\n".join(
            browser.toPlainText() for browser in criteria_dialogs[0].findChildren(QTextBrowser)
        )
        assert guide.count("Ejemplo.") == len(IMAGE_RULE_LABELS) + len(DEPLOYMENT_RULE_LABELS)
        assert all(label in guide for label in (*IMAGE_RULE_LABELS.values(), *DEPLOYMENT_RULE_LABELS.values()))
        assert "images_1.csv" in guide and "deployments.csv" in guide
        assert "scientific_name" not in guide

    with TemporaryDirectory() as directory:
        base = Path(directory)
        with patch(
            "humboldt_viz.dialogs.QFileDialog.getSaveFileName",
            side_effect=[(str(base / "indicadores"), ""), (str(base / "exclusiones.csv"), "")],
        ) as save_dialog:
            buttons["Exportar indicadores (CSV)…"].click()
            buttons["Descargar el detalle de las exclusiones"].click()
        suggestions = [Path(call.args[2]) for call in save_dialog.call_args_list]
        assert [path.name for path in suggestions] == [
            "WIsualization_Indicadores_2003750_DCT_Monitoreo_Participativo_Río_Claro.csv",
            "WIsualization_Exclusiones_2003750_DCT_Monitoreo_Participativo_Río_Claro.csv",
        ]
        documents = QStandardPaths.writableLocation(QStandardPaths.DocumentsLocation)
        expected_directory = Path(documents) if documents and Path(documents).is_dir() else Path.home()
        downloads = QStandardPaths.writableLocation(QStandardPaths.DownloadLocation)
        if downloads and Path(downloads).is_dir():
            expected_directory = Path(downloads)
        assert all(path.parent == expected_directory for path in suggestions)
        metrics_file = base / "indicadores.csv"
        exclusions_file = base / "exclusiones.csv"
        for path in (metrics_file, exclusions_file):
            assert path.read_bytes().startswith(codecs.BOM_UTF8)
        with metrics_file.open(encoding="utf-8-sig", newline="") as stream:
            metrics = list(csv.DictReader(stream, delimiter=";"))
        assert len(metrics) == 15
        assert {row["Proyecto"] for row in metrics} == {
            "2003750 - DCT_Monitoreo Participativo / Río Claro"
        }
        assert next(row["Valor"] for row in metrics if row["Indicador"] == "Hill q=1 - exp. Shannon") == "1,25"
        with exclusions_file.open(encoding="utf-8-sig", newline="") as stream:
            rows = list(csv.DictReader(stream, delimiter=";"))
        assert len(rows) == len(source_rows) + 1
        for row, source_row in zip(rows, source_rows):
            assert row["Archivo fuente WI"] == "images_1.csv"
            assert row["Fila del CSV"] == str(source_row)
            assert row["timestamp"] == f"fecha incorrecta {source_row}"
            assert row["Motivo"] == IMAGE_RULE_LABELS["TIMESTAMP_INVALID"]
            assert "Cantidad" not in row and "Componente" not in row
        assert rows[-1]["Archivo fuente WI"] == "deployments.csv"
        assert rows[-1]["Fila del CSV"] == "12"
        assert rows[-1]["start_date"] == "fecha de prueba"

    species_dialog.close()
    station_dialog.close()
    summary.close()
    app.processEvents()


def verify_operating_period_evidence() -> None:
    images = pd.DataFrame(
        [("1", "E1", "A a", "2025-02-10", "images_1.csv", 8)],
        columns=["project_id", "deployment_id", "scientific_name", "timestamp", "_source_file", "_source_row"],
    )
    deployments = pd.DataFrame(
        [
            ("1", "E1", "2025-03-01", "2025-03-20"),
            ("1", "E1", "2025-01-01", "2025-01-20"),
            ("1", "E1", "2025-02-20", "2025-02-01"),
            ("2", "E1", "2025-02-01", "2025-02-20"),
        ],
        columns=["project_id", "deployment_id", "start_date", "end_date"],
    )
    quality = evaluate_data_quality(images, deployments)
    details = exclusion_details(quality.excluded_images, images)
    [example] = summarize_exclusions(
        details, IMAGE_EVIDENCE, included_deployments=quality.included_deployments
    )
    assert example[1] == "8"
    assert "timestamp: «2025-02-10»" in example[2]
    assert example[2].endswith(
        "Fechas de operación: 01/01/2025 a 20/01/2025; 01/03/2025 a 20/03/2025."
    )


def verify_season_selection_limit() -> None:
    seasons = tuple(
        Season(str(day), date(2025, 1, day), date(2025, 1, day)) for day in range(1, 7)
    )
    picker = SeasonSelectionDialog(seasons, ("1", "2", "3", "4", "5"))
    assert picker.apply_button.isEnabled()
    picker.entries.item(5).setCheckState(Qt.Checked)
    assert not picker.apply_button.isEnabled()
    picker.entries.item(0).setCheckState(Qt.Unchecked)
    assert picker.apply_button.isEnabled()
    assert picker.selected_names() == ("2", "3", "4", "5", "6")
    picker.close()


def verify_season_effort_and_source(app: QApplication) -> None:
    _, deployments = synthetic_data()
    deployments["start_date"] = pd.to_datetime(deployments["start_date"])
    deployments["end_date"] = pd.to_datetime(deployments["end_date"])
    deployments["subproject_name"] = ["Campaña de origen", "Campaña de origen", pd.NA]
    originals = original_seasons(deployments)
    assert originals == (Season("Campaña de origen", date(2025, 1, 1), date(2025, 1, 20), "Campaña de origen"),)

    edited = Season("Primera", date(2025, 1, 4), date(2025, 1, 12), originals[0].source_name)
    validate_season(edited, list(originals), 0, deployments, project_bounds(deployments))
    sliced = seasonal_deployments(deployments, (edited,))
    assert sliced["deployment_id"].tolist() == ["D1", "D2"]
    assert sliced["subproject_name"].eq("Primera").all()
    assert (sliced["end_date"] - sliced["start_date"]).dt.days.add(1).sum() == 9
    assert deployments.loc[0, "subproject_name"] == "Campaña de origen"

    first = Season("Primera <campaña>", date(2025, 1, 1), date(2025, 1, 5))
    last = Season("Última campaña", date(2025, 1, 10), date(2025, 1, 20))
    overlap = Season("Propuesta", first.end, last.start)
    try:
        validate_season(overlap, [last, first], None, deployments, project_bounds(deployments))
    except ValueError as error:
        assert str(error).splitlines()[1:3] == [
            "• «Primera <campaña>» (01/01/2025 al 05/01/2025)",
            "• «Última campaña» (10/01/2025 al 20/01/2025)",
        ]
    else:
        raise AssertionError("Se aceptó un rango que comparte fechas con dos temporadas.")

    dialog = SeasonEditorDialog([first, last], (), project_bounds(deployments), deployments)
    dialog.show()
    dialog.resize(1000, 490)
    app.processEvents()
    actions = (dialog.new_button, dialog.remove_button, dialog.restore_button)
    assert len({button.y() for button in actions}) == 1
    assert [button.x() for button in actions] == sorted(button.x() for button in actions)
    dialog._new_entry()
    dialog.name.setText(overlap.name)
    dialog.start.setDate(QDate(overlap.start))
    dialog.end.setDate(QDate(overlap.end))
    assert not dialog._save_entry()
    app.processEvents()
    feedback = dialog.feedback
    assert feedback.height() >= feedback.heightForWidth(feedback.width())
    assert first.name in feedback.text() and last.name in feedback.text()
    dialog.close()


def verify_no_event_feedback(zip_path: Path, app: QApplication) -> None:
    archive = load_wildlife_insights_archive(zip_path)
    window = MainWindow()
    messages: list[str] = []
    with (
        patch(
            "humboldt_viz.ui_main.QMessageBox.critical",
            side_effect=lambda _parent, _title, message: messages.append(str(message)),
        ),
    ):
        window._on_data_loaded(archive, "ok")
        app.processEvents()
        assert "no tiene temporadas asignadas" in window._summary_dialog.season_message.text()
        for metric in ("occupancy", "diurnality", "relative_abundance"):
            window.cmb_grafica.setCurrentIndex(window.cmb_grafica.findData(metric))
            app.processEvents()
            assert window._last_plot_data["sampling_event"].eq("Todo el periodo").all()
            assert window.btn_export_data.isEnabled()
        assert not messages, messages

        start, end = window._season_bounds
        middle = start + (end - start) // 2

        def define_seasons(dialog):
            dialog.name.setText("Primera campaña")
            dialog.end.setDate(QDate(middle))
            assert dialog._save_entry()
            dialog._new_entry()
            dialog.name.setText("Segunda campaña")
            dialog.start.setDate(QDate(middle))
            assert not dialog._save_entry()
            assert "coincide con esta temporada" in dialog.feedback.text()
            assert f"«Primera campaña» ({start:%d/%m/%Y} al {middle:%d/%m/%Y})" in dialog.feedback.text()
            dialog.start.setDate(QDate(middle + timedelta(days=1)))
            dialog._apply()
            return dialog.result()

        with patch.object(SeasonEditorDialog, "exec_", new=define_seasons):
            window._summary_dialog.seasons_requested.emit()
        assert not window.btn_export_data.isEnabled()
        assert window._selected_seasons == ("Primera campaña", "Segunda campaña")
        for metric in ("occupancy", "diurnality", "relative_abundance"):
            window.cmb_grafica.setCurrentIndex(window.cmb_grafica.findData(metric))
            app.processEvents()
            assert window._last_plot_data["sampling_event"].unique().tolist() == [
                "Primera campaña", "Segunda campaña"
            ]
        assert not messages, messages

        def choose_one(dialog):
            dialog.entries.item(0).setCheckState(Qt.Unchecked)
            return dialog.Accepted

        with patch.object(SeasonSelectionDialog, "exec_", new=choose_one):
            window.btn_select_seasons.click()
        window._graficar()
        assert window._last_plot_data["sampling_event"].eq("Segunda campaña").all()

        def cancel_edit(dialog):
            dialog.entries.setCurrentRow(1)
            dialog.name.setText("Cambio descartado")
            assert dialog._save_entry()
            dialog.reject()
            return dialog.result()

        with patch.object(SeasonEditorDialog, "exec_", new=cancel_edit):
            window.btn_edit_seasons.click()
        assert window._selected_seasons == ("Segunda campaña",)
        assert window._defined_seasons()[1].name == "Segunda campaña"

        def edit_season(dialog):
            dialog.entries.setCurrentRow(1)
            dialog.name.setText("Campaña final")
            dialog.start.setDate(QDate(middle + timedelta(days=2)))
            dialog._apply()
            return dialog.result()

        with patch.object(SeasonEditorDialog, "exec_", new=edit_season):
            window.btn_edit_seasons.click()
        window._graficar()
        edited = window._last_plot_data.loc[window._last_plot_data["sampling_event"].eq("Campaña final")]
        assert not edited.empty
        assert edited["season_start"].eq(middle + timedelta(days=2)).all()
        assert edited["season_end"].eq(end).all()

        def restore_seasons(dialog):
            dialog._restore()
            dialog._apply()
            return dialog.result()

        with patch.object(SeasonEditorDialog, "exec_", new=restore_seasons):
            window.btn_edit_seasons.click()
        window._graficar()
        assert window._last_plot_data["sampling_event"].eq("Todo el periodo").all()
        assert "no tiene temporadas asignadas" in window._summary_dialog.season_message.text()
        assert archive.deployments["subproject_name"].isna().all()
    window.close()
    app.processEvents()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--no-events", type=Path)
    args = parser.parse_args()
    app = QApplication.instance() or QApplication([])
    verify_station_filter_and_colors()
    verify_dialogs(app)
    verify_operating_period_evidence()
    verify_season_selection_limit()
    verify_season_effort_and_source(app)
    if args.no_events:
        verify_no_event_feedback(args.no_events.resolve(), app)
    print("Verificación funcional: filtros por estación, diálogos, colores, mensajes y RAI.")


if __name__ == "__main__":
    main()
