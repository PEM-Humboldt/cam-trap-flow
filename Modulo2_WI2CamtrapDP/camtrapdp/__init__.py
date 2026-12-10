"""Conversión de proyectos de Wildlife Insights a Camtrap Data Package."""

__version__ = "1.1.0"
__author__ = "Cristian C. Acevedo, Angélica Diaz-Pulido"
__organization__ = "Instituto Humboldt"
__email__ = "adiaz@humboldt.org.co"

from .processor import ProcessingCancelled, process_zip
from .validator import validate_coverage_metadata, validate_datapackage

__all__ = [
    "ProcessingCancelled",
    "process_zip",
    "validate_coverage_metadata",
    "validate_datapackage",
]
