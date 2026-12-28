# Copyright (c) 2025-2026 Instituto de Investigación de Recursos Biológicos Alexander von Humboldt (Red OTUS).
# SPDX-License-Identifier: GPL-3.0-or-later

"""Pruebas de compatibilidad y normalización para Frictionless 5.x."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

import pandas as pd

MODULE_ROOT = Path(__file__).resolve().parents[1]
if str(MODULE_ROOT) not in sys.path:
    sys.path.insert(0, str(MODULE_ROOT))

from camtrapdp.processor import (  # noqa: E402
    _frictionless_report_messages,
    _normalize_camtrap_sex,
)
from camtrapdp.validator import validate_datapackage  # noqa: E402


class FrictionlessCompatibilityTests(unittest.TestCase):
    def test_validates_resources_with_hash_in_directory_name(self):
        with tempfile.TemporaryDirectory(prefix="validación # ") as directory:
            root = Path(directory)
            resource = root / "records.csv"
            resource.write_text("id\n1\n", encoding="utf-8")
            descriptor = root / "datapackage.json"
            descriptor.write_text(json.dumps({
                "resources": [{
                    "name": "records",
                    "path": resource.name,
                    "schema": {"fields": [{"name": "id", "type": "integer"}]},
                }]
            }), encoding="utf-8")

            valid, report = validate_datapackage(str(descriptor))
            self.assertTrue(valid, str(report))

            resource.write_text("id\ntexto\n", encoding="utf-8")
            valid, report = validate_datapackage(str(descriptor))
            self.assertFalse(valid)
            self.assertTrue(report.tasks[0].errors)

    def test_report_task_without_resource_produces_actionable_message(self):
        error = SimpleNamespace(
            type="constraint-error",
            note="constraint enum is ['female', 'male']",
            field_name="sex",
            row_number=31601,
            cell="unknown",
        )
        task = SimpleNamespace(
            name="observations",
            place="observations.csv",
            errors=[error],
        )
        report = SimpleNamespace(tasks=[task])

        self.assertEqual(
            _frictionless_report_messages(report),
            [
                "observations: incumplimiento de restricción (columna=sex, fila=31601, "
                "valor='unknown') · el valor debe pertenecer a ['female', 'male']"
            ],
        )

    def test_unknown_sex_is_empty_but_supported_values_are_preserved(self):
        self.assertTrue(pd.isna(_normalize_camtrap_sex("unknown")))
        self.assertTrue(pd.isna(_normalize_camtrap_sex("")))
        self.assertTrue(pd.isna(_normalize_camtrap_sex(pd.NA)))
        self.assertEqual(_normalize_camtrap_sex(" Female "), "female")
        self.assertEqual(_normalize_camtrap_sex("MALE"), "male")


if __name__ == "__main__":
    unittest.main()
