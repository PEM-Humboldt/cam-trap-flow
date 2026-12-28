# Copyright (c) 2025-2026 Instituto de Investigación de Recursos Biológicos Alexander von Humboldt (Red OTUS).
# SPDX-License-Identifier: GPL-3.0-or-later

"""Pruebas de lectura defensiva de exportaciones ZIP de Wildlife Insights."""

from __future__ import annotations

import tempfile
import unittest
import zipfile
import sys
from pathlib import Path

MODULE_ROOT = Path(__file__).resolve().parents[1]
if str(MODULE_ROOT) not in sys.path:
    sys.path.insert(0, str(MODULE_ROOT))

import pandas as pd

from camtrapdp.processor import _load_csv_from_zip, _validate_project_metadata


class ZipInputTests(unittest.TestCase):
    def _create_zip(self, files: dict[str, bytes]) -> Path:
        temporary = tempfile.TemporaryDirectory(
            prefix=".wi2camtrapdp_unit_",
            dir=MODULE_ROOT,
        )
        self.addCleanup(temporary.cleanup)
        path = Path(temporary.name) / "input.zip"
        with zipfile.ZipFile(path, "w") as archive:
            for name, content in files.items():
                archive.writestr(name, content)
        return path

    def test_reads_utf8_bom_inside_nested_folder(self) -> None:
        path = self._create_zip({
            "export/folder/projects.csv": "project_name\nPáramo\n".encode("utf-8-sig")
        })
        with zipfile.ZipFile(path) as archive:
            frame = _load_csv_from_zip(archive, "projects")
        self.assertEqual(frame.loc[0, "project_name"], "Páramo")

    def test_reads_windows_1252(self) -> None:
        path = self._create_zip({
            "export/cameras.csv": "camera_name\nCámara cañón\n".encode("cp1252")
        })
        with zipfile.ZipFile(path) as archive:
            frame = _load_csv_from_zip(archive, "cameras")
        self.assertEqual(frame.loc[0, "camera_name"], "Cámara cañón")

    def test_rejects_missing_required_csv(self) -> None:
        path = self._create_zip({"export/other.csv": b"value\n1\n"})
        with zipfile.ZipFile(path) as archive:
            with self.assertRaisesRegex(ValueError, "archivo requerido"):
                _load_csv_from_zip(archive, "deployments")

    def test_rejects_multiple_image_tables(self) -> None:
        path = self._create_zip({
            "export/images_1.csv": b"id\n1\n",
            "export/images_2.csv": b"id\n2\n",
        })
        with zipfile.ZipFile(path) as archive:
            with self.assertRaisesRegex(ValueError, "varios archivos"):
                _load_csv_from_zip(archive, "images")

    def test_reports_malformed_csv_in_spanish_with_row_location(self) -> None:
        path = self._create_zip({
            "export/images_1.csv": b"a,b\n1,2\n3,4,5\n",
        })
        with zipfile.ZipFile(path) as archive:
            with self.assertRaisesRegex(ValueError, "fila CSV 3") as caught:
                _load_csv_from_zip(archive, "images")
        message = str(caught.exception)
        self.assertIn("se esperaban 2 campos", message.lower())
        self.assertNotIn("Error tokenizing data", message)

    def test_required_project_metadata_identifies_file_column_and_row(self) -> None:
        projects = pd.DataFrame({
            "project_id": ["123"],
            "project_name": ["Proyecto"],
            "project_objectives": ["Objetivo"],
            "project_admin": ["Responsable"],
            "project_admin_email": [""],
        })
        logs: list[str] = []
        with self.assertRaisesRegex(RuntimeError, "VALIDACIÓN DE METADATOS FALLIDA"):
            _validate_project_metadata(projects, "projects.csv", logger=logs.append)
        joined = "\n".join(logs)
        self.assertIn("projects.csv", joined)
        self.assertIn("project_admin_email", joined)
        self.assertIn("project_admin_organization", joined)
        self.assertIn("fila CSV: 2", joined)


if __name__ == "__main__":
    unittest.main()
