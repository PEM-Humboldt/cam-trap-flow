# Copyright (c) 2025-2026 Instituto de Investigación de Recursos Biológicos Alexander von Humboldt (Red OTUS).
# SPDX-License-Identifier: GPL-3.0-or-later

"""Registra los tamaños y los SHA-256 de los módulos listos para empaquetar."""

import json
from hashlib import file_digest
from pathlib import Path

from launcher_runtime import windows_file_version


def main() -> None:
    """Actualiza el manifiesto solo cuando los tres binarios son verificables."""
    manifest_path = Path(__file__).resolve().with_name("suite_manifest.json")
    repository = manifest_path.parent.parent
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    for module in manifest["modules"]:
        executable = repository / module["source"]
        if not executable.is_file():
            raise FileNotFoundError(f"Construya primero el módulo {module['name']}: {executable}")
        if windows_file_version(executable) != module["version"]:
            raise ValueError(f"La versión de {executable.name} no coincide con el manifiesto.")
        module["bytes"] = executable.stat().st_size
        with executable.open("rb") as stream:
            module["sha256"] = file_digest(stream, "sha256").hexdigest().upper()
    temporary = manifest_path.with_suffix(".json.tmp")
    temporary.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary.replace(manifest_path)
    print("Manifiesto actualizado para los tres ejecutables de la suite.")


if __name__ == "__main__":
    main()
