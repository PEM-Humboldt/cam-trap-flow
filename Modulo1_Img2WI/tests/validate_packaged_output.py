# Copyright (c) 2025-2026 Instituto de Investigación de Recursos Biológicos Alexander von Humboldt (Red OTUS).
# SPDX-License-Identifier: GPL-3.0-or-later

"""Valida un resultado real generado por el ejecutable empaquetado de Img2WI."""

import json
import sys
from pathlib import Path

import piexif


EXPECTED_FIRST_FRAMES = {
    "Bosque_Tropical_Chocoano_cam02_000001_MP4.jpg": "2022:01:03 21:26:10",
    "Paramo_de_Sumapaz_cam02_000001_AVI.jpg": "2025:06:26 16:32:46",
    "Sabana_de_Bogota_cam03_000001_MOV.jpg": "2025:05:14 14:08:14",
}


def decode(value):
    return value.decode("ascii") if isinstance(value, bytes) else value


def main(output_dir: Path, expected_count: int | None = None) -> None:
    images = sorted(output_dir.glob("*.jpg"))
    if expected_count is not None and len(images) != expected_count:
        raise SystemExit(
            f"Se esperaban {expected_count} imágenes; se encontraron {len(images)}."
        )
    if not images:
        raise SystemExit("La carpeta no contiene imágenes JPG para validar.")

    samples = {}
    for name, expected_datetime in EXPECTED_FIRST_FRAMES.items():
        image = output_dir / name
        if not image.is_file():
            raise SystemExit(f"No se encontró la muestra esperada: {name}")
        exif = piexif.load(str(image))
        exif_tags = exif.get("Exif", {})
        actual_datetime = decode(exif_tags.get(piexif.ExifIFD.DateTimeOriginal))
        actual_subseconds = decode(exif_tags.get(piexif.ExifIFD.SubSecTimeOriginal))
        if actual_datetime != expected_datetime or actual_subseconds != "000000":
            raise SystemExit(
                f"Metadatos EXIF inesperados en {name}: {actual_datetime}.{actual_subseconds}; "
                f"se esperaba {expected_datetime}.000000"
            )
        samples[name] = {
            "DateTimeOriginal": actual_datetime,
            "SubSecTimeOriginal": actual_subseconds,
        }

    print(json.dumps({"images": len(images), "samples": samples}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    if len(sys.argv) not in (2, 3):
        raise SystemExit(
            "Uso: python tests/validate_packaged_output.py <carpeta_de_salida> [cantidad_esperada]"
        )
    count = int(sys.argv[2]) if len(sys.argv) == 3 else None
    main(Path(sys.argv[1]), count)
