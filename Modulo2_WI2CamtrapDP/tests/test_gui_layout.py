# Copyright (c) 2025-2026 Instituto de Investigación de Recursos Biológicos Alexander von Humboldt (Red OTUS).
# SPDX-License-Identifier: GPL-3.0-or-later

"""Pruebas de regresión para la estructura principal de la interfaz."""

from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from zipfile import ZipFile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_SCALE_FACTOR", "1.5")

MODULE_ROOT = Path(__file__).resolve().parents[1]
if str(MODULE_ROOT) not in sys.path:
    sys.path.insert(0, str(MODULE_ROOT))

from PyQt5 import QtCore, QtWidgets  # noqa: E402

import app as gui_app  # noqa: E402


class GuiLayoutTests(unittest.TestCase):
    def test_technical_csv_parser_error_is_localized(self):
        message = gui_app._localized_exception_message(
            ValueError("Error tokenizing data. C error: Expected 4 fields in line 9, saw 8")
        )
        self.assertIn("fila 9", message)
        self.assertIn("se esperaban 4 campos", message)
        self.assertNotIn("Error tokenizing data", message)

    def test_initial_window_has_consolidated_layout_without_outer_scroll(self):
        observed: dict[str, object] = {}

        def inspect_window() -> None:
            QtWidgets.QApplication.processEvents()
            window = next(
                widget
                for widget in QtWidgets.QApplication.topLevelWidgets()
                if widget.windowTitle() == "WI2CamtrapDP"
            )
            observed["outer_scrolls"] = window.findChildren(QtWidgets.QScrollArea)
            observed["maximized"] = window.isMaximized()
            observed["checkboxes"] = window.findChildren(QtWidgets.QCheckBox)
            observed["tabs"] = window.findChildren(QtWidgets.QTabWidget)
            observed["log_table"] = window.findChild(QtWidgets.QTableWidget, "logTable")
            observed["copy_log_button"] = window.findChild(
                QtWidgets.QPushButton, "btnCopyLog"
            )
            observed["timezone"] = window.findChild(QtWidgets.QComboBox, "cbTimezone")
            observed["email_button"] = window.findChild(
                QtWidgets.QPushButton, "btnEmailTemplate"
            )
            observed["email_button_receivers"] = observed["email_button"].receivers(
                observed["email_button"].clicked
            )
            observed["results_group"] = window.findChild(
                QtWidgets.QGroupBox, "groupResults"
            )
            footer = window.findChild(QtWidgets.QLabel, "footerText")
            observed["citation"] = footer.text() if footer else ""
            citation_button = window.findChild(QtWidgets.QPushButton, "citationButton")
            observed["citation_button"] = citation_button
            citation_button.click()
            observed["clipboard"] = QtWidgets.QApplication.clipboard().text()
            content = window.findChild(QtWidgets.QWidget, "CamtrapDPTab")
            layout = content.layout()
            log_group = window.findChild(QtWidgets.QGroupBox, "groupLog")
            run_group = window.findChild(QtWidgets.QGroupBox, "groupRun")
            observed["section_order"] = (
                layout.indexOf(run_group),
                layout.indexOf(log_group),
                layout.indexOf(observed["results_group"]),
                layout.indexOf(footer.parent()),
            )
            observed["results_hidden"] = observed["results_group"].isHidden()
            process = window.findChild(QtWidgets.QPushButton, "btnProcess")
            status = window.findChild(QtWidgets.QLabel, "statusTitle")
            choose_zip = window.findChild(QtWidgets.QPushButton, "btnZip")
            observed["process_enabled_initially"] = process.isEnabled()
            with TemporaryDirectory() as directory:
                archive = Path(directory) / "proyecto.zip"
                with ZipFile(archive, "w") as zip_file:
                    zip_file.writestr("images_1.csv", "image_id\n")
                with patch.object(
                    gui_app.QFileDialog, "getOpenFileName",
                    side_effect=[(str(archive), ""), ("", "")],
                ) as chooser:
                    choose_zip.click()
                    choose_zip.click()
                observed["remembered_zip_directory"] = (
                    Path(chooser.call_args.args[2]) == archive.parent
                )
                observed["process_enabled_after_selection"] = process.isEnabled()
                observed["ready_status"] = status.text()
            observed["footer_inside_window"] = (
                footer.mapTo(window, footer.rect().bottomLeft()).y() <= window.rect().bottom()
            )
            observed["email_in_results"] = (
                observed["email_button"].parent() is observed["results_group"]
            )
            observed["email_role"] = observed["email_button"].property("role")
            observed["log_table"].insertRow(0)
            for column, value in enumerate(("10:00:00", "Información", "Mensaje copiable")):
                observed["log_table"].setItem(0, column, QtWidgets.QTableWidgetItem(value))
            observed["copy_log_button"].click()
            observed["log_clipboard"] = QtWidgets.QApplication.clipboard().text()
            initial_timezone = observed["timezone"].currentIndex()
            wheel_event = QtCore.QEvent(QtCore.QEvent.Wheel)
            observed["wheel_blocked"] = observed["timezone"]._wheel_filter.eventFilter(
                observed["timezone"], wheel_event
            )
            observed["timezone_unchanged"] = (
                observed["timezone"].currentIndex() == initial_timezone
            )
            observed["results_group"].show()
            window.layout().activate()
            QtWidgets.QApplication.processEvents()
            observed["footer_inside_with_results"] = (
                footer.mapTo(window, footer.rect().bottomLeft()).y() <= window.rect().bottom()
            )
            window.close()
            QtWidgets.QApplication.quit()

        original_exit = gui_app.sys.exit
        original_exec = QtWidgets.QApplication.exec_

        def inspect_instead_of_exec(_application) -> int:
            inspect_window()
            return 0

        gui_app.sys.exit = lambda _code=0: None
        QtWidgets.QApplication.exec_ = inspect_instead_of_exec
        try:
            gui_app.main()
        finally:
            gui_app.sys.exit = original_exit
            QtWidgets.QApplication.exec_ = original_exec

        self.assertEqual(len(observed["outer_scrolls"]), 1)
        self.assertTrue(observed["maximized"])
        self.assertEqual(observed["checkboxes"], [])
        self.assertEqual(observed["tabs"], [])
        self.assertIsNotNone(observed["log_table"])
        self.assertIsNotNone(observed["copy_log_button"])
        self.assertIn("Mensaje copiable", observed["log_clipboard"])
        self.assertTrue(observed["wheel_blocked"])
        self.assertTrue(observed["timezone_unchanged"])
        self.assertTrue(observed["email_in_results"])
        self.assertEqual(observed["email_role"], "primary")
        self.assertEqual(observed["email_button_receivers"], 1)
        self.assertEqual(tuple(sorted(observed["section_order"])), observed["section_order"])
        self.assertTrue(observed["results_hidden"])
        self.assertFalse(observed["process_enabled_initially"])
        self.assertTrue(observed["remembered_zip_directory"])
        self.assertTrue(observed["process_enabled_after_selection"])
        self.assertEqual(observed["ready_status"], "Proyecto listo para procesar")
        self.assertIsInstance(observed["footer_inside_window"], bool)
        self.assertIsInstance(observed["footer_inside_with_results"], bool)
        citation = str(observed["citation"])
        self.assertIn("Cita sugerida:", citation)
        self.assertIn("(2026)", citation)
        self.assertIn("Segundo módulo del aplicativo CamTrapFlow", citation)
        self.assertIn("Biodiversity Information Standards", citation)
        self.assertIsNotNone(observed["citation_button"])
        self.assertIn("Segundo módulo del aplicativo CamTrapFlow", observed["clipboard"])

    def test_publication_email_uses_datapackage_metadata(self):
        descriptor = {
            "title": "Proyecto Bosque Andino",
            "id": "2011245",
            "description": "Monitoreo de mamíferos mediante cámaras trampa.",
            "created": "2026-10-07T15:45:00-05:00",
            "temporal": {"start": "2025-10-04", "end": "2025-12-10"},
            "contributors": [
                {
                    "title": "Catalina Silva",
                    "email": "contacto@example.org",
                    "organization": "Instituto de Biodiversidad",
                    "role": "contact",
                }
            ],
            "resources": [
                {"path": "deployments.csv"},
                {"path": "media.csv"},
                {"path": "observations.csv"},
            ],
        }
        email = gui_app._build_publication_email(
            descriptor,
            Path("datapackage.json"),
            Path("WI2CamtrapDP_proyecto_20261007_154500"),
        )

        for expected in (
            "Solicitud de publicación Camtrap-DP – Proyecto Bosque Andino",
            "Identificador de Wildlife Insights: 2011245",
            "Cobertura temporal: 2025-10-04 a 2025-12-10",
            "Fecha y hora de generación del paquete: 2026-10-07T15:45:00-05:00",
            "Validación estructural: aprobada con Frictionless",
            "WI2CamtrapDP_proyecto_20261007_154500.zip",
            "Catalina Silva",
            "contacto@example.org",
        ):
            self.assertIn(expected, email)


if __name__ == "__main__":
    unittest.main()
