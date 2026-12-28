# Copyright (c) 2025-2026 Instituto de Investigación de Recursos Biológicos Alexander von Humboldt (Red OTUS).
# SPDX-License-Identifier: GPL-3.0-or-later

"""Punto de entrada de la aplicación de escritorio Img2WI."""

import sys

from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import QApplication

from app.processor import APP_VERSION
from app.ui import VideoProcessorWindow


def main() -> int:
    """Configura Qt, muestra la ventana principal e inicia el ciclo de eventos."""
    if sys.platform == "win32":
        from ctypes import windll

        windll.shell32.SetCurrentProcessExplicitAppUserModelID(
            "InstitutoHumboldt.CamTrapFlow.Img2WI"
        )
    # Qt exige configurar el escalado antes de crear QApplication.
    QApplication.setAttribute(Qt.AA_EnableHighDpiScaling, True)
    QApplication.setAttribute(Qt.AA_UseHighDpiPixmaps, True)
    # Oculta el botón «?» de los diálogos: la aplicación no ofrece ayuda contextual.
    QApplication.setAttribute(Qt.AA_DisableWindowContextHelpButton, True)

    application = QApplication(sys.argv)
    application.setApplicationName("Img2WI")
    application.setApplicationVersion(APP_VERSION)
    application.setOrganizationName("Instituto Humboldt")

    window = VideoProcessorWindow()
    application.setWindowIcon(window.windowIcon())
    window.showMaximized()
    return application.exec_()


if __name__ == "__main__":
    sys.exit(main())
