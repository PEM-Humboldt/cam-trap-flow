# Copyright (c) 2025-2026 Instituto de Investigación de Recursos Biológicos Alexander von Humboldt (Red OTUS).
# SPDX-License-Identifier: GPL-3.0-or-later

"""Pruebas para diagnósticos accionables de identificaciones incompletas."""

from __future__ import annotations

import sys
import os
import tempfile
import unittest
import zipfile
from pathlib import Path

MODULE_ROOT = Path(__file__).resolve().parents[1]
if str(MODULE_ROOT) not in sys.path:
    sys.path.insert(0, str(MODULE_ROOT))

import pandas as pd  # noqa: E402

from camtrapdp.processor import (  # noqa: E402
    _apply_image_record_quality_policy,
    _apply_normalized_record_quality_policy,
    process_zip,
)


class TaxonomyDiagnosticTests(unittest.TestCase):
    def test_no_cv_result_reports_source_file_columns_and_csv_rows(self):
        with tempfile.TemporaryDirectory(dir=MODULE_ROOT) as temporary:
            root = Path(temporary)
            source_zip = root / "project-123_data.zip"
            output_root = root / "results"
            logs: list[str] = []
            with zipfile.ZipFile(source_zip, "w") as archive:
                archive.writestr(
                    "export/projects.csv",
                    "project_id,project_name,project_objectives,project_admin,"
                    "project_admin_email,project_admin_organization\n"
                    "123,Proyecto prueba,Objetivo,Responsable,correo@example.org,Organización\n",
                )
                archive.writestr("export/cameras.csv", "camera_id\nCAM-01\n")
                archive.writestr("export/deployments.csv", "deployment_id\nDEP-01\n")
                archive.writestr(
                    "export/images_123.csv",
                    "filename,deployment_id,timestamp,location,common_name,genus,species,family,order\n"
                    "uno.jpg,DEP-01,2026-01-01 10:00:00,uno.jpg,No CV Result,Puma,concolor,Felidae,Carnivora\n"
                    "dos.jpg,DEP-01,2026-01-01 10:01:00,dos.jpg,No CV Result,No CV Result,concolor,Felidae,Carnivora\n",
                )

            with self.assertRaisesRegex(RuntimeError, "VALIDACIÓN DE REGISTROS FALLIDA") as caught:
                process_zip(
                    source_zip,
                    output_root,
                    logger=logs.append,
                    report_progress=lambda *_args: None,
                    validate=False,
                    make_zip=False,
                )

            joined = "\n".join(logs)
            self.assertIn("images_123.csv", joined)
            self.assertIn("'No CV Result' en 'common_name' · filas CSV: 2–3", joined)
            self.assertIn("'No CV Result' en 'genus' · filas CSV: 3", joined)
            self.assertIn("supera el límite", str(caught.exception))
            self.assertFalse(output_root.exists() and any(output_root.iterdir()))

    def test_excludes_problem_rows_when_they_do_not_exceed_twenty_percent(self):
        images = pd.DataFrame({
            "deployment_id": ["DEP-01"] * 10,
            "timestamp": [f"2026-01-01 10:{minute:02d}:00" for minute in range(10)],
            "location": [f"image-{index}.jpg" for index in range(10)],
            "common_name": ["No CV Result"] + ["Puma"] * 9,
            "genus": ["Puma"] * 10,
            "species": ["concolor"] * 10,
        })
        logs: list[str] = []

        filtered, excluded = _apply_image_record_quality_policy(
            images,
            "images_123.csv",
            logger=logs.append,
        )

        self.assertEqual(excluded, 1)
        self.assertEqual(len(filtered), 9)
        self.assertIn("fila", "\n".join(logs).lower())
        self.assertIn("La conversión continuará", "\n".join(logs))

    def test_invalid_timestamp_is_excluded_using_the_original_csv_row(self):
        images = pd.DataFrame({
            "deployment_id": ["DEP-01"] * 10,
            "timestamp_iso": [pd.NA] + ["2026-01-01T15:00:00Z"] * 9,
            "_source_csv_row": range(2, 12),
        })
        logs: list[str] = []
        filtered, excluded = _apply_normalized_record_quality_policy(
            images,
            "images_123.csv",
            original_total=10,
            already_excluded=0,
            valid_deployments={"DEP-01"},
            logger=logs.append,
        )
        self.assertEqual(excluded, 1)
        self.assertEqual(len(filtered), 9)
        self.assertIn("filas CSV: 2", "\n".join(logs))

    @unittest.skipUnless(
        os.environ.get("WI2CAMTRAPDP_NO_CV_ZIP"),
        "Se requiere la ruta externa del ZIP real con No CV Result.",
    )
    def test_real_no_cv_export_excludes_rows_and_completes(self):
        source_zip = Path(os.environ["WI2CAMTRAPDP_NO_CV_ZIP"])
        self.assertTrue(source_zip.is_file())
        logs: list[str] = []
        with tempfile.TemporaryDirectory(dir=MODULE_ROOT) as temporary:
            output_root = Path(temporary) / "results"
            work_dir = Path(process_zip(
                source_zip,
                output_root,
                logger=logs.append,
                report_progress=lambda *_args: None,
                validate=True,
                make_zip=True,
            ))
            self.assertTrue((work_dir / "output" / "datapackage.json").is_file())

        joined = "\n".join(logs)
        self.assertIn("images_2008512.csv", joined)
        self.assertRegex(joined, r"filas CSV: [0-9]")
        self.assertIn("Se excluyeron 8", joined)
        self.assertIn("Registros utilizados", joined)


if __name__ == "__main__":
    unittest.main()
