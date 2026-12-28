# Copyright (c) 2025-2026 Instituto de Investigación de Recursos Biológicos Alexander von Humboldt (Red OTUS).
# SPDX-License-Identifier: GPL-3.0-or-later

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

MODULE_ROOT = str(Path(__file__).resolve().parents[1])
if MODULE_ROOT not in sys.path:
    sys.path.insert(0, MODULE_ROOT)

from PyQt5.QtWidgets import QApplication, QLabel, QPushButton

from app.processor import ProcessingResult
from app.ui import VideoProcessorWindow


class CompletionStateTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication(sys.argv[:1])

    def test_cancelled_result_has_no_output_action_and_clear_is_available(self):
        window = VideoProcessorWindow()
        window.output_path = Path("output-that-does-not-exist")
        result = ProcessingResult(
            status="cancelled",
            videos_found=1,
            videos_attempted=1,
            images_generated=0,
            output_removed=True,
        )

        with patch("app.ui.QMessageBox.information") as dialog:
            window.finish_processing(result)

        self.assertFalse(window.btn_open_out.isEnabled())
        self.assertTrue(window.btn_clear.isEnabled())
        self.assertEqual(window.progress.value(), 0)
        self.assertTrue(dialog.called)
        messages = [
            window.log_table.item(row, 2).text()
            for row in range(window.log_table.rowCount())
            if window.log_table.item(row, 2) is not None
        ]
        self.assertTrue(any("No se conservaron imágenes" in message for message in messages))
        window.close()

    def test_initial_view_exposes_clear_state_and_accessible_controls(self):
        window = VideoProcessorWindow()

        self.assertEqual(window.status_card.property("state"), "idle")
        self.assertEqual(window.status_title.text(), "Listo para comenzar")
        self.assertIn("Ningún proyecto", window.project_label.text())
        self.assertTrue(window.btn_select.accessibleName())
        self.assertTrue(window.offset_selector.accessibleName())
        self.assertTrue(window.progress.accessibleName())
        self.assertTrue(window.log_table.accessibleName())
        formats_label = window.findChild(QLabel, "formatsLabel")
        self.assertEqual(formats_label.text(), "Formatos validados\n.MP4 · .MOV · .AVI")
        self.assertIn("sin validación de campo", formats_label.toolTip())
        footer_labels = window.findChildren(QLabel, "footerText")
        self.assertTrue(any("Cita sugerida:" in label.text() for label in footer_labels))
        self.assertTrue(any("Diaz-Pulido" in label.text() for label in footer_labels))
        citation = next(label.text() for label in footer_labels if "Cita sugerida:" in label.text())
        self.assertIn("(2026)", citation)
        self.assertIn("v1.1.0", citation)
        self.assertIn("Primer módulo del aplicativo CamTrapFlow", citation)
        self.assertIn("creación de proyectos de fototrampeo", citation)
        copy_button = window.findChild(QPushButton, "citationButton")
        self.assertIsNotNone(copy_button)
        copy_button.click()
        self.assertIn("Primer módulo del aplicativo CamTrapFlow", self.app.clipboard().text())
        window.close()

    def test_interval_selector_preserves_half_second_option_and_explains_it(self):
        window = VideoProcessorWindow()

        self.assertEqual(window.offset_selector.currentData(), 1.0)
        window.offset_selector.setCurrentIndex(0)
        self.assertEqual(window.offset_selector.currentData(), 0.5)
        self.assertIn("2 imágenes por segundo", window.offset_hint.text())
        window.close()

    def test_valid_project_selection_updates_summary_and_ready_state(self):
        window = VideoProcessorWindow()
        with tempfile.TemporaryDirectory() as temp_dir:
            project = Path(temp_dir) / "Proyecto_real"
            project.mkdir()
            (project / "camara.MP4").touch()

            with patch("app.ui.QFileDialog.getExistingDirectory", return_value=str(project)):
                window.select_folder()

            self.assertEqual(window.status_card.property("state"), "ready")
            self.assertEqual(window.project_label.text(), "Proyecto_real")
            self.assertIn("1 video compatible", window.project_detail.text())
            self.assertTrue(window.btn_start.isEnabled())
        window.close()

    def test_additional_format_is_accepted_with_validation_warning(self):
        window = VideoProcessorWindow()
        with tempfile.TemporaryDirectory() as temp_dir:
            project = Path(temp_dir) / "Proyecto_mkv"
            project.mkdir()
            (project / "camara.MKV").touch()

            with patch("app.ui.QFileDialog.getExistingDirectory", return_value=str(project)):
                window.select_folder()

            messages = [
                window.log_table.item(row, 2).text()
                for row in range(window.log_table.rowCount())
                if window.log_table.item(row, 2) is not None
            ]
            self.assertTrue(window.btn_start.isEnabled())
            self.assertTrue(any("aún no han sido validados" in message for message in messages))
        window.close()

    def test_successful_result_is_visible_without_reading_the_log(self):
        window = VideoProcessorWindow()
        with tempfile.TemporaryDirectory() as temp_dir:
            window.output_path = Path(temp_dir)
            result = ProcessingResult(
                status="success",
                videos_found=2,
                videos_attempted=2,
                videos_succeeded=2,
                images_generated=14,
            )

            window.finish_processing(result)

            self.assertEqual(window.status_card.property("state"), "success")
            self.assertEqual(window.status_title.text(), "Procesamiento completado")
            self.assertIn("14 imágenes", window.status_detail.text())
            self.assertTrue(window.btn_open_out.isEnabled())
            self.assertEqual(window.progress.value(), 100)
        window.close()

    def test_close_during_processing_can_keep_the_batch_running(self):
        window = VideoProcessorWindow()
        window.thread = MagicMock()
        window.thread.isRunning.return_value = True
        window.worker = MagicMock()
        event = MagicMock()

        with patch.object(window, "_confirm_close_during_processing", return_value=False):
            window.closeEvent(event)

        event.ignore.assert_called_once()
        event.accept.assert_not_called()
        window.worker.request_cancel.assert_not_called()
        self.assertFalse(window._close_requested)

        window.thread = None
        window.worker = None
        window.close()

    def test_confirmed_close_requests_cancel_and_waits_for_thread(self):
        window = VideoProcessorWindow()
        window.thread = MagicMock()
        window.thread.isRunning.return_value = True
        window.worker = MagicMock()
        event = MagicMock()

        with patch.object(window, "_confirm_close_during_processing", return_value=True):
            window.closeEvent(event)

        event.ignore.assert_called_once()
        event.accept.assert_not_called()
        window.worker.request_cancel.assert_called_once()
        self.assertTrue(window._close_requested)
        self.assertFalse(window.isEnabled())

        window.thread = None
        window.worker = None
        window._close_requested = False
        window.setEnabled(True)
        window.close()

    def test_requested_close_finishes_only_after_thread_stops(self):
        window = VideoProcessorWindow()
        window._close_requested = True

        with patch.object(window, "close") as close:
            window._on_thread_finished()

        close.assert_called_once()
        self.assertIsNone(window.thread)
        self.assertIsNone(window.worker)
        window._close_requested = False
        window.close()


if __name__ == "__main__":
    unittest.main()
