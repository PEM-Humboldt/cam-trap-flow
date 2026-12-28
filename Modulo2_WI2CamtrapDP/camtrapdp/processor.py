# Copyright (c) 2025-2026 Instituto de Investigación de Recursos Biológicos Alexander von Humboldt (Red OTUS).
# SPDX-License-Identifier: GPL-3.0-or-later

"""Conversión de una exportación de proyecto de Wildlife Insights a Camtrap DP."""

from __future__ import annotations

import io
import re
import json
import shutil
import zipfile
from pathlib import Path
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from typing import Callable

import pandas as pd
import numpy as np
import unicodedata

from .validator import _validate_descriptor, validate_coverage_metadata


class ProcessingCancelled(RuntimeError):
    """Indica que el usuario solicitó detener el procesamiento en curso."""


def _check_cancelled(is_cancelled: Callable[[], bool] | None) -> None:
    """Interrumpe el flujo en un punto seguro cuando existe una solicitud de cancelación."""
    if is_cancelled is not None and is_cancelled():
        raise ProcessingCancelled(
            "Procesamiento cancelado por el usuario. No se generaron archivos de salida. "
            "Seleccione «Preparar nueva conversión» para comenzar de nuevo."
        )

def _format_count(value: int) -> str:
    """Conteo con punto como separador de miles, por ejemplo 8.494."""
    return f"{int(value):,}".replace(",", ".")


def _format_percent(value: float) -> str:
    """Porcentaje con un decimal y coma decimal, por ejemplo 0,1 %."""
    return f"{value:.1f}".replace(".", ",") + " %"


def _log(logger, msg: str):
    """Emite un mensaje sin permitir que el callback interrumpa el proceso."""
    try:
        logger(str(msg))
    except Exception:
        pass


def _progress(cb, pct: int, msg: str = ""):
    """Informa el avance sin permitir que el callback interrumpa el proceso."""
    try:
        cb(int(pct), str(msg))
    except Exception:
        pass


def _format_csv_rows(rows: list[int]) -> str:
    """Resume números de fila consecutivos sin omitir ninguna posición."""
    ordered = sorted(set(int(row) for row in rows))
    if not ordered:
        return "ninguna"
    ranges: list[str] = []
    start = previous = ordered[0]
    for current in ordered[1:]:
        if current == previous + 1:
            previous = current
            continue
        ranges.append(str(start) if start == previous else f"{start}–{previous}")
        start = previous = current
    ranges.append(str(start) if start == previous else f"{start}–{previous}")
    return ", ".join(ranges)


PROJECT_METADATA_FIELDS = {
    "project_id": "identificador del proyecto",
    "project_name": "nombre del proyecto",
    "project_objectives": "objetivo o descripción del proyecto",
    "project_admin": "persona responsable",
    "project_admin_email": "correo de la persona responsable",
    "project_admin_organization": "organización responsable",
}


def _is_missing(value) -> bool:
    """Indica si un valor requerido está vacío o representa un nulo textual."""
    if pd.isna(value):
        return True
    return str(value).strip().lower() in {"", "nan", "none", "null"}


def _normalize_camera_tilts(deployments: pd.DataFrame, logger) -> pd.Series:
    """Convierte orientaciones a grados enteros y registra las que quedan vacías."""
    source = deployments.attrs.get("source_name", "deployments.csv")
    known_angles = {"parallel": 0, "pointed downward": -10}
    angles: list[int | None] = []
    # La tabla de despliegues conserva el orden de los registros del CSV.
    for row_number, (deployment_id, raw) in enumerate(
        zip(deployments["deployment_id"], deployments["sensor_orientation"]), start=2
    ):
        if _is_missing(raw):
            angles.append(None)
            continue

        value = str(raw).strip()
        if value.casefold() in known_angles:
            angles.append(known_angles[value.casefold()])
            continue

        try:
            degrees = Decimal(value)
        except InvalidOperation:
            degrees = None
        if (
            degrees is not None
            and degrees.is_finite()
            and -90 <= degrees <= 90
            and degrees == degrees.to_integral_value()
        ):
            angles.append(int(degrees))
            continue

        angles.append(None)
        _log(
            logger,
            f"[WARN] Archivo '{source}' · fila CSV {row_number} · "
            f"despliegue '{deployment_id}': sensor_orientation={value!r}. "
            "Se dejó cameraTilt vacío porque el valor no representa un ángulo "
            "entero entre -90 y 90 grados.",
        )

    return pd.Series(angles, index=deployments.index, dtype="Int64")


def _validate_project_metadata(
    projects: pd.DataFrame,
    source_name: str,
    logger=print,
) -> dict[str, str]:
    """Valida los metadatos que alimentan el descriptor y el correo de publicación."""
    if projects.empty:
        raise RuntimeError(
            f"El archivo '{source_name}' no contiene registros. Se requiere una fila "
            "con los metadatos del proyecto."
        )

    missing: list[tuple[str, str]] = []
    row = projects.iloc[0]
    for field, description in PROJECT_METADATA_FIELDS.items():
        if field not in projects.columns or _is_missing(row.get(field)):
            missing.append((field, description))

    if missing:
        for field, description in missing:
            _log(
                logger,
                f"[ERROR] Archivo '{source_name}' · columna '{field}' · fila CSV: 2 · "
                f"falta {description}.",
            )
        fields = ", ".join(f"'{field}'" for field, _ in missing)
        raise RuntimeError(
            "VALIDACIÓN DE METADATOS FALLIDA. "
            f"Complete en '{source_name}', fila CSV 2, los campos requeridos: {fields}. "
            "Estos valores son necesarios para construir datapackage.json y la plantilla "
            "del correo de publicación."
        )

    return {
        field: str(row[field]).strip()
        for field in PROJECT_METADATA_FIELDS
    }


def _apply_image_record_quality_policy(
    images: pd.DataFrame,
    source_name: str,
    logger=print,
    maximum_error_fraction: float = 0.20,
) -> tuple[pd.DataFrame, int]:
    """Excluye registros reparables o detiene el flujo cuando superan el umbral."""
    total_rows = len(images)
    if total_rows == 0:
        raise RuntimeError(f"El archivo '{source_name}' no contiene registros para convertir.")

    required_columns = ("deployment_id", "timestamp", "location")
    missing_columns = [column for column in required_columns if column not in images.columns]
    if missing_columns:
        columns = ", ".join(f"'{column}'" for column in missing_columns)
        raise RuntimeError(
            f"El archivo '{source_name}' no contiene las columnas requeridas {columns}. "
            "Restaure la estructura original de la exportación de Wildlife Insights."
        )

    working = images.copy()
    if "_source_csv_row" not in working.columns:
        working["_source_csv_row"] = range(2, len(working) + 2)
    source_rows = working["_source_csv_row"]
    issues: dict[str, pd.Series] = {}
    for column in required_columns:
        issues[f"valor vacío en '{column}'"] = working[column].map(_is_missing)

    # "No CV Result" suele aparecer en varias columnas taxonómicas de las mismas filas.
    # Las columnas con exactamente las mismas filas afectadas se reportan en un único aviso.
    no_cv_groups: dict[tuple, tuple[list[str], pd.Series]] = {}
    for column in ("common_name", "genus", "species", "family", "order"):
        if column in working.columns:
            mask = working[column].astype(str).str.strip().str.casefold() == "no cv result"
            if mask.any():
                key = tuple(source_rows[mask].tolist())
                columns, _ = no_cv_groups.setdefault(key, ([], mask))
                columns.append(column)
    for columns, mask in no_cv_groups.values():
        names = ", ".join(f"'{column}'" for column in columns)
        issues[f"'No CV Result' en {names}"] = mask

    invalid_mask = pd.Series(False, index=working.index)
    for mask in issues.values():
        invalid_mask |= mask

    affected_count = int(invalid_mask.sum())
    if affected_count == 0:
        return working, 0

    fraction = affected_count / total_rows
    level = "ERROR" if fraction > maximum_error_fraction else "WARN"
    for reason, mask in issues.items():
        rows = source_rows[mask].tolist()
        if rows:
            _log(
                logger,
                f"[{level}] Archivo '{source_name}' · {reason} · filas CSV: "
                f"{_format_csv_rows(rows)}.",
            )

    percentage = fraction * 100
    if fraction > maximum_error_fraction:
        message = (
            "VALIDACIÓN DE REGISTROS FALLIDA. "
            f"{_format_count(affected_count)} de {_format_count(total_rows)} filas de '{source_name}' presentan "
            f"problemas ({_format_percent(percentage)}), proporción que supera el límite del "
            f"{maximum_error_fraction * 100:.0f} %. Revise las filas CSV indicadas."
        )
        _log(logger, f"[ERROR] {message}")
        raise RuntimeError(message)

    filtered = working.loc[~invalid_mask].copy().reset_index(drop=True)
    _log(
        logger,
        f"[WARN] Se excluyeron {_format_count(affected_count)} de {_format_count(total_rows)} registros "
        f"({_format_percent(percentage)}) de '{source_name}'. La conversión continuará con "
        f"{_format_count(len(filtered))} registros utilizables.",
    )
    return filtered, affected_count


def _apply_normalized_record_quality_policy(
    images: pd.DataFrame,
    source_name: str,
    original_total: int,
    already_excluded: int,
    valid_deployments: set[str],
    logger=print,
    maximum_error_fraction: float = 0.20,
) -> tuple[pd.DataFrame, int]:
    """Controla fechas inválidas y referencias a despliegues inexistentes."""
    issues = {
        "marca de tiempo inválida": images["timestamp_iso"].isna(),
        "deployment_id no existe en deployments.csv": ~images["deployment_id"].astype(str).isin(
            valid_deployments
        ),
    }
    invalid_mask = pd.Series(False, index=images.index)
    for mask in issues.values():
        invalid_mask |= mask
    current_count = int(invalid_mask.sum())
    if current_count == 0:
        return images, already_excluded

    level = (
        "ERROR"
        if (already_excluded + current_count) / original_total > maximum_error_fraction
        else "WARN"
    )
    for reason, mask in issues.items():
        rows = images.loc[mask, "_source_csv_row"].astype(int).tolist()
        if rows:
            _log(
                logger,
                f"[{level}] Archivo '{source_name}' · {reason} · filas CSV: "
                f"{_format_csv_rows(rows)}.",
            )

    cumulative = already_excluded + current_count
    fraction = cumulative / original_total
    if fraction > maximum_error_fraction:
        message = (
            "VALIDACIÓN DE REGISTROS FALLIDA. "
            f"{_format_count(cumulative)} de {_format_count(original_total)} filas de '{source_name}' presentan "
            f"problemas ({_format_percent(fraction * 100)}), proporción que supera el límite del "
            f"{maximum_error_fraction * 100:.0f} %. Revise las filas CSV indicadas."
        )
        _log(logger, f"[ERROR] {message}")
        raise RuntimeError(message)

    filtered = images.loc[~invalid_mask].copy().reset_index(drop=True)
    _log(
        logger,
        f"[WARN] Se excluyeron {_format_count(current_count)} registros adicionales de '{source_name}' "
        "por fechas inválidas o referencias de despliegue inexistentes.",
    )
    return filtered, cumulative


def _normalize_camtrap_sex(value):
    """Normaliza el sexo a female o male y deja vacíos los demás valores."""
    if pd.isna(value):
        return pd.NA
    normalized = str(value).strip().lower()
    return normalized if normalized in {"female", "male"} else pd.NA


def _frictionless_report_messages(report) -> list[str]:
    """Normaliza los diagnósticos globales y por recurso de Frictionless 5."""
    messages: list[str] = []
    error_labels = {
        "constraint-error": "incumplimiento de restricción",
        "type-error": "tipo de dato inválido",
        "required-error": "valor requerido ausente",
        "unique-error": "valor duplicado",
        "foreign-key-error": "referencia inexistente",
        "missing-cell": "celda ausente",
        "extra-cell": "celda adicional",
        "blank-header": "encabezado vacío",
        "duplicate-header": "encabezado duplicado",
    }
    for task in getattr(report, "tasks", []):
        descriptor = {}
        try:
            descriptor = task.to_descriptor()
        except (AttributeError, TypeError):
            pass

        resource = getattr(task, "resource", None)
        resource_name = (
            getattr(task, "name", None)
            or getattr(resource, "name", None)
            or getattr(task, "place", None)
            or getattr(resource, "path", None)
            or descriptor.get("name")
            or descriptor.get("place")
            or "recurso"
        )

        for error in getattr(task, "errors", []):
            error_descriptor = {}
            try:
                error_descriptor = error.to_descriptor()
            except (AttributeError, TypeError):
                pass

            error_type = (
                getattr(error, "type", None)
                or error_descriptor.get("type")
                or "error"
            )
            note = (
                getattr(error, "note", None)
                or error_descriptor.get("note")
                or getattr(error, "message", None)
                or error_descriptor.get("message")
                or "Inconsistencia sin detalle adicional."
            )
            field = (
                getattr(error, "field_name", None)
                or getattr(error, "fieldName", None)
                or error_descriptor.get("fieldName")
            )
            row = (
                getattr(error, "row_number", None)
                or getattr(error, "rowPosition", None)
                or error_descriptor.get("rowNumber")
                or error_descriptor.get("rowPosition")
            )
            cell = getattr(error, "cell", None) or error_descriptor.get("cell")

            location = []
            if field:
                location.append(f"columna={field}")
            if row:
                location.append(f"fila={row}")
            if cell not in (None, ""):
                location.append(f"valor={cell!r}")
            location_text = f" ({', '.join(location)})" if location else ""
            error_label = error_labels.get(str(error_type), "inconsistencia estructural")
            enum_match = re.search(r"constraint enum is (.+)", str(note), flags=re.IGNORECASE)
            if enum_match:
                detail = f"el valor debe pertenecer a {enum_match.group(1)}"
            elif str(note).casefold().startswith("inconsistencia"):
                detail = str(note)
            else:
                detail = "revise el valor de acuerdo con el esquema Camtrap DP"
            messages.append(f"{resource_name}: {error_label}{location_text} · {detail}")

    return messages


def _slugify_name(s: str) -> str:
    """Normaliza el nombre del proyecto para usarlo como identificador del paquete."""
    # Normalización Unicode (NFD) y eliminación de acentos
    s = unicodedata.normalize("NFKD", str(s))
    s = s.encode("ascii", "ignore").decode("ascii")

    # Sustituir espacios y guiones bajos por guiones
    s = s.replace(" ", "-").replace("_", "-")

    # Convertir a minúsculas y eliminar caracteres no permitidos
    # Patrón permitido: a-z, 0-9, -, ., /
    s = s.lower()
    s = re.sub(r"[^-a-z0-9._/]+", "", s)

    # Eliminar guiones, puntos y barras al inicio o final
    s = re.sub(r"^[-./]+", "", s)
    s = re.sub(r"[-./]+$", "", s)

    return s if s else "wi-project"


def include_if_any(df: pd.DataFrame, col: str, series_like):
    """Agrega una columna opcional si contiene al menos un valor informado."""
    try:
        s = pd.Series(series_like)
        
        # Verificar si todos los valores son nulos
        if s.isna().all():
            return
        
        # Para columnas numéricas, si hay al menos un valor no-nulo, agregar
        if pd.api.types.is_numeric_dtype(s):
            df[col] = s
            return
        
        # Para columnas de texto, verificar si todos son strings vacíos después de strip
        # Solo verificar los valores no nulos
        non_null_values = s[s.notna()]
        if len(non_null_values) == 0:
            return
        
        # Si todos los valores no-nulos son strings vacíos, no agregar
        if (non_null_values.astype(str).str.strip() == "").all():
            return
        
        df[col] = s
    except Exception:
        # Mejor no romper el flujo por columnas opcionales
        pass


def to_iso_utc(value, tz_hint: str = "America/Bogota"):
    """Convierte una fecha a ISO 8601 en UTC y usa tz_hint cuando falta la zona horaria."""
    if value is None:
        return pd.NA
    try:
        s = str(value).strip()
        if s == "" or s.lower() == "nan":
            return pd.NA
        
        # Da prioridad al formato día/mes/año.
        dt = pd.to_datetime(s, format="%d/%m/%Y %H:%M", utc=False, errors="coerce")
        if pd.isna(dt):
            dt = pd.to_datetime(s, utc=False, errors="coerce", dayfirst=False)
        if pd.isna(dt):
            return pd.NA
        
        # Si es 'naive' (sin zona horaria), localizar con tz_hint
        if dt.tzinfo is None or str(dt.tzinfo) == "None":
            try:
                # Localizar con zona horaria sugerida
                dt = dt.tz_localize(tz_hint, nonexistent="shift_forward", ambiguous="NaT")
            except Exception:
                # Usa UTC si la zona de referencia no se puede aplicar.
                dt = dt.tz_localize("UTC")
        
        # Convertir a UTC
        dt = dt.tz_convert("UTC")
        return dt.strftime("%Y-%m-%dT%H:%M:%SZ")
    except Exception:
        return pd.NA


def ext_to_mediatype(name: str) -> str:
    """Identifica el tipo MIME a partir de la extensión del archivo."""
    if not isinstance(name, str):
        return "application/octet-stream"
    
    # Extraer extensión (última parte después del punto)
    ext = name.lower().rsplit(".", 1)[-1] if "." in name else ""
    
    # Mapeo de extensiones a tipos MIME
    if ext in {"jpg", "jpeg"}:
        return "image/jpeg"
    if ext in {"png"}:
        return "image/png"
    if ext in {"gif"}:
        return "image/gif"
    if ext in {"bmp"}:
        return "image/bmp"
    if ext in {"tif", "tiff"}:
        return "image/tiff"
    if ext in {"mp4"}:
        return "video/mp4"
    if ext in {"avi"}:
        return "video/x-msvideo"
    
    return "application/octet-stream"


def map_capture_method_from_text(txt: str) -> str:
    """Interpreta el método de captura y usa actividad como valor predeterminado."""
    if not isinstance(txt, str):
        return "activityDetection"
    
    s = txt.lower()
    
    # Detectar captura manual (cebo, señuelo)
    if "manual" in s or "bait" in s or "lure" in s:
        return "manual"
    
    # Detectar time-lapse
    if "time" in s and "lapse" in s:
        return "timeLapse"
    
    # Por defecto: detección por actividad (PIR)
    return "activityDetection"


def classify_observation_and_scientific_name(row):
    """Determina el tipo de observación y el nombre científico según la identificación de origen."""
    common_name = str(row.get("common_name", "")).strip()
    scientific_name_norm = str(row.get("scientific_name_norm", "")).strip()
    genus = str(row.get("genus", "")).strip()
    species = str(row.get("species", "")).strip()
    order = str(row.get("order", "")).strip()
    family = str(row.get("family", "")).strip()
    class_name = str(row.get("class", "")).strip()  # Campo 'class' del CSV
    
    # Normalizar common_name para comparaciones
    common_lower = common_name.lower()
    
    # Identificaciones especiales según el nombre común
    
    # 1. Human cases
    if common_lower in {"human", "human-camera trapper"}:
        # Para humanos, priorizar scientific_name_norm si existe, sino usar "Homo sapiens"
        sci_name = scientific_name_norm if scientific_name_norm and scientific_name_norm.lower() not in {"", "nan", "none"} else "Homo sapiens"
        return "human", sci_name
    
    # 2. Blank case
    elif common_lower == "blank":
        return "blank", "blank"
    
    # 3. Animal generic case
    elif common_lower == "animal":
        return "animal", "Animalia"
    
    # 4. Vehicle case
    elif common_lower == "vehicle":
        return "vehicle", "blank"
    
    # 5. Unknown case
    elif common_lower == "unknown":
        return "unknown", "blank"
    
    # 6. Unclassified case
    elif common_lower == "unclassified":
        return "unclassified", "blank"
    
    # Clasificación según el rango taxonómico
    else:
        scientific_name = None
        
        # PRIORIDAD 1: genus + species (nombre científico completo)
        # Ejemplo: "Dasyprocta punctata"
        if (scientific_name_norm and 
            scientific_name_norm.lower() not in {"", "nan", "none"} and
            " " in scientific_name_norm):  # Verificar que tiene espacio (genus + species)
            scientific_name = scientific_name_norm
        
        # PRIORIDAD 2: genus solo (cuando no hay species o scientific_name_norm incompleto)
        # Ejemplo: "Didelphis"
        elif genus and genus.lower() not in {"", "nan", "none"}:
            scientific_name = genus
        
        # PRIORIDAD 3: family (familia)
        # Ejemplo: "Dasyproctidae"
        elif family and family.lower() not in {"", "nan", "none"}:
            scientific_name = family
        
        # PRIORIDAD 4: order (orden)
        # Ejemplo: "Rodentia"
        elif order and order.lower() not in {"", "nan", "none"}:
            scientific_name = order
        
        # PRIORIDAD 5: class (clase)
        # Ejemplo: "Mammalia", "Aves"
        elif class_name and class_name.lower() not in {"", "nan", "none"}:
            scientific_name = class_name
        
        # PRIORIDAD 6: Animalia (por defecto cuando no hay datos taxonómicos)
        else:
            scientific_name = "Animalia"
        
        return "animal", scientific_name


def human_or_blank(is_blank, common_name: str | None) -> str:
    """Clasificación heredada de observaciones como blank, human o animal."""
    try:
        # Wildlife Insights marca is_blank 1/0; si blank, tipo 'blank'
        if int(is_blank) == 1:
            return "blank"
    except Exception:
        pass
    
    # Si no es blank y el común dice 'human', clasificar humano
    if isinstance(common_name, str) and common_name.strip().lower() in {"human", "humano", "homo sapiens"}:
        return "human"
    
    return "animal"


def _schemas_dir() -> Path | None:
    """Localiza la carpeta de esquemas en el código fuente o en el ejecutable."""
    here = Path(__file__).resolve().parent
    candidates = [
        here / "schemas",
        here.parent / "schemas",
        here / "camtrapdp" / "schemas",
    ]
    for c in candidates:
        if c.exists() and c.is_dir():
            return c
    return None


def _align_df_to_local_schema(df: pd.DataFrame, schema_path: Path) -> pd.DataFrame:
    """Ordena y completa las columnas según el esquema local."""
    try:
        # Leer schema JSON
        schema = json.loads(Path(schema_path).read_text(encoding="utf-8"))
        fields = [f["name"] for f in schema.get("fields", []) if "name" in f]
        
        if fields:
            # Agregar columnas faltantes como vacías
            for col in fields:
                if col not in df.columns:
                    df[col] = pd.NA
            
            # Reordenar columnas según schema
            df = df[fields]
    except Exception:
        # Si falla la lectura del schema, devolver DataFrame sin cambios
        pass
    
    return df


# Lectura de la exportación y esquemas

def _load_csv_from_zip(zf: zipfile.ZipFile, dataset: str) -> pd.DataFrame:
    """Lee un CSV requerido del ZIP y conserva la numeración de las filas de origen."""
    dataset = dataset.lower().strip()
    exact_names = {
        "projects": "projects.csv",
        "cameras": "cameras.csv",
        "deployments": "deployments.csv",
    }
    if dataset not in {*exact_names, "images"}:
        raise ValueError(f"Conjunto de datos ZIP no reconocido: {dataset!r}")

    candidates = []
    for info in zf.infolist():
        base_name = Path(info.filename).name.lower()
        if dataset == "images":
            matches = base_name.startswith("images_") and base_name.endswith(".csv")
        else:
            matches = base_name == exact_names[dataset]
        if matches and not info.is_dir():
            candidates.append(info)

    if not candidates:
        expected = "images_*.csv" if dataset == "images" else exact_names[dataset]
        raise ValueError(f"El ZIP no contiene el archivo requerido '{expected}'.")
    if len(candidates) > 1:
        names = ", ".join(info.filename for info in candidates)
        raise ValueError(
            f"El ZIP contiene varios archivos para '{dataset}': {names}. "
            "Esto corresponde a una iniciativa de Wildlife Insights. Seleccione un ZIP "
            "válido que contenga la exportación de un único proyecto."
        )

    data = zf.read(candidates[0])
    decode_errors = []
    for encoding in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
        try:
            frame = pd.read_csv(io.BytesIO(data), encoding=encoding, low_memory=False)
            frame.attrs["source_name"] = Path(candidates[0].filename).name
            return frame
        except UnicodeDecodeError as exc:
            decode_errors.append(f"{encoding}: {exc}")
        except pd.errors.EmptyDataError as exc:
            raise ValueError(
                f"El archivo '{candidates[0].filename}' está vacío o no contiene "
                "encabezados CSV válidos."
            ) from exc
        except pd.errors.ParserError as exc:
            technical = str(exc)
            line_match = re.search(r"line\s+(\d+)", technical, flags=re.IGNORECASE)
            fields_match = re.search(
                r"Expected\s+(\d+)\s+fields?.*?saw\s+(\d+)",
                technical,
                flags=re.IGNORECASE,
            )
            location = f" en la fila CSV {line_match.group(1)}" if line_match else ""
            detail = ""
            if fields_match:
                detail = (
                    f" Se esperaban {fields_match.group(1)} campos, pero se encontraron "
                    f"{fields_match.group(2)}."
                )
            raise ValueError(
                f"No fue posible interpretar '{candidates[0].filename}' como archivo CSV. "
                f"La estructura de columnas no es consistente{location}.{detail} "
                "Revise delimitadores adicionales, comillas sin cerrar o cambios manuales "
                "en esa fila."
            ) from exc

    raise ValueError(
        f"No fue posible leer '{candidates[0].filename}' con una codificación compatible. "
        + " | ".join(decode_errors)
    )


def _ensure_work_dir(zip_path: Path, out_dir: Path, overwrite: bool) -> Path:
    """Reserva la carpeta de salida y agrega un sufijo si el nombre ya existe y se conserva la salida anterior."""
    from datetime import datetime
    
    # Generar timestamp para nombre único
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    name = f"WI2CamtrapDP_{Path(zip_path).stem}_{timestamp}"
    work_dir = Path(out_dir) / name
    output = work_dir / "output"

    if work_dir.exists() and not overwrite:
        suffix = 2
        while (Path(out_dir) / f"{name}_{suffix}").exists():
            suffix += 1
        work_dir = Path(out_dir) / f"{name}_{suffix}"
        output = work_dir / "output"
    
    # Limpiar si existe y overwrite=True
    if output.exists() and overwrite:
        for p in output.glob("*"):
            try:
                p.unlink()
            except IsADirectoryError:
                for q in p.glob("*"):
                    q.unlink(missing_ok=True)
                p.rmdir()
    
    # Crear estructura de directorios
    output.mkdir(parents=True, exist_ok=True)
    return work_dir


def _infer_field_type(series: pd.Series) -> str:
    """Infiere el tipo Frictionless de una columna a partir de su tipo en pandas."""
    try:
        if pd.api.types.is_integer_dtype(series):
            return "integer"
        if pd.api.types.is_float_dtype(series):
            return "number"
        if pd.api.types.is_bool_dtype(series):
            return "boolean"
        return "string"
    except Exception:
        return "string"


def _schema_from_df(df: pd.DataFrame):
    """Construye un esquema tabular de respaldo a partir de las columnas."""
    return {"fields": [{"name": str(c), "type": _infer_field_type(df[c])} for c in df.columns]}


def _build_spatial_coverage(deployments: pd.DataFrame) -> dict | None:
    """Construye la cobertura espacial GeoJSON a partir de coordenadas válidas."""
    if "longitude" not in deployments.columns or "latitude" not in deployments.columns:
        return None

    coordinates = pd.DataFrame({
        "longitude": pd.to_numeric(deployments["longitude"], errors="coerce"),
        "latitude": pd.to_numeric(deployments["latitude"], errors="coerce"),
    }).dropna()
    coordinates = coordinates[
        coordinates["longitude"].between(-180, 180)
        & coordinates["latitude"].between(-90, 90)
    ].drop_duplicates()

    if coordinates.empty:
        return None

    min_lon = float(coordinates["longitude"].min())
    min_lat = float(coordinates["latitude"].min())
    max_lon = float(coordinates["longitude"].max())
    max_lat = float(coordinates["latitude"].max())
    bbox = [min_lon, min_lat, max_lon, max_lat]

    if len(coordinates) == 1:
        return {
            "type": "Point",
            "bbox": bbox,
            "coordinates": [min_lon, min_lat],
        }

    return {
        "type": "Polygon",
        "bbox": bbox,
        "coordinates": [[
            [min_lon, min_lat],
            [max_lon, min_lat],
            [max_lon, max_lat],
            [min_lon, max_lat],
            [min_lon, min_lat],
        ]],
    }


def _build_temporal_coverage(deployments: pd.DataFrame) -> dict | None:
    """Resume el primer inicio y el último final de los despliegues."""
    if "deploymentStart" not in deployments.columns or "deploymentEnd" not in deployments.columns:
        return None

    starts = pd.to_datetime(deployments["deploymentStart"], errors="coerce", utc=True).dropna()
    ends = pd.to_datetime(deployments["deploymentEnd"], errors="coerce", utc=True).dropna()
    if starts.empty or ends.empty:
        return None

    return {
        "start": starts.min().date().isoformat(),
        "end": ends.max().date().isoformat(),
    }


def _build_taxonomic_coverage(observations: pd.DataFrame) -> list[dict]:
    """Lista los nombres científicos únicos presentes en las observaciones."""
    if "scientificName" not in observations.columns:
        return []

    ignored_values = {"", "blank", "nan", "none", "null"}
    names = {
        str(value).strip()
        for value in observations["scientificName"].dropna()
        if str(value).strip().lower() not in ignored_values
    }
    return [
        {"scientificName": name}
        for name in sorted(names, key=str.casefold)
    ]


def _build_datapackage_min(work_dir: Path,
                           dep_df: pd.DataFrame,
                           med_df: pd.DataFrame,
                           obs_df: pd.DataFrame,
                           projects: pd.DataFrame,
                           timezone_hint="America/Bogota",
                           schema_paths: dict | None = None):
    """Construye el descriptor Camtrap DP con los metadatos requeridos para el SiB."""
    # Función auxiliar para construir el array de licencias
    def _build_licenses_array(data_license: str, media_license: str) -> list:
        """Construye las declaraciones de licencia de datos y medios."""
        licenses = []
        
        # Normalizar licencias vacías o no válidas
        def normalize_license(lic_str: str) -> str:
            if not lic_str or str(lic_str).strip() == "" or str(lic_str).lower() in ["nan", "none"]:
                return "CC-BY-4.0"  # Valor por defecto
            lic_clean = str(lic_str).strip()
            
            # Mapeo de formatos comunes a estándar SPDX
            license_mapping = {
                "CC-BY": "CC-BY-4.0",
                "CC-BY-NC": "CC-BY-NC-4.0", 
                "CC-BY-SA": "CC-BY-SA-4.0",
                "CC-BY-NC-SA": "CC-BY-NC-SA-4.0",
                "CC0": "CC0-1.0",
                "Public Domain": "CC0-1.0"
            }
            
            return license_mapping.get(lic_clean, lic_clean)
        
        # Normalizar licencias
        data_lic_norm = normalize_license(data_license)
        media_lic_norm = normalize_license(media_license)
        
        # Agregar licencia de datos
        licenses.append({
            "name": data_lic_norm,
            "scope": "data"
        })
        
        # Agregar licencia de media
        licenses.append({
            "name": media_lic_norm,
            "scope": "media"
        })
        
        return licenses

    # Metadata del proyecto
    pkg_created = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    if not projects.empty:
        name = projects.get("project_name", pd.Series(["wi-project"])).iloc[0]
        title = projects.get("project_name", pd.Series(["WI Project"])).iloc[0]
        desc = projects.get("project_objectives", pd.Series([""])).iloc[0]
        pid  = str(projects.get("project_id", pd.Series([""])).iloc[0])
        admin = projects.get("project_admin", pd.Series([""])).iloc[0]
        admin_email = projects.get("project_admin_email", pd.Series([""])).iloc[0]
        org = projects.get("project_admin_organization", pd.Series([""])).iloc[0]
        citation = projects.get("data_citation", pd.Series([""])).iloc[0]
        data_lic = projects.get("metadata_license", pd.Series([""])).iloc[0]
        img_lic  = projects.get("image_license", pd.Series([""])).iloc[0]
        capt_m   = projects.get("project_sensor_method", pd.Series([""])).iloc[0]
        capt_layout = projects.get("project_sensor_layout", pd.Series([""])).iloc[0]
        proj_type= projects.get("project_type", pd.Series([""])).iloc[0]
        proj_indiv_animals = projects.get("project_individual_animals", pd.Series([""])).iloc[0]
    else:
        name = "wi-project"
        title = "WI Project"
        desc = ""
        pid  = ""
        admin = ""
        admin_email = ""
        org = ""
        citation = ""
        data_lic = ""
        img_lic  = ""
        capt_m   = ""
        capt_layout = ""
        proj_type= ""
        proj_indiv_animals = ""

    # schemas
    if schema_paths and all(Path(p).exists() for p in schema_paths.values()):
        with open(schema_paths["deployments"], "r", encoding="utf-8") as f:
            dep_schema = json.load(f)
        with open(schema_paths["media"], "r", encoding="utf-8") as f:
            med_schema = json.load(f)
        with open(schema_paths["observations"], "r", encoding="utf-8") as f:
            obs_schema = json.load(f)
    else:
        dep_schema = _schema_from_df(dep_df)
        med_schema = _schema_from_df(med_df)
        obs_schema = _schema_from_df(obs_df)

    pkg_name  = projects.get("project_name", pd.Series(["wi-project"])).iloc[0] if not projects.empty else "wi-project"
    pkg_title = projects.get("project_name", pd.Series(["WI Project"])).iloc[0] if not projects.empty else "WI Project"

    # Metadatos del proyecto
    
    # Transformar captureMethod: project_sensor_method (WI) → captureMethod (Camtrap-DP)
    # Diccionario: "Image" → "media", "Sequence" → "event"
    def _transform_capture_method(val: str) -> list:
        """Transforma project_sensor_method a captureMethod (array)"""
        val_normalized = str(val).strip()
        
        if val_normalized == "Sensor Detection":
            return ["activityDetection"]
        elif val_normalized == "Time Lapse":
            return ["timeLapse"]
        elif val_normalized:
            # Si hay valor pero no coincide con el diccionario, usarlo tal cual
            return [val_normalized]
        else:
            # Valor por defecto
            return ["activityDetection"]
    
    # Transformar observationLevel: project_type (WI) → observationLevel (Camtrap-DP)
    # Diccionario: "Image" → "media", "Sequence" → "event"
    def _transform_observation_level(val: str) -> list:
        """Transforma project_type a observationLevel (array)"""
        val_normalized = str(val).strip()
        
        if val_normalized == "Image":
            return ["media"]
        elif val_normalized == "Sequence":
            return ["event"]
        elif val_normalized:
            # Si hay valor pero no coincide con el diccionario, usarlo tal cual
            return [val_normalized]
        else:
            # Valor por defecto
            return ["media"]
    
    # Transformar samplingDesign: project_sensor_layout (WI) → samplingDesign (Camtrap-DP)
    # Diccionario: "Systematic" → "systematicRandom", "Randomized" → "simpleRandom",
    #              "Convenience" → "opportunistic", "Targeted" → "targeted"
    def _transform_sampling_design(val: str) -> str:
        """Transforma project_sensor_layout a samplingDesign (string)"""
        val_normalized = str(val).strip()
        
        if val_normalized == "Systematic":
            return "systematicRandom"
        elif val_normalized == "Randomized":
            return "simpleRandom"
        elif val_normalized == "Convenience":
            return "opportunistic"
        elif val_normalized == "Targeted":
            return "targeted"
        elif val_normalized:
            # Si hay valor pero no coincide, usarlo tal cual
            return val_normalized
        else:
            # Valor vacío
            return ""
    
    # Transformar individualAnimals: project_individual_animals (WI) → individualAnimals (Camtrap-DP)
    # Diccionario: "Yes" → true, "No" → false
    def _transform_individual_animals(val: str) -> bool:
        """Transforma project_individual_animals a individualAnimals (booleano)"""
        val_normalized = str(val).strip()
        
        if val_normalized == "Yes":
            return True
        elif val_normalized == "No":
            return False
        else:
            # Valor por defecto (conservador: asumimos que no se registran individuos)
            return False
    
    # Construir objeto project
    project_obj = {
        "title": str(title),
        "samplingDesign": _transform_sampling_design(capt_layout),
        "captureMethod": _transform_capture_method(capt_m),
        "observationLevel": _transform_observation_level(proj_type),
        "individualAnimals": _transform_individual_animals(proj_indiv_animals)
    }
    
    # Personas y organizaciones contribuyentes
    
    # Extraer firstName y lastName desde project_admin
    def _extract_name_parts(full_name: str) -> tuple:
        """Separa el nombre y el apellido del contacto para el descriptor."""
        name_normalized = str(full_name).strip()
        
        # Dividir el nombre en palabras
        parts = name_normalized.split()
        
        if len(parts) == 0:
            return "", ""
        elif len(parts) == 1:
            return parts[0], ""
        else:
            # Primera palabra = firstName, segunda palabra = lastName
            return parts[0], parts[1]
    
    # Construir objeto contributors (array)
    firstName, lastName = _extract_name_parts(admin)
    
    contributors = [
        {
            "title": str(admin),
            "email": str(admin_email),
            "organization": str(org),
            "role": "contact",
            "firstName": firstName,
            "lastName": lastName
        }
    ]

    datapackage  = {
        "profile": "tabular-data-package",
        "name": _slugify_name(str(pkg_name)),   # ← SLUG (minúsculas, sin espacios/acentos)
        "title": str(pkg_title),
        "id": str(pid),
        "description": str(desc),
        "created": pkg_created,
        "contributors": contributors,
        "bibliographicCitation": str(citation),
        "licenses": _build_licenses_array(data_lic, img_lic),
        "project": project_obj,
        "extras": {"timezone_hint": timezone_hint},
        # Recursos
        "resources": [
            {
                "name": "deployments",
                "profile": "tabular-data-resource",
                "path": "deployments.csv",
                "schema": dep_schema,
            },
            {
                "name": "media",
                "profile": "tabular-data-resource",
                "path": "media.csv",
                "schema": med_schema,
            },
            {
                "name": "observations",
                "profile": "tabular-data-resource",
                "path": "observations.csv",
                "schema": obs_schema,
            },
        ],
    }

    # Metadatos oficiales adicionales. Los campos previamente validados por el
    # SiB Colombia se conservan sin cambios; estas coberturas son aditivas.
    spatial = _build_spatial_coverage(dep_df)
    temporal = _build_temporal_coverage(dep_df)
    if spatial is not None:
        datapackage["spatial"] = spatial
    if temporal is not None:
        datapackage["temporal"] = temporal
    datapackage["taxonomic"] = _build_taxonomic_coverage(obs_df)

    return datapackage 


def _make_result_zip(work_dir: Path, overwrite: bool = False) -> str:
    """Empaqueta los recursos de output/ en el ZIP de la conversión."""
    zip_path = work_dir / f"{work_dir.name}.zip"
    
    # Eliminar ZIP existente si overwrite=True
    if zip_path.exists() and overwrite:
        zip_path.unlink()
    
    # Crear ZIP con compresión
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for fn in ["deployments.csv", "media.csv", "observations.csv", "datapackage.json"]:
            p = work_dir / "output" / fn
            if p.exists() and p.is_file():
                zf.write(p, arcname=f"output/{fn}")
    
    return str(zip_path)


# Conversión a Camtrap DP

def _process_zip_impl(
    zip_path: Path,
    out_dir: Path,
    logger=print,
    report_progress=_progress,
    validate: bool = True,
    make_zip: bool = True,
    overwrite: bool = False,
    timezone_hint: str = "America/Bogota",
    is_cancelled: Callable[[], bool] | None = None,
    _work_dir_state: dict | None = None,
):
    """Valida la exportación, registra exclusiones y genera los recursos Camtrap DP 1.0.2.

    Los errores de estructura o de metadatos obligatorios detienen la conversión.
    Las filas de imágenes se evalúan antes de construir las tablas de salida.
    """
    zip_path = Path(zip_path)
    out_dir = Path(out_dir)

    _check_cancelled(is_cancelled)
    _log(logger, "[INFO] Iniciando procesamiento…")
    _progress(
        report_progress,
        1,
        "Leyendo el ZIP y localizando las cuatro tablas requeridas del proyecto de Wildlife Insights.",
    )

    if not zip_path.exists():
        raise FileNotFoundError(f"No se encuentra el ZIP: {zip_path}")

    # Tablas requeridas de Wildlife Insights
    with zipfile.ZipFile(zip_path, "r") as zf:
        projects = _load_csv_from_zip(zf, "projects")
        cameras = _load_csv_from_zip(zf, "cameras")
        deploys = _load_csv_from_zip(zf, "deployments")
        images = _load_csv_from_zip(zf, "images")

    _check_cancelled(is_cancelled)

    projects_filename = projects.attrs.get("source_name", "projects.csv")
    images_filename = images.attrs.get("source_name", "images_*.csv")
    original_image_records = len(images)
    project_metadata = _validate_project_metadata(
        projects,
        projects_filename,
        logger=logger,
    )

    _log(
        logger,
        "[INFO] Resumen de entrada: "
        f"proyecto '{project_metadata['project_name']}' "
        f"(ID {project_metadata['project_id']}) · "
        f"{_format_count(len(images))} registros disponibles · {_format_count(len(deploys))} despliegues · "
        f"{_format_count(len(cameras))} cámaras · archivo '{images_filename}'.",
    )

    projects = projects.iloc[[0]].reset_index(drop=True)

    # Control de calidad de los registros de imágenes
    _progress(
        report_progress,
        5,
        "Verificando la estructura de entrada y que las identificaciones taxonómicas estén completas.",
    )
    _check_cancelled(is_cancelled)

    images, excluded_records = _apply_image_record_quality_policy(
        images,
        images_filename,
        logger=logger,
    )
    if excluded_records:
        _log(
            logger,
            f"[INFO] Registros utilizados después del control de calidad: {_format_count(len(images))}. "
            f"Registros excluidos: {_format_count(excluded_records)}.",
        )

    # Normalización de datos
    _progress(
        report_progress,
        8,
        "Normalizando fechas, zonas horarias y campos para conservar valores consistentes en Camtrap-DP.",
    )

    # Zona horaria de cada despliegue
    if "timezone" not in deploys.columns:
        deploys["timezone"] = timezone_hint

    # Fechas de despliegue en UTC
    deploys["deploymentStart"] = [
        to_iso_utc(a, tz_hint=b) for a, b in zip(deploys.get("start_date", ""), deploys["timezone"])
    ]
    deploys["deploymentEnd"] = [
        to_iso_utc(a, tz_hint=b) for a, b in zip(deploys.get("end_date", ""), deploys["timezone"])
    ]

    # Fechas de imagen según su despliegue
    # Crear mapeo deployment_id → timezone para procesar imágenes
    dep_tz = {}
    if "deployment_id" in deploys.columns:
        dep_tz = deploys.set_index("deployment_id")["timezone"].to_dict()
    
    images["timestamp_iso"] = images.apply(
        lambda r: to_iso_utc(r.get("timestamp"),
                             tz_hint=dep_tz.get(r.get("deployment_id"), timezone_hint)),
        axis=1
    )

    valid_deployment_ids = set(deploys.get("deployment_id", pd.Series(dtype=object)).astype(str))
    images, excluded_records = _apply_normalized_record_quality_policy(
        images,
        images_filename,
        original_total=original_image_records,
        already_excluded=excluded_records,
        valid_deployments=valid_deployment_ids,
        logger=logger,
    )
    if excluded_records:
        _log(
            logger,
            f"[INFO] Control de calidad consolidado: {_format_count(len(images))} registros utilizados "
            f"y {_format_count(excluded_records)} excluidos de {_format_count(original_image_records)} disponibles.",
        )

    # Normalización de nombres científicos
    if "genus" in images.columns:
        images["genus"] = images["genus"].fillna("").str.strip().str.capitalize()
    if "species" in images.columns:
        images["species"] = images["species"].fillna("").str.strip().str.lower()
    
    images["scientific_name_norm"] = (
        images.get("genus", "").fillna("") + " " + images.get("species", "").fillna("")
    ).str.strip()

    # Construcción de deployments.csv
    _progress(
        report_progress,
        20,
        "Construyendo deployments.csv con ubicaciones, cámaras y periodos de funcionamiento de cada despliegue.",
    )

    dep_out = pd.DataFrame()
    dep_out["deploymentID"] = deploys.get("deployment_id", pd.Series(dtype=object))
    dep_out["latitude"] = pd.to_numeric(deploys.get("latitude"), errors="coerce")
    dep_out["longitude"] = pd.to_numeric(deploys.get("longitude"), errors="coerce")
    dep_out["deploymentStart"] = deploys["deploymentStart"]
    dep_out["deploymentEnd"] = deploys["deploymentEnd"]

    # Limpiar rangos inválidos
    dep_out.loc[(dep_out["latitude"] < -90) | (dep_out["latitude"] > 90), "latitude"] = np.nan
    dep_out.loc[(dep_out["longitude"] < -180) | (dep_out["longitude"] > 180), "longitude"] = np.nan

    include_if_any(dep_out, "locationName", deploys.get("placename"))

    def _to_location_id(val):
        if pd.isna(val) or str(val).strip() == "":
            return pd.NA
        slug = re.sub(r"[^a-z0-9]+", "-", str(val).strip().lower()).strip("-")
        return f"loc-{slug}"[:64]

    if "placename" in deploys.columns:
        include_if_any(dep_out, "locationID", deploys["placename"].apply(_to_location_id))

    include_if_any(dep_out, "cameraID", deploys.get("camera_id"))

    # cameraModel desde cameras
    cam = cameras.copy()
    if "manufacturer" not in cam.columns and "make" in cam.columns:
        cam["manufacturer"] = cam["make"]

    if {"camera_id", "model"}.issubset(cam.columns) and "camera_id" in deploys.columns:
        tmp = cam[["camera_id", "manufacturer", "model"]].copy()
        merged = deploys[["deployment_id", "camera_id"]].merge(tmp, on="camera_id", how="left")
        cam_model = (
            merged.get("manufacturer", "").fillna("") + "-" + merged.get("model", "").fillna("")
        ).str.strip("-")
        cam_model = cam_model.replace({"-": ""}, regex=False)
        include_if_any(dep_out, "cameraModel", cam_model)

    # Convierte la altura de Wildlife Insights de centímetros a metros.
    def _map_camera_height(row):
        """Convierte las categorías de altura y las alturas libres a centímetros."""
        sensor_height = row.get("sensor_height")
        height_other = row.get("height_other")
        
        # Manejar valores vacíos o NaN en sensor_height
        if pd.isna(sensor_height):
            return pd.NA
        
        val_normalized = str(sensor_height).strip().lower()
        
        # Mapeo de categorías a valores en centímetros
        if val_normalized == "chest height":
            return 100
        elif val_normalized == "knee height":
            return 50
        elif val_normalized == "other":
            # Intentar extraer valor numérico de height_other
            if pd.isna(height_other):
                return pd.NA
            
            height_other_str = str(height_other).strip()
            if not height_other_str:
                return pd.NA
            
            import re
            match = re.search(r'\d+', height_other_str)
            if match:
                try:
                    return int(match.group())
                except (ValueError, TypeError):
                    return pd.NA
            else:
                # Solo contiene texto/palabras, no números → vacío
                return pd.NA
        elif val_normalized in ["unknown", ""]:
            return pd.NA
        else:
            # Valor no reconocido → vacío
            return pd.NA
    
    if "sensor_height" in deploys.columns:
        camera_heights = deploys.apply(_map_camera_height, axis=1)
        include_if_any(dep_out, "cameraHeight", camera_heights)

    # Campos opcionales de despliegue
    
    # Recorded By → setupBy
    include_if_any(dep_out, "setupBy", deploys.get("recorded_by"))
    
    # quiet_period → cameraDelay
    if "quiet_period" in deploys.columns:
        camera_delay = pd.to_numeric(deploys["quiet_period"], errors="coerce")
        include_if_any(dep_out, "cameraDelay", camera_delay)
    
    if "sensor_orientation" in deploys.columns:
        include_if_any(dep_out, "cameraTilt", _normalize_camera_tilts(deploys, logger))
    
    # detection_distance → detectionDistance
    if "detection_distance" in deploys.columns:
        detection_dist = pd.to_numeric(deploys["detection_distance"], errors="coerce")
        include_if_any(dep_out, "detectionDistance", detection_dist)
    
    # camera_functioning → timestampIssues
    def _map_timestamp_issues(val):
        """Marca únicamente los problemas explícitos de fecha u hora de la cámara."""
        if pd.isna(val):
            return False  # Por defecto: asumir timestamps OK
        
        val_normalized = str(val).strip().lower()
        
        # Valores que indican funcionamiento normal.
        if val_normalized in ["functioning", "camera functioning", "ok", ""]:
            return False
        
        # Solo se marca True ante indicadores explícitos de problemas temporales.
        timestamp_problem_indicators = [
            "timestamp",
            "clock",
            "time issue",
            "time problem",
            "timezone",
            "am/pm",
            "date issue",
            "date problem"
        ]
        
        # Buscar indicadores de problemas de timestamp en el texto
        for indicator in timestamp_problem_indicators:
            if indicator in val_normalized:
                return True
        
        # Si hay otro tipo de problema (ej: batería, sensor) pero no de timestamp
        # → No marcamos timestampIssues como True (es un problema diferente)
        return False
    
    if "camera_functioning" in deploys.columns:
        timestamp_issues = deploys["camera_functioning"].apply(_map_timestamp_issues)
        include_if_any(dep_out, "timestampIssues", timestamp_issues)
    
    # bait_type → baitUse
    def _map_bait_use(val) -> bool:
        """Indica si el registro de despliegue declara algún tipo de cebo."""
        # Valores nulos o vacíos → False (no se usó cebo)
        if pd.isna(val):
            return False
        
        val_normalized = str(val).strip()
        
        # Manejar valores vacíos o indicadores explícitos de ausencia → False
        if val_normalized == "" or val_normalized.lower() in ["none", "no", "no bait", "n/a", "na"]:
            return False
        
        # Cualquier otro valor indica que se utilizó algún tipo de cebo.
        return True
    
    if "bait_type" in deploys.columns:
        bait_uses = deploys["bait_type"].apply(_map_bait_use)
        include_if_any(dep_out, "baitUse", bait_uses)
    
    # feature_type → featureType
    def _map_feature_type(val):
        """Normaliza el tipo de sitio al vocabulario controlado de Camtrap DP."""
        # Manejar valores vacíos o NaN
        if pd.isna(val):
            return pd.NA
        
        val_normalized = str(val).strip()
        
        # Excluir valores vacíos o indicadores de ausencia
        if val_normalized == "" or val_normalized.lower() in ["none", "n/a", "na", "other"]:
            return pd.NA
        
        # Normalizar a minúsculas para comparación
        val_lower = val_normalized.lower()
        
        # Vocabulario controlado Camtrap-DP (enum)
        valid_values = {
            "roadpaved", "roaddirt", "trailhiking", "trailgame",
            "roadunderpass", "roadoverpass", "roadbridge", "culvert",
            "burrow", "nestsite", "carcass", "watersource", "fruitingtree"
        }
        
        # Mapeo de variaciones comunes de Wildlife Insights → Camtrap-DP
        mappings = {
            # Roads
            "road - paved": "roadPaved",
            "paved road": "roadPaved",
            "road paved": "roadPaved",
            "paved": "roadPaved",
            
            "road - dirt": "roadDirt",
            "dirt road": "roadDirt",
            "road dirt": "roadDirt",
            "dirt": "roadDirt",
            "unpaved road": "roadDirt",
            
            # Trails
            "trail - hiking": "trailHiking",
            "hiking trail": "trailHiking",
            "trail hiking": "trailHiking",
            "trail": "trailHiking",
            "hiking": "trailHiking",
            
            "trail - game": "trailGame",
            "game trail": "trailGame",
            "trail game": "trailGame",
            "animal trail": "trailGame",
            
            # Infrastructure
            "road - underpass": "roadUnderpass",
            "underpass": "roadUnderpass",
            
            "road - overpass": "roadOverpass",
            "overpass": "roadOverpass",
            
            "road - bridge": "roadBridge",
            "bridge": "roadBridge",
            
            # Natural features
            "water source": "waterSource",
            "water": "waterSource",
            "watering hole": "waterSource",
            "pond": "waterSource",
            "stream": "waterSource",
            
            "nest site": "nestSite",
            "nest": "nestSite",
            
            "fruiting tree": "fruitingTree",
            "fruit tree": "fruitingTree",
            "tree": "fruitingTree",
        }
        
        # Intentar mapeo directo de variaciones
        if val_lower in mappings:
            return mappings[val_lower]
        
        # Verificar si el valor (sin espacios, minúsculas) está en el vocabulario
        val_compact = val_lower.replace(" ", "").replace("-", "").replace("_", "")
        if val_compact in valid_values:
            # Retornar en formato camelCase estándar
            camel_case_map = {
                "roadpaved": "roadPaved",
                "roaddirt": "roadDirt",
                "trailhiking": "trailHiking",
                "trailgame": "trailGame",
                "roadunderpass": "roadUnderpass",
                "roadoverpass": "roadOverpass",
                "roadbridge": "roadBridge",
                "culvert": "culvert",
                "burrow": "burrow",
                "nestsite": "nestSite",
                "carcass": "carcass",
                "watersource": "waterSource",
                "fruitingtree": "fruitingTree"
            }
            return camel_case_map.get(val_compact, pd.NA)
        
        # Valor no reconocido → pd.NA (evita errores de validación)
        return pd.NA
    
    if "feature_type" in deploys.columns:
        feature_types = deploys["feature_type"].apply(_map_feature_type)
        include_if_any(dep_out, "featureType", feature_types)
    
    # plot_treatment_description → habitat
    include_if_any(dep_out, "habitat", deploys.get("plot_treatment_description"))
    
    # bait_type + bait_description → deploymentTags (concatenados)
    if "bait_type" in deploys.columns or "bait_description" in deploys.columns:
        def _create_deployment_tags(row):
            """Combina el tipo y la descripción del cebo como etiquetas de despliegue."""
            bait_type = row.get("bait_type", "")
            bait_desc = row.get("bait_description", "")
            
            # Normalizar valores vacíos o indicadores de ausencia
            bt = str(bait_type).strip() if not pd.isna(bait_type) else ""
            bd = str(bait_desc).strip() if not pd.isna(bait_desc) else ""
            
            # Filtrar valores no informativos
            excluded_values = ["nan", "none", "n/a", "na", ""]
            parts = []
            
            if bt and bt.lower() not in excluded_values:
                parts.append(bt)
            if bd and bd.lower() not in excluded_values:
                parts.append(bd)
            
            if parts:
                return ", ".join(parts)
            else:
                return pd.NA
        
        deployment_tags = deploys.apply(_create_deployment_tags, axis=1)
        include_if_any(dep_out, "deploymentTags", deployment_tags)
    
    # camera_functioning → deploymentComments
    if "camera_functioning" in deploys.columns:
        def _create_deployment_comments(val):
            """Conserva los comentarios sobre funcionamiento de la cámara."""
            if pd.isna(val):
                return pd.NA
            
            val_normalized = str(val).strip()
            
            # Solo valores completamente vacíos se convierten a pd.NA
            if val_normalized == "":
                return pd.NA
            
            # Todos los demás valores son comentarios válidos y se conservan tal cual
            return val_normalized
        
        deployment_comments = deploys["camera_functioning"].apply(_create_deployment_comments)
        include_if_any(dep_out, "deploymentComments", deployment_comments)

    # Verificación requerida
    for col in ["deploymentID", "latitude", "longitude", "deploymentStart", "deploymentEnd"]:
        if dep_out[col].isna().sum() > 0:
            num_missing = dep_out[col].isna().sum()
            total_rows = len(dep_out)
            
            # Mensajes específicos según el campo
            if col == "deploymentStart":
                error_detail = (
                    f"⚠️ DATOS INCOMPLETOS EN DESPLIEGUES\n\n"
                    f"Se detectaron {_format_count(num_missing)} de {_format_count(total_rows)} despliegues sin fecha de inicio (deploymentStart).\n\n"
                    f"CAUSA PROBABLE:\n"
                    f"• El campo 'start_date' en deployments.csv contiene valores vacíos o fechas inválidas\n"
                    f"• Formato de fecha incorrecto en Wildlife Insights\n\n"
                    f"ACCIÓN REQUERIDA:\n"
                    f"1. Revisar el archivo deployments.csv en Wildlife Insights\n"
                    f"2. Completar las fechas de inicio (start_date) para todos los despliegues\n"
                    f"3. Verificar que las fechas tengan formato válido (YYYY-MM-DD HH:MM:SS)\n"
                    f"4. Exportar nuevamente el proyecto y reintentar el procesamiento"
                )
            elif col == "deploymentEnd":
                error_detail = (
                    f"⚠️ DATOS INCOMPLETOS EN DESPLIEGUES\n\n"
                    f"Se detectaron {_format_count(num_missing)} de {_format_count(total_rows)} despliegues sin fecha de fin (deploymentEnd).\n\n"
                    f"CAUSA PROBABLE:\n"
                    f"• El campo 'end_date' en deployments.csv contiene valores vacíos o fechas inválidas\n"
                    f"• Despliegues aún activos en Wildlife Insights\n\n"
                    f"ACCIÓN REQUERIDA:\n"
                    f"1. Revisar el archivo deployments.csv en Wildlife Insights\n"
                    f"2. Completar las fechas de fin (end_date) para los despliegues finalizados\n"
                    f"3. Si el despliegue está activo, asignar una fecha estimada de fin\n"
                    f"4. Exportar nuevamente el proyecto y reintentar el procesamiento"
                )
            elif col in ["latitude", "longitude"]:
                coord_type = "latitud" if col == "latitude" else "longitud"
                error_detail = (
                    f"⚠️ DATOS INCOMPLETOS EN COORDENADAS\n\n"
                    f"Se detectaron {_format_count(num_missing)} de {_format_count(total_rows)} despliegues sin {coord_type} válida.\n\n"
                    f"CAUSA PROBABLE:\n"
                    f"• El campo '{col}' en deployments.csv contiene valores vacíos\n"
                    f"• Coordenadas fuera del rango válido ({'-90 a 90' if col == 'latitude' else '-180 a 180'} grados)\n\n"
                    f"ACCIÓN REQUERIDA:\n"
                    f"1. Revisar las coordenadas de los despliegues en Wildlife Insights\n"
                    f"2. Completar las coordenadas faltantes con valores GPS válidos\n"
                    f"3. Verificar que las coordenadas estén en formato decimal (no grados/minutos/segundos)\n"
                    f"4. Exportar nuevamente el proyecto y reintentar el procesamiento"
                )
            else:  # deploymentID
                error_detail = (
                    f"⚠️ DATOS INCOMPLETOS EN IDENTIFICADORES\n\n"
                    f"Se detectaron {_format_count(num_missing)} de {_format_count(total_rows)} despliegues sin identificador (deploymentID).\n\n"
                    f"CAUSA PROBABLE:\n"
                    f"• El campo 'deployment_id' en deployments.csv contiene valores vacíos\n\n"
                    f"ACCIÓN REQUERIDA:\n"
                    f"1. Revisar el archivo deployments.csv en Wildlife Insights\n"
                    f"2. Asignar identificadores únicos a todos los despliegues\n"
                    f"3. Exportar nuevamente el proyecto y reintentar el procesamiento"
                )
            
            raise RuntimeError(error_detail)

    # Tabla de medios
    _progress(
        report_progress,
        40,
        "Construyendo media.csv con la referencia, fecha de captura y vínculo de cada archivo multimedia.",
    )

    sort_cols = [c for c in ["image_id", "timestamp_iso", "filename", "deployment_id"] if c in images.columns]
    img_sorted = images.sort_values(sort_cols).copy() if sort_cols else images.copy()

    counts = img_sorted.get("image_id", pd.Series(dtype=object)).value_counts(dropna=False)
    dup_ids = set(counts[counts > 1].index.tolist())
    within, media_ids = {}, []
    if "image_id" in img_sorted.columns:
        for _, row in img_sorted.iterrows():
            iid = row["image_id"]
            if iid in dup_ids:
                within[iid] = within.get(iid, 0) + 1
                media_ids.append(f"{iid}_{within[iid]:02d}")
            else:
                media_ids.append(iid)
        img_sorted["mediaID"] = media_ids
    else:
        img_sorted["mediaID"] = [f"m{i:06d}" for i in range(1, len(img_sorted) + 1)]

    med_out = pd.DataFrame()
    med_out["mediaID"] = img_sorted["mediaID"]
    med_out["deploymentID"] = img_sorted.get("deployment_id", pd.Series([pd.NA] * len(img_sorted)))
    med_out["timestamp"] = img_sorted.get("timestamp_iso", pd.Series([pd.NA] * len(img_sorted)))
    med_out["filePath"] = img_sorted.get("location", pd.Series([pd.NA] * len(img_sorted)))
    if "filename" in img_sorted.columns:
        med_out["fileMediatype"] = img_sorted["filename"].astype(str).apply(ext_to_mediatype)
        include_if_any(med_out, "fileName", img_sorted["filename"])
    else:
        med_out["fileMediatype"] = "application/octet-stream"
    med_out["filePublic"] = False
    
    # Mapear favorite desde highlighted
    if "highlighted" in img_sorted.columns:
        include_if_any(med_out, "favorite", img_sorted["highlighted"])
    
    # individual_animal_notes → mediaComments
    if "individual_animal_notes" in img_sorted.columns:
        def _create_media_comments(val):
            """Transfiere las notas del registro de origen a los comentarios del archivo."""
            if pd.isna(val):
                return pd.NA
            
            val_normalized = str(val).strip()
            
            # Solo valores completamente vacíos se convierten a pd.NA
            if val_normalized == "":
                return pd.NA
            
            # Todos los demás valores son comentarios válidos y se conservan tal cual
            return val_normalized
        
        media_comments = img_sorted["individual_animal_notes"].apply(_create_media_comments)
        include_if_any(med_out, "mediaComments", media_comments)

    cap_value = pd.NA
    if "project_sensor_method" in projects.columns:
        raw = projects["project_sensor_method"].dropna().astype(str).str.strip()
        if not raw.empty:
            cap_value = map_capture_method_from_text(raw.iloc[0])
    if pd.isna(cap_value):
        cap_value = "activityDetection"
    med_out["captureMethod"] = pd.Series(cap_value, index=med_out.index)

    # Verificaciones
    for col in ["mediaID", "deploymentID", "timestamp", "filePath", "fileMediatype", "filePublic"]:
        if med_out[col].isna().sum() > 0:
            num_missing = med_out[col].isna().sum()
            total_rows = len(med_out)
            
            # Mensajes específicos según el campo
            if col == "timestamp":
                error_detail = (
                    f"⚠️ DATOS INCOMPLETOS EN ARCHIVOS MULTIMEDIA\n\n"
                    f"Se detectaron {_format_count(num_missing)} de {_format_count(total_rows)} registros sin marca de tiempo (timestamp).\n\n"
                    f"CAUSA PROBABLE:\n"
                    f"• El campo 'timestamp' en images_*.csv contiene valores vacíos o fechas inválidas\n"
                    f"• Metadatos EXIF de las imágenes incompletos o corruptos\n"
                    f"• Formato de fecha/hora incorrecto en Wildlife Insights\n\n"
                    f"ACCIÓN REQUERIDA:\n"
                    f"1. Revisar el archivo images_*.csv en Wildlife Insights\n"
                    f"2. Verificar que todas las imágenes tengan timestamps válidos\n"
                    f"3. Confirmar que el formato sea correcto (YYYY-MM-DD HH:MM:SS)\n"
                    f"4. Exportar nuevamente el proyecto y reintentar el procesamiento"
                )
            elif col == "deploymentID":
                error_detail = (
                    f"⚠️ DATOS INCOMPLETOS EN ARCHIVOS MULTIMEDIA\n\n"
                    f"Se detectaron {_format_count(num_missing)} de {_format_count(total_rows)} registros sin identificador de despliegue.\n\n"
                    f"CAUSA PROBABLE:\n"
                    f"• El campo 'deployment_id' en images_*.csv contiene valores vacíos\n"
                    f"• Imágenes no asociadas a ningún despliegue en Wildlife Insights\n\n"
                    f"ACCIÓN REQUERIDA:\n"
                    f"1. Revisar el archivo images_*.csv en Wildlife Insights\n"
                    f"2. Asociar todas las imágenes a sus despliegues correspondientes\n"
                    f"3. Exportar nuevamente el proyecto y reintentar el procesamiento"
                )
            elif col == "filePath":
                error_detail = (
                    f"⚠️ DATOS INCOMPLETOS EN ARCHIVOS MULTIMEDIA\n\n"
                    f"Se detectaron {_format_count(num_missing)} de {_format_count(total_rows)} registros sin ruta de archivo.\n\n"
                    f"CAUSA PROBABLE:\n"
                    f"• El campo 'location' en images_*.csv contiene valores vacíos\n"
                    f"• URLs de almacenamiento no generadas en Wildlife Insights\n\n"
                    f"ACCIÓN REQUERIDA:\n"
                    f"1. Verificar que todas las imágenes estén correctamente cargadas en Wildlife Insights\n"
                    f"2. Exportar nuevamente el proyecto después de validar las rutas\n"
                    f"3. Reintentar el procesamiento"
                )
            else:
                error_detail = (
                    f"⚠️ DATOS INCOMPLETOS EN ARCHIVOS MULTIMEDIA\n\n"
                    f"Se detectaron {_format_count(num_missing)} de {_format_count(total_rows)} registros con el campo '{col}' vacío o inválido.\n\n"
                    f"ACCIÓN REQUERIDA:\n"
                    f"1. Revisar el archivo images_*.csv en Wildlife Insights\n"
                    f"2. Completar los datos faltantes\n"
                    f"3. Exportar nuevamente el proyecto y reintentar el procesamiento"
                )
            
            raise RuntimeError(error_detail)
    if not med_out["mediaID"].is_unique:
        dups = med_out.loc[med_out["mediaID"].duplicated(), "mediaID"].unique()[:10]
        raise RuntimeError(f"Archivos multimedia con mediaID duplicados: {list(dups)}")

    # Tabla de observaciones
    _progress(
        report_progress,
        70,
        "Construyendo observations.csv con las identificaciones taxonómicas y atributos de cada observación.",
    )

    dep_tz_map = dep_tz  # ya calculado arriba
    img_for_obs = img_sorted.copy()

    obs_out = pd.DataFrame()
    obs_out["observationID"] = "obs_" + img_for_obs["mediaID"].astype(str)
    obs_out["deploymentID"] = img_for_obs.get("deployment_id", pd.Series([pd.NA] * len(img_for_obs)))
    obs_out["mediaID"] = img_for_obs["mediaID"]

    has_start = "start_time" in img_for_obs.columns
    has_end = "end_time" in img_for_obs.columns

    def _to_evt_iso(row):
        tz_hint = dep_tz_map.get(row.get("deployment_id"), timezone_hint)
        if has_start:
            start_raw = row.get("start_time")
            start_iso = to_iso_utc(start_raw, tz_hint=tz_hint) if (start_raw not in [None, ""] and str(start_raw).strip() != "") else row.get("timestamp_iso")
        else:
            start_iso = row.get("timestamp_iso")
        if has_end:
            end_raw = row.get("end_time")
            end_iso = to_iso_utc(end_raw, tz_hint=tz_hint) if (end_raw not in [None, ""] and str(end_raw).strip() != "") else row.get("timestamp_iso")
        else:
            end_iso = row.get("timestamp_iso")
        return start_iso, end_iso

    _evt = img_for_obs.apply(lambda r: _to_evt_iso(r), axis=1, result_type="expand")
    obs_out["eventStart"] = _evt[0]
    obs_out["eventEnd"] = _evt[1]

    obs_out["observationLevel"] = "media"
    
    # Tipo de observación y nombre científico
    classification_results = img_for_obs.apply(classify_observation_and_scientific_name, axis=1, result_type="expand")
    obs_out["observationType"] = classification_results[0]
    obs_out["scientificName"] = classification_results[1]

    include_if_any(obs_out, "vernacularName", img_for_obs.get("common_name"))
    
    # Campos opcionales de observaciones
    
    # number_of_objects → count
    if "number_of_objects" in img_for_obs.columns:
        count_values = pd.to_numeric(img_for_obs["number_of_objects"], errors="coerce")
        include_if_any(obs_out, "count", count_values)
    
    # age → lifeStage
    include_if_any(obs_out, "lifeStage", img_for_obs.get("age"))
    
    # sex → sex. Wildlife Insights puede usar "unknown", pero Camtrap DP
    # define este campo como opcional y restringe sus valores a female/male.
    if "sex" in img_for_obs.columns:
        raw_sex = img_for_obs["sex"]
        normalized_sex = raw_sex.map(_normalize_camtrap_sex)
        unsupported_sex = (
            raw_sex.notna()
            & raw_sex.astype(str).str.strip().ne("")
            & normalized_sex.isna()
        )
        if unsupported_sex.any():
            values = sorted(raw_sex.loc[unsupported_sex].astype(str).str.strip().unique())
            _log(
                logger,
                "[INFO] observations.sex: "
                f"{int(unsupported_sex.sum())} valor(es) no determinados "
                f"({', '.join(values)}) se representaron como vacíos para cumplir "
                "el vocabulario de Camtrap DP.",
            )
        include_if_any(obs_out, "sex", normalized_sex)
    
    # behavior → behavior
    include_if_any(obs_out, "behavior", img_for_obs.get("behavior"))
    
    # individual_id → individualID
    include_if_any(obs_out, "individualID", img_for_obs.get("individual_id"))
    
    # identified_by → classifiedBy
    include_if_any(obs_out, "classifiedBy", img_for_obs.get("identified_by"))
    
    # cv_confidence → classificationProbability (transformar porcentaje a 0-1)
    if "cv_confidence" in img_for_obs.columns:
        def _map_classification_probability(val):
            """Convierte la confianza a una probabilidad entre 0 y 1."""
            if pd.isna(val):
                return pd.NA
            
            try:
                val_str = str(val).strip()
                
                # Manejar strings vacíos
                if val_str == "" or val_str.lower() in ["nan", "none", "null"]:
                    return pd.NA
                
                val_float = float(val_str)
                
                if val_float < 0.0:
                    return pd.NA
                
                # Caso 1: Valor ya está en rango 0-1 (formato decimal)
                if 0.0 <= val_float <= 1.0:
                    return val_float
                
                # Caso 2: Valor en formato porcentaje (> 1.0)
                elif val_float <= 100.0:
                    return val_float / 100.0
                
                # Caso 3: Valor fuera de rango válido (> 100)
                else:
                    return pd.NA
                    
            except (ValueError, TypeError, AttributeError):
                return pd.NA
        
        classification_probs = img_for_obs["cv_confidence"].apply(_map_classification_probability)
        include_if_any(obs_out, "classificationProbability", classification_probs)
    
    # markings → observationTags
    include_if_any(obs_out, "observationTags", img_for_obs.get("markings"))
    
    # individual_animal_notes → observationComments
    if "individual_animal_notes" in img_for_obs.columns:
        def _create_observation_comments(val):
            """Transfiere las notas del registro de origen a los comentarios de la observación."""
            if pd.isna(val):
                return pd.NA
            
            val_normalized = str(val).strip()
            
            if val_normalized == "":
                return pd.NA
            
            return val_normalized
        
        observation_comments = img_for_obs["individual_animal_notes"].apply(_create_observation_comments)
        include_if_any(obs_out, "observationComments", observation_comments)
    
    # bounding_boxes → bboxX, bboxY, bboxWidth, bboxHeight
    if "bounding_boxes" in img_for_obs.columns:
        def _parse_bounding_boxes(val):
            """Convierte los límites de la detección a posición y dimensiones normalizadas."""
            if pd.isna(val):
                return pd.NA, pd.NA, pd.NA, pd.NA
            
            try:
                val_str = str(val).strip()
                
                # Si está vacío, retornar NA
                if val_str == "":
                    return pd.NA, pd.NA, pd.NA, pd.NA
                
                # Buscar el patrón de detectionBox usando regex
                # El patrón debe manejar comillas escapadas: \\"detectionBox\\"
                import re
                pattern = r'detectionBox["\\\s:]*\[([0-9.]+),\s*([0-9.]+),\s*([0-9.]+),\s*([0-9.]+)\]'
                match = re.search(pattern, val_str)
                
                if match:
                    x_min = float(match.group(1))
                    y_min = float(match.group(2))
                    x_max = float(match.group(3))
                    y_max = float(match.group(4))
                    
                    # Calcular dimensiones
                    bbox_x = x_min
                    bbox_y = y_min
                    bbox_width = x_max - x_min
                    bbox_height = y_max - y_min
                    
                    # Validar rangos (coordenadas normalizadas deben estar entre 0 y 1)
                    if (0.0 <= bbox_x <= 1.0 and 0.0 <= bbox_y <= 1.0 and
                        0.0 <= bbox_width <= 1.0 and 0.0 <= bbox_height <= 1.0):
                        return bbox_x, bbox_y, bbox_width, bbox_height
                
                # Si no se pudo parsear o validar, retornar NA
                return pd.NA, pd.NA, pd.NA, pd.NA
                
            except Exception as e:
                return pd.NA, pd.NA, pd.NA, pd.NA
        
        # Parsear bounding boxes
        bbox_parsed = img_for_obs["bounding_boxes"].apply(_parse_bounding_boxes)
        bbox_df = pd.DataFrame(bbox_parsed.tolist(), columns=["bboxX", "bboxY", "bboxWidth", "bboxHeight"])
        
        # Agregar columnas solo si tienen valores válidos
        include_if_any(obs_out, "bboxX", bbox_df["bboxX"])
        include_if_any(obs_out, "bboxY", bbox_df["bboxY"])
        include_if_any(obs_out, "bboxWidth", bbox_df["bboxWidth"])
        include_if_any(obs_out, "bboxHeight", bbox_df["bboxHeight"])

    # Requeridos
    for col in ["observationID", "deploymentID", "eventStart", "eventEnd", "observationLevel", "observationType"]:
        if obs_out[col].isna().sum() > 0:
            raise RuntimeError(f"Observaciones: el campo requerido '{col}' tiene valores vacíos.")

    # Escritura de CSV y descriptor
    _progress(
        report_progress,
        85,
        "Guardando las tres tablas y preparando el descriptor datapackage.json con sus metadatos.",
    )
    _check_cancelled(is_cancelled)

    work_dir = _ensure_work_dir(zip_path, out_dir, overwrite=overwrite)
    if _work_dir_state is not None:
        _work_dir_state["path"] = work_dir
    output_dir = work_dir / "output"
    _check_cancelled(is_cancelled)

    # Alinear a schemas locales si existen
    schema_dir = _schemas_dir()
    schema_paths = None
    if schema_dir:
        dep_schema_path = schema_dir / "deployments-table-schema.json"
        med_schema_path = schema_dir / "media-table-schema.json"
        obs_schema_path = schema_dir / "observations-table-schema.json"
        if dep_schema_path.exists() and med_schema_path.exists() and obs_schema_path.exists():
            dep_out = _align_df_to_local_schema(dep_out, dep_schema_path)
            med_out = _align_df_to_local_schema(med_out, med_schema_path)
            obs_out = _align_df_to_local_schema(obs_out, obs_schema_path)
            schema_paths = {
                "deployments": str(dep_schema_path),
                "media": str(med_schema_path),
                "observations": str(obs_schema_path),
            }

    dep_path = output_dir / "deployments.csv"
    med_path = output_dir / "media.csv"
    obs_path = output_dir / "observations.csv"

    dep_out.to_csv(dep_path, index=False, encoding="utf-8")
    med_out.to_csv(med_path, index=False, encoding="utf-8")
    obs_out.to_csv(obs_path, index=False, encoding="utf-8")
    _check_cancelled(is_cancelled)
    _log(logger, f"[INFO] Escrito: {dep_path}")
    _log(logger, f"[INFO] Escrito: {med_path}")
    _log(logger, f"[INFO] Escrito: {obs_path}")

    # datapackage.json
    dp_obj = _build_datapackage_min(
        work_dir=work_dir,
        dep_df=dep_out,
        med_df=med_out,
        obs_df=obs_out,
        projects=projects,
        timezone_hint=timezone_hint,
        schema_paths=schema_paths,
    )
    coverage_valid, coverage_errors = validate_coverage_metadata(dp_obj)
    if not coverage_valid:
        raise RuntimeError(
            "Metadatos de cobertura inválidos: " + "; ".join(coverage_errors)
        )
    _log(logger, "[INFO] Coberturas espacial, temporal y taxonómica verificadas.")

    dp_path = output_dir / "datapackage.json"
    with open(dp_path, "w", encoding="utf-8") as f:
        json.dump(dp_obj, f, ensure_ascii=False, indent=2)
    _check_cancelled(is_cancelled)
    _log(logger, f"[INFO] Escrito: {dp_path}")

    # Validación estructural con Frictionless
    if validate:
        try:
            _progress(
                report_progress,
                92,
                "Validando con Frictionless la estructura, los tipos de datos y las restricciones del paquete completo.",
            )
            _check_cancelled(is_cancelled)

            report = _validate_descriptor(dp_obj, dp_path.parent)

            if report.valid:
                _log(logger, "[INFO] Datapackage válido (Frictionless).")
            else:
                # Construir un resumen legible compatible con las distintas
                # representaciones de ReportTask usadas por Frictionless 5.x.
                msgs = _frictionless_report_messages(report)
                if not msgs:
                    msgs = [str(report)]
                raise RuntimeError(
                    "La validación estructural con Frictionless encontró inconsistencias: "
                    + "; ".join(msgs[:10])
                )

        except ProcessingCancelled:
            raise
        except Exception as ex:
            if isinstance(ex, RuntimeError) and str(ex).startswith(
                "La validación estructural con Frictionless"
            ):
                raise
            raise RuntimeError(
                "No fue posible completar la validación estructural obligatoria con "
                f"Frictionless. Categoría técnica: {type(ex).__name__}."
            ) from ex


    # ZIP final (opcional)
    if make_zip:
        _progress(
            report_progress,
            95,
            "Creando el ZIP final con las tablas y el descriptor, listo para revisión y entrega al SiB Colombia.",
        )
        _check_cancelled(is_cancelled)
        zip_final = _make_result_zip(work_dir, overwrite=overwrite)
        _log(logger, f"[INFO] ZIP final: {zip_final}")

    _progress(
        report_progress,
        100,
        "Conversión completada: el paquete fue validado y sus archivos están listos para revisión.",
    )
    _check_cancelled(is_cancelled)

    # Verificación final de artefactos
    missing = [p.name for p in [dep_path, med_path, obs_path, dp_path] if (not p.exists()) or p.stat().st_size == 0]
    if missing:
        raise RuntimeError(f"Artefactos no creados o vacíos: {missing}")

    _log(logger, "[OK] Proceso completado.")
    return str(work_dir)


def process_zip(
    zip_path: Path,
    out_dir: Path,
    logger=print,
    report_progress=_progress,
    validate: bool = True,
    make_zip: bool = True,
    overwrite: bool = False,
    timezone_hint: str = "America/Bogota",
    is_cancelled: Callable[[], bool] | None = None,
):
    """Convierte un ZIP de Wildlife Insights y elimina toda salida parcial si falla."""
    work_dir_state: dict[str, Path] = {}
    try:
        return _process_zip_impl(
            zip_path=zip_path,
            out_dir=out_dir,
            logger=logger,
            report_progress=report_progress,
            validate=validate,
            make_zip=make_zip,
            overwrite=overwrite,
            timezone_hint=timezone_hint,
            is_cancelled=is_cancelled,
            _work_dir_state=work_dir_state,
        )
    except Exception:
        work_dir = work_dir_state.get("path")
        if work_dir is not None and work_dir.exists():
            shutil.rmtree(work_dir)
        raise
