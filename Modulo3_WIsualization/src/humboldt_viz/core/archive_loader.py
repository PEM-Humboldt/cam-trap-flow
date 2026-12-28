# Copyright (c) 2025-2026 Instituto de Investigación de Recursos Biológicos Alexander von Humboldt (Red OTUS).
# SPDX-License-Identifier: GPL-3.0-or-later

"""Carga validada de exportaciones de proyecto e iniciativa de Wildlife Insights."""

from __future__ import annotations

import re
import zipfile
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Callable

import pandas as pd

from .io_detect import leer_csv_desde_zip


ProgressCallback = Callable[[int, str], None]
IMAGE_FILE_PATTERN = re.compile(r"^images_(?P<project_id>\d+)\.csv$", re.IGNORECASE)
IMAGE_REQUIRED_COLUMNS = {"project_id", "deployment_id", "timestamp"}
DEPLOYMENT_REQUIRED_COLUMNS = {"project_id", "deployment_id", "start_date", "end_date"}


class ArchiveValidationError(ValueError):
    """Indica que el ZIP no cumple la estructura esperada de Wildlife Insights."""


@dataclass(frozen=True)
class ProjectDescriptor:
    """Metadatos necesarios para presentar un proyecto en la interfaz."""

    project_id: str
    name: str
    image_file: str
    image_rows: int
    deployment_rows: int

    @property
    def label(self) -> str:
        return f"{self.project_id} - {self.name}" if self.name else self.project_id


@dataclass
class WildlifeInsightsArchive:
    """Datos consolidados y trazables de una exportación de Wildlife Insights."""

    zip_path: Path
    archive_type: str
    images: pd.DataFrame
    deployments: pd.DataFrame
    projects: pd.DataFrame | None
    image_files: tuple[str, ...]
    deployment_file: str
    projects_file: str | None
    descriptors: tuple[ProjectDescriptor, ...]

    @property
    def project_ids(self) -> tuple[str, ...]:
        return tuple(descriptor.project_id for descriptor in self.descriptors)

    @property
    def is_initiative(self) -> bool:
        return self.archive_type == "initiative"

    def select_project(self, project_id: str) -> tuple[pd.DataFrame, pd.DataFrame]:
        """Devuelve copias de las imágenes y eventos de muestreo de un proyecto."""
        project_id = str(project_id).strip()
        if project_id not in self.project_ids:
            raise KeyError(f"El proyecto {project_id!r} no pertenece al archivo cargado.")

        images = self.images.loc[self.images["project_id"].eq(project_id)].copy()
        deployments = self.deployments.loc[
            self.deployments["project_id"].eq(project_id)
        ].copy()
        return images, deployments


def _csv_members_by_basename(members: list[str], basename: str) -> list[str]:
    expected = basename.casefold()
    return [member for member in members if PurePosixPath(member).name.casefold() == expected]


def _clean_identifier(series: pd.Series) -> pd.Series:
    cleaned = series.astype("string").str.strip()
    return cleaned.mask(cleaned.eq(""))


def _validate_columns(df: pd.DataFrame, required: set[str], display_name: str) -> None:
    missing = sorted(required.difference(map(str, df.columns)))
    if missing:
        raise ArchiveValidationError(
            f"El archivo {display_name} no contiene las columnas obligatorias: "
            f"{', '.join(missing)}."
        )


def _project_names(projects: pd.DataFrame | None) -> dict[str, str]:
    if projects is None or "project_id" not in projects.columns:
        return {}

    name_column = next(
        (column for column in ("project_name", "project_short_name") if column in projects.columns),
        None,
    )
    if name_column is None:
        return {}

    identifiers = _clean_identifier(projects["project_id"])
    names = projects[name_column].astype("string").str.strip()
    result: dict[str, str] = {}
    for project_id, name in zip(identifiers, names):
        if pd.notna(project_id) and pd.notna(name) and name:
            result.setdefault(str(project_id), str(name))
    return result


def load_wildlife_insights_archive(
    zip_path: str | Path,
    progress: ProgressCallback | None = None,
) -> WildlifeInsightsArchive:
    """Carga y consolida un ZIP de proyecto o iniciativa de Wildlife Insights.

    Solo se leen los archivos requeridos por el módulo: todos los
    ``images_<project_id>.csv``, un ``deployments.csv`` y, cuando está disponible,
    ``projects.csv``. Cada fila de imágenes conserva el archivo de origen.
    """
    path = Path(zip_path).expanduser().resolve()
    if not path.is_file():
        raise ArchiveValidationError(f"No se encontró el archivo ZIP: {path}")

    def report(percent: int, message: str) -> None:
        if progress is not None:
            progress(max(0, min(100, int(percent))), message)

    try:
        archive = zipfile.ZipFile(path, "r")
    except (OSError, zipfile.BadZipFile) as exc:
        raise ArchiveValidationError(
            "El archivo seleccionado no es un ZIP válido o está dañado."
        ) from exc

    with archive:
        members = [member for member in archive.namelist() if member.lower().endswith(".csv")]
        image_members = sorted(
            member
            for member in members
            if IMAGE_FILE_PATTERN.fullmatch(PurePosixPath(member).name)
        )
        deployment_members = _csv_members_by_basename(members, "deployments.csv")
        projects_members = _csv_members_by_basename(members, "projects.csv")

        if not image_members:
            raise ArchiveValidationError(
                "No se encontraron archivos images_<project_id>.csv en el ZIP. "
                "Seleccione una exportación de proyecto o iniciativa de Wildlife Insights."
            )
        if len(deployment_members) != 1:
            raise ArchiveValidationError(
                "La exportación debe contener exactamente un archivo deployments.csv; "
                f"se encontraron {len(deployment_members)}."
            )
        if len(projects_members) > 1:
            raise ArchiveValidationError(
                "La exportación contiene más de un projects.csv y su estructura es ambigua."
            )

        total_steps = len(image_members) + 1 + bool(projects_members)
        completed = 0
        image_frames: list[pd.DataFrame] = []
        image_file_by_project: dict[str, str] = {}

        for member in image_members:
            display_name = PurePosixPath(member).name
            report(completed * 100 / total_steps, f"Leyendo {display_name}")
            frame = leer_csv_desde_zip(archive, member)
            _validate_columns(frame, IMAGE_REQUIRED_COLUMNS, display_name)

            expected_id = IMAGE_FILE_PATTERN.fullmatch(display_name).group("project_id")
            project_ids = _clean_identifier(frame["project_id"])
            project_ids = project_ids.fillna(expected_id)
            distinct_ids = tuple(project_ids.dropna().unique())
            if distinct_ids != (expected_id,):
                raise ArchiveValidationError(
                    f"El archivo {display_name} debe contener únicamente el proyecto "
                    f"{expected_id}; se encontraron: {', '.join(map(str, distinct_ids)) or 'ninguno'}."
                )
            if expected_id in image_file_by_project:
                raise ArchiveValidationError(
                    f"El proyecto {expected_id} aparece en más de un archivo de imágenes."
                )

            frame = frame.copy()
            frame["project_id"] = project_ids.astype("string")
            frame["_source_file"] = display_name
            frame["_source_row"] = range(2, len(frame) + 2)
            image_frames.append(frame)
            image_file_by_project[expected_id] = display_name
            completed += 1

        deployment_member = deployment_members[0]
        report(completed * 100 / total_steps, "Leyendo deployments.csv")
        deployments = leer_csv_desde_zip(archive, deployment_member)
        _validate_columns(deployments, DEPLOYMENT_REQUIRED_COLUMNS, "deployments.csv")
        deployments = deployments.copy()
        deployments["project_id"] = _clean_identifier(deployments["project_id"])
        deployments["_source_file"] = PurePosixPath(deployment_member).name
        deployments["_source_row"] = range(2, len(deployments) + 2)
        completed += 1

        projects = None
        projects_member = projects_members[0] if projects_members else None
        if projects_member:
            report(completed * 100 / total_steps, "Leyendo projects.csv")
            projects = leer_csv_desde_zip(archive, projects_member)
            if "project_id" not in projects.columns:
                raise ArchiveValidationError(
                    "El archivo projects.csv no contiene la columna project_id."
                )
            projects = projects.copy()
            projects["project_id"] = _clean_identifier(projects["project_id"])
            projects["_source_file"] = PurePosixPath(projects_member).name
            projects["_source_row"] = range(2, len(projects) + 2)

    images = pd.concat(image_frames, ignore_index=True, sort=False)
    image_project_ids = set(image_file_by_project)
    deployment_project_ids = set(deployments["project_id"].dropna().astype(str))
    missing_deployments = sorted(image_project_ids.difference(deployment_project_ids))
    if missing_deployments:
        raise ArchiveValidationError(
            "No se encontraron eventos de muestreo para los proyectos: "
            f"{', '.join(missing_deployments)}."
        )

    names = _project_names(projects)
    descriptors = tuple(
        ProjectDescriptor(
            project_id=project_id,
            name=names.get(project_id, ""),
            image_file=image_file_by_project[project_id],
            image_rows=int(images["project_id"].eq(project_id).sum()),
            deployment_rows=int(deployments["project_id"].eq(project_id).sum()),
        )
        for project_id in sorted(image_project_ids, key=lambda value: (int(value), value))
    )
    report(100, "Exportación validada y consolidada")

    return WildlifeInsightsArchive(
        zip_path=path,
        archive_type="initiative" if len(descriptors) > 1 else "project",
        images=images,
        deployments=deployments,
        projects=projects,
        image_files=tuple(image_members),
        deployment_file=deployment_member,
        projects_file=projects_member,
        descriptors=descriptors,
    )
