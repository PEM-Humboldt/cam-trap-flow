# Copyright (c) 2025-2026 Instituto de Investigación de Recursos Biológicos Alexander von Humboldt (Red OTUS).
# SPDX-License-Identifier: GPL-3.0-or-later

"""Pruebas de las coberturas aditivas del descriptor de WI2CamtrapDP."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

import pandas as pd

MODULE_ROOT = Path(__file__).resolve().parents[1]
if str(MODULE_ROOT) not in sys.path:
    sys.path.insert(0, str(MODULE_ROOT))

from camtrapdp.processor import (  # noqa: E402
    _build_datapackage_min,
    _build_spatial_coverage,
    _build_taxonomic_coverage,
    _build_temporal_coverage,
)
from camtrapdp.validator import validate_coverage_metadata  # noqa: E402


class CoverageMetadataTests(unittest.TestCase):
    def setUp(self) -> None:
        self.deployments = pd.DataFrame({
            "deploymentID": ["d1", "d2"],
            "latitude": [4.5, 5.25],
            "longitude": [-76.5, -75.0],
            "deploymentStart": [
                "2025-01-03T05:00:00Z",
                "2025-02-01T05:00:00Z",
            ],
            "deploymentEnd": [
                "2025-01-20T05:00:00Z",
                "2025-03-08T05:00:00Z",
            ],
        })

    def test_spatial_coverage_uses_coordinate_bounds(self) -> None:
        spatial = _build_spatial_coverage(self.deployments)

        self.assertEqual(spatial["type"], "Polygon")
        self.assertEqual(spatial["bbox"], [-76.5, 4.5, -75.0, 5.25])
        self.assertEqual(spatial["coordinates"][0][0], [-76.5, 4.5])
        self.assertEqual(spatial["coordinates"][0][-1], [-76.5, 4.5])

    def test_single_location_uses_geojson_point(self) -> None:
        spatial = _build_spatial_coverage(self.deployments.iloc[[0]])

        self.assertEqual(spatial["type"], "Point")
        self.assertEqual(spatial["coordinates"], [-76.5, 4.5])

    def test_temporal_coverage_uses_outer_dates(self) -> None:
        self.assertEqual(
            _build_temporal_coverage(self.deployments),
            {"start": "2025-01-03", "end": "2025-03-08"},
        )

    def test_taxonomic_coverage_is_unique_and_deterministic(self) -> None:
        observations = pd.DataFrame({
            "scientificName": [
                "Dasyprocta punctata",
                "blank",
                "Cuniculus paca",
                "Dasyprocta punctata",
                pd.NA,
            ]
        })

        self.assertEqual(
            _build_taxonomic_coverage(observations),
            [
                {"scientificName": "Cuniculus paca"},
                {"scientificName": "Dasyprocta punctata"},
            ],
        )

    def test_existing_sib_contract_is_preserved(self) -> None:
        media = pd.DataFrame({"mediaID": ["m1"]})
        observations = pd.DataFrame({"scientificName": ["Cuniculus paca"]})
        projects = pd.DataFrame({
            "project_id": ["p1"],
            "project_name": ["Proyecto de prueba"],
            "project_objectives": ["Objetivo"],
            "project_admin": ["Nombre Apellido"],
            "project_admin_email": ["correo@example.org"],
            "project_admin_organization": ["Organización"],
            "data_citation": ["Citación"],
            "metadata_license": ["CC-BY"],
            "image_license": ["CC-BY-NC"],
            "project_sensor_method": ["Sensor detection"],
            "project_sensor_layout": ["Systematic"],
            "project_type": ["Image"],
            "project_individual_animals": ["No"],
        })

        descriptor = _build_datapackage_min(
            work_dir=Path("."),
            dep_df=self.deployments,
            med_df=media,
            obs_df=observations,
            projects=projects,
            schema_paths=None,
        )

        self.assertEqual(descriptor["profile"], "tabular-data-package")
        self.assertEqual(descriptor["project"]["captureMethod"], ["Sensor detection"])
        self.assertEqual(descriptor["project"]["observationLevel"], ["media"])
        self.assertEqual(descriptor["licenses"][0]["name"], "CC-BY-4.0")
        self.assertEqual(descriptor["licenses"][1]["name"], "CC-BY-NC-4.0")
        self.assertIn("spatial", descriptor)
        self.assertIn("temporal", descriptor)
        self.assertIn("taxonomic", descriptor)
        self.assertEqual(validate_coverage_metadata(descriptor), (True, []))

    def test_invalid_coverages_are_reported(self) -> None:
        valid, errors = validate_coverage_metadata({
            "spatial": {"type": "Polygon", "bbox": [10, 5, 0, 4]},
            "temporal": {"start": "2025-12-01", "end": "2025-01-01"},
            "taxonomic": [
                {"scientificName": "Cuniculus paca"},
                {"scientificName": "Cuniculus paca"},
            ],
        })

        self.assertFalse(valid)
        self.assertGreaterEqual(len(errors), 3)


if __name__ == "__main__":
    unittest.main()
