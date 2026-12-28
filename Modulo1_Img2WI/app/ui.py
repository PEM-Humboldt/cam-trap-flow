# Copyright (c) 2025-2026 Instituto de Investigación de Recursos Biológicos Alexander von Humboldt (Red OTUS).
# SPDX-License-Identifier: GPL-3.0-or-later

"""Interfaz gráfica y coordinación asíncrona de Img2WI."""

import os
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Optional

from PyQt5.QtCore import Qt, QTimer, QTime, QObject, pyqtSignal, QThread, QStandardPaths
from PyQt5.QtGui import QIcon, QPixmap, QColor
from PyQt5.QtWidgets import (
    QApplication, QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QFileDialog, QMessageBox, QComboBox, QGroupBox,
    QFrame, QTableWidget, QTableWidgetItem, QProgressBar,
    QHeaderView, QAbstractItemView, QScrollArea,
)

from app.processor import VIDEO_EXTS, VALIDATED_VIDEO_EXTS, APP_VERSION

def resource_path(relative: str) -> str:
    """Resuelve un recurso desde el código fuente o desde un EXE de PyInstaller."""
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
    p1 = (base / relative).resolve()
    if p1.exists():
        return str(p1)
    rel2 = relative.replace("../", "")
    p2 = (base / rel2).resolve()
    return str(p2)


def _interval_text(seconds: float) -> str:
    """Describe el intervalo en español: singular para 1 segundo y coma decimal."""
    if float(seconds) == 1.0:
        return "cada segundo"
    value = f"{float(seconds):g}".replace(".", ",")
    return f"cada {value} segundos"


class VideoProcessorWindow(QWidget):
    """Ventana principal para configurar, ejecutar y revisar una extracción."""
    def __init__(self):
        super().__init__()

        self.input_path: Optional[Path] = None
        documents = QStandardPaths.writableLocation(QStandardPaths.DocumentsLocation)
        self._project_directory = Path(documents) if documents and Path(documents).is_dir() else Path.home()
        self.output_path: Optional[Path] = None

        self.setWindowTitle("Img2WI - Extracción de imágenes desde videos de cámaras trampa")
        self.setMinimumSize(760, 520)
        self.resize(1120, 760)
        self.setWindowIcon(QIcon(resource_path("../resources/icons/app_icon.png")))

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setObjectName("mainScrollArea")
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        content = QWidget()
        content.setObjectName("responsiveContent")
        scroll.setWidget(content)
        outer.addWidget(scroll)

        root = QVBoxLayout(content)
        root.setContentsMargins(18, 16, 18, 12)
        root.setSpacing(10)

        # Encabezado
        header = QFrame()
        header.setObjectName("headerCard")
        header_row = QHBoxLayout(header)
        header_row.setContentsMargins(16, 12, 16, 12)
        header_row.setSpacing(12)

        app_icon = QLabel()
        app_icon.setObjectName("appIcon")
        icon_path = resource_path("../resources/icons/app_icon.png")
        if os.path.exists(icon_path):
            app_icon.setPixmap(QPixmap(icon_path).scaled(44, 44, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        app_icon.setFixedSize(48, 48)
        app_icon.setAlignment(Qt.AlignCenter)
        header_row.addWidget(app_icon)

        heading_col = QVBoxLayout()
        heading_col.setSpacing(2)
        title = QLabel("Img2WI")
        title.setObjectName("productTitle")
        subtitle = QLabel("Videos de cámaras trampa → imágenes para Wildlife Insights")
        subtitle.setObjectName("productSubtitle")
        subtitle.setWordWrap(True)
        heading_col.addWidget(title)
        heading_col.addWidget(subtitle)
        header_row.addLayout(heading_col, 1)

        validated_formats = " · ".join(
            f".{extension.lstrip('.').upper()}"
            for extension in (".mp4", ".mov", ".avi")
        )
        additional_formats = ", ".join(
            f".{extension.lstrip('.').upper()}"
            for extension in sorted(VIDEO_EXTS - VALIDATED_VIDEO_EXTS)
        )
        format_lbl = QLabel(f"Formatos validados\n{validated_formats}")
        format_lbl.setObjectName("formatsLabel")
        format_lbl.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        format_lbl.setToolTip(
            "MP4, MOV y AVI fueron validados con videos institucionales reales. "
            f"Compatibilidad adicional del motor, aún sin validación de campo: {additional_formats}."
        )
        header_row.addWidget(format_lbl)

        version_lbl = QLabel(f"v{APP_VERSION}")
        version_lbl.setObjectName("versionBadge")
        version_lbl.setAlignment(Qt.AlignCenter)
        header_row.addWidget(version_lbl)
        root.addWidget(header)

        steps = QLabel(
            "<b>1</b>&nbsp; Seleccione el proyecto&nbsp;&nbsp;&nbsp;›&nbsp;&nbsp;&nbsp;"
            "<b>2</b>&nbsp; Defina el intervalo&nbsp;&nbsp;&nbsp;›&nbsp;&nbsp;&nbsp;"
            "<b>3</b>&nbsp; Procese y revise los resultados"
        )
        steps.setObjectName("stepsBar")
        steps.setTextFormat(Qt.RichText)
        steps.setAlignment(Qt.AlignCenter)
        root.addWidget(steps)

        # Estado del lote
        self.status_card = QFrame()
        self.status_card.setObjectName("statusCard")
        status_layout = QVBoxLayout(self.status_card)
        status_layout.setContentsMargins(14, 8, 14, 8)
        status_layout.setSpacing(1)
        self.status_title = QLabel()
        self.status_title.setObjectName("statusTitle")
        self.status_detail = QLabel()
        self.status_detail.setObjectName("statusDetail")
        self.status_detail.setWordWrap(True)
        status_layout.addWidget(self.status_title)
        status_layout.addWidget(self.status_detail)
        root.addWidget(self.status_card)

        # Selección y controles
        ctrl_group = QGroupBox("Preparar extracción")
        ctrl_group.setObjectName("controlGroup")
        ctrl_v = QVBoxLayout(ctrl_group)
        ctrl_v.setContentsMargins(14, 16, 14, 12)
        ctrl_v.setSpacing(9)

        project_row = QHBoxLayout()
        self.btn_select = QPushButton("Seleccionar carpeta del proyecto…")
        self.btn_select.setObjectName("secondaryButton")
        self.btn_select.setAccessibleName("Seleccionar carpeta del proyecto")
        self.btn_select.setAccessibleDescription("Abre el selector de carpetas para elegir los videos de entrada.")
        self.btn_select.clicked.connect(self.select_folder)
        project_row.addWidget(self.btn_select)
        project_col = QVBoxLayout()
        project_col.setSpacing(1)
        self.project_label = QLabel("Ningún proyecto seleccionado")
        self.project_label.setObjectName("projectTitle")
        self.project_detail = QLabel("Seleccione la carpeta raíz que contiene los videos de cámaras trampa.")
        self.project_detail.setObjectName("mutedText")
        self.project_detail.setWordWrap(True)
        self.project_detail.setTextInteractionFlags(Qt.TextSelectableByMouse)
        project_col.addWidget(self.project_label)
        project_col.addWidget(self.project_detail)
        project_row.addLayout(project_col, 1)
        ctrl_v.addLayout(project_row)

        row2 = QHBoxLayout()
        interval_label = QLabel("Intervalo entre imágenes:")
        interval_label.setObjectName("fieldLabel")
        row2.addWidget(interval_label)
        self.offset_selector = QComboBox()
        self.offset_selector.addItem("0,5 segundos", 0.5)
        self.offset_selector.addItem("1 segundo · recomendado", 1.0)
        for seconds in (2, 3, 4, 5):
            self.offset_selector.addItem(f"{seconds} segundos", float(seconds))
        self.offset_selector.setCurrentIndex(1)
        self.offset_selector.setMinimumWidth(190)
        self.offset_selector.setAccessibleName("Intervalo entre imágenes")
        self.offset_selector.setAccessibleDescription(
            "Define cada cuántos segundos del video se extrae una imagen."
        )
        self.offset_selector.currentIndexChanged.connect(self._on_offset_changed)
        row2.addWidget(self.offset_selector)
        self.offset_hint = QLabel()
        self.offset_hint.setObjectName("mutedText")
        self.offset_hint.setWordWrap(True)
        row2.addWidget(self.offset_hint, 1)
        ctrl_v.addLayout(row2)

        row3 = QHBoxLayout()
        self.btn_start = QPushButton("Iniciar extracción")
        self.btn_start.setObjectName("primaryButton")
        self.btn_start.setAccessibleDescription("Inicia la extracción de imágenes de todos los videos compatibles.")
        self.btn_start.setEnabled(False)  # Deshabilitado hasta que haya carpeta
        self.btn_start.clicked.connect(self.start_processing)

        self.btn_cancel = QPushButton("Cancelar extracción")
        self.btn_cancel.setObjectName("dangerButton")
        self.btn_cancel.setAccessibleDescription(
            "Detiene el procesamiento y elimina todas las imágenes parciales de esta ejecución."
        )
        self.btn_cancel.setEnabled(False)  # Solo habilitado durante el procesamiento
        self.btn_cancel.clicked.connect(self.cancel_processing)

        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        self.progress.setValue(0)
        self.progress.setTextVisible(True)
        self.progress.setFormat("%p%")
        self.progress.setAccessibleName("Progreso del procesamiento")

        row3.addWidget(self.btn_start)
        row3.addWidget(self.btn_cancel)
        row3.addWidget(self.progress, 1)
        ctrl_v.addLayout(row3)

        row4 = QHBoxLayout()
        self.btn_open_out = QPushButton("Abrir carpeta de resultados")
        self.btn_open_out.setObjectName("secondaryButton")
        self.btn_open_out.setAccessibleDescription("Abre en el Explorador la carpeta de imágenes generadas.")
        self.btn_open_out.setEnabled(False)
        self.btn_open_out.clicked.connect(self.open_output_folder)

        self.btn_clear = QPushButton("Preparar nueva extracción")
        self.btn_clear.setObjectName("secondaryButton")
        self.btn_clear.setAccessibleDescription("Restablece la interfaz para preparar una nueva ejecución.")
        self.btn_clear.setEnabled(False)
        self.btn_clear.clicked.connect(self.reset_ui)

        row4.addStretch(1)
        row4.addWidget(self.btn_open_out)
        row4.addWidget(self.btn_clear)
        ctrl_v.addLayout(row4)

        root.addWidget(ctrl_group)

        # Registro del proceso
        log_group = QGroupBox("Registro del proceso")
        log_group.setObjectName("logGroup")
        log_layout = QVBoxLayout(log_group)
        log_layout.setContentsMargins(10, 14, 10, 8)
        log_layout.setSpacing(5)
        self.log_table = QTableWidget(0, 3)
        self.log_table.setHorizontalHeaderLabels(["Hora", "Tipo", "Mensaje"])
        header_view = self.log_table.horizontalHeader()
        header_view.setSectionResizeMode(0, QHeaderView.Fixed)
        header_view.setSectionResizeMode(1, QHeaderView.Fixed)
        header_view.setSectionResizeMode(2, QHeaderView.Stretch)
        self.log_table.setColumnWidth(0, 78)
        self.log_table.setColumnWidth(1, 92)
        self.log_table.verticalHeader().setVisible(False)
        self.log_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.log_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.log_table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.log_table.setAlternatingRowColors(True)
        self.log_table.setShowGrid(False)
        self.log_table.setMinimumHeight(170)
        self.log_table.setAccessibleName("Registro del proceso")
        self.log_table.setAccessibleDescription("Mensajes cronológicos del procesamiento de videos.")
        log_layout.addWidget(self.log_table, 1)

        self._add_log("info", "Esperando acción del usuario…")

        self.timer_label = QLabel("Tiempo: 00:00")
        self.timer_label.setObjectName("timerLabel")
        self.timer_label.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        log_layout.addWidget(self.timer_label)
        root.addWidget(log_group, 1)

        self.timer = QTimer(self)
        self.time_elapsed = QTime(0, 0)
        self.timer.timeout.connect(self.update_timer)

        # Cita sugerida
        footer_row = QHBoxLayout()
        footer_row.setSpacing(10)
        logo_lbl = QLabel()
        logo_path = resource_path("../resources/icons/logo_humboldt.png")
        if os.path.exists(logo_path):
            pix = QPixmap(logo_path)
            logo_lbl.setPixmap(pix.scaledToHeight(88, Qt.SmoothTransformation))
        logo_lbl.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        footer_row.addWidget(logo_lbl)

        full_citation = (
            "Acevedo, C. C., & Diaz-Pulido, A. (2026). Img2WI: extracción de imágenes "
            "desde videos de cámaras trampa para creación de proyectos de fototrampeo "
            "en Wildlife Insights. [Primer módulo del aplicativo CamTrapFlow]. En: "
            "Acevedo, C. C., & Diaz-Pulido, A. (2026). CamTrapFlow (CTF) Herramienta "
            "de trabajo de escritorio, abierto y reproducible, para procesar y analizar "
            "datos de biodiversidad obtenidos por fototrampeo (v1.1.0) [Software]. "
            "Red OTUS, Instituto de Investigación de Recursos Biológicos Alexander von Humboldt."
        )
        citation_html = full_citation.replace(
            "Img2WI: extracción de imágenes desde videos de cámaras trampa para creación "
            "de proyectos de fototrampeo en Wildlife Insights.",
            "<i>Img2WI: extracción de imágenes desde videos de cámaras trampa para creación "
            "de proyectos de fototrampeo en Wildlife Insights</i>.",
        )
        cite_lbl = QLabel(f"<b>Cita sugerida:</b> {citation_html}")
        cite_lbl.setObjectName("footerText")
        cite_lbl.setToolTip(full_citation)
        cite_lbl.setWordWrap(True)
        cite_lbl.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        footer_row.addWidget(cite_lbl, 1)

        copy_citation_btn = QPushButton("Copiar cita")
        copy_citation_btn.setObjectName("citationButton")
        copy_citation_btn.setToolTip("Copiar la cita sugerida al portapapeles")
        copy_citation_btn.setAccessibleName("Copiar cita sugerida")
        copy_citation_btn.clicked.connect(
            lambda: self._copy_citation(full_citation, copy_citation_btn)
        )
        footer_row.addWidget(copy_citation_btn)

        footer_version = QLabel(f"Img2WI v{APP_VERSION}")
        footer_version.setObjectName("footerText")
        footer_version.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        footer_row.addWidget(footer_version)
        root.addLayout(footer_row)

        # Estilos y accesibilidad
        self.setStyleSheet("""
            QWidget { color: #24333A; font-size: 10pt; }
            VideoProcessorWindow { background: #F5F7F8; }
            QFrame#headerCard {
                background: #FFFFFF; border: 1px solid #D8E0E4; border-radius: 8px;
            }
            QLabel#productTitle { color: #163F4C; font-size: 19px; font-weight: 700; }
            QLabel#productSubtitle { color: #445A64; font-size: 10pt; }
            QLabel#formatsLabel { color: #5F7078; font-size: 8.5pt; }
            QPushButton#citationButton {
                color: #164E63; background: transparent; border: 1px solid #8FB5C1;
                border-radius: 5px; padding: 5px 9px; font-size: 8.5pt;
            }
            QPushButton#citationButton:hover { background: #E8F3F6; }
            QLabel#versionBadge {
                color: #FFFFFF; background: #164E63; border-radius: 10px;
                padding: 4px 8px; font-size: 8.5pt; font-weight: 700;
            }
            QLabel#stepsBar {
                color: #35515C; background: #EAF2F4; border: 1px solid #D3E2E6;
                border-radius: 6px; padding: 7px 10px;
            }
            QFrame#statusCard {
                background: #EEF3F5; border: 1px solid #D7E0E3;
                border-left: 4px solid #78909C; border-radius: 6px;
            }
            QFrame#statusCard[state="ready"], QFrame#statusCard[state="running"] {
                background: #EAF4F7; border-left-color: #16738A;
            }
            QFrame#statusCard[state="success"] {
                background: #EAF6EF; border-left-color: #18794E;
            }
            QFrame#statusCard[state="warning"], QFrame#statusCard[state="cancelled"] {
                background: #FFF7E6; border-left-color: #9A6700;
            }
            QFrame#statusCard[state="error"] {
                background: #FDECEC; border-left-color: #B42318;
            }
            QLabel#statusTitle, QLabel#projectTitle, QLabel#fieldLabel {
                color: #24333A; font-weight: 700;
            }
            QLabel#statusDetail, QLabel#mutedText, QLabel#timerLabel, QLabel#footerText {
                color: #5D6D74; font-size: 9pt;
            }
            QGroupBox {
                background: #FFFFFF; font-weight: 700; border: 1px solid #D8E0E4;
                border-radius: 7px; margin-top: 9px;
            }
            QGroupBox::title {
                subcontrol-origin: margin; subcontrol-position: top left;
                color: #294A56; padding: 0 7px; left: 7px;
            }
            QPushButton {
                min-height: 30px; background: #FFFFFF; border: 1px solid #B8C5CA;
                border-radius: 5px; padding: 2px 12px; font-weight: 600;
            }
            QPushButton:hover { background: #EDF3F5; border-color: #78909C; }
            QPushButton:focus, QComboBox:focus { border: 2px solid #16738A; }
            QPushButton:disabled { color: #8D999E; background: #EEF1F2; border-color: #D7DDE0; }
            QPushButton#primaryButton {
                color: #FFFFFF; background: #146C7C; border-color: #146C7C;
            }
            QPushButton#primaryButton:hover { background: #105B69; }
            QPushButton#primaryButton:disabled {
                color: #8D999E; background: #EEF1F2; border-color: #D7DDE0;
            }
            QPushButton#dangerButton:enabled {
                color: #9B1C1C; background: #FFF7F7; border-color: #D99A9A;
            }
            QComboBox {
                min-height: 30px; background: #FFFFFF; border: 1px solid #B8C5CA;
                border-radius: 5px; padding: 1px 8px;
            }
            QProgressBar {
                min-height: 20px; border: 1px solid #C5D0D4; border-radius: 5px;
                background: #EEF2F3; text-align: center; font-weight: 600;
            }
            QProgressBar::chunk { background: #2A7F62; border-radius: 4px; }
            QTableWidget {
                background: #FFFFFF; alternate-background-color: #F7F9FA;
                border: 1px solid #E0E6E8; selection-background-color: #DCECEF;
                selection-color: #24333A;
            }
            QHeaderView::section {
                color: #40545D; background: #EEF2F3; border: none;
                border-right: 1px solid #DCE3E6; padding: 6px; font-weight: 700;
            }
        """)

        QWidget.setTabOrder(self.btn_select, self.offset_selector)
        QWidget.setTabOrder(self.offset_selector, self.btn_start)
        QWidget.setTabOrder(self.btn_start, self.btn_cancel)
        QWidget.setTabOrder(self.btn_cancel, self.btn_open_out)
        QWidget.setTabOrder(self.btn_open_out, self.btn_clear)
        self._on_offset_changed()
        self._set_status(
            "idle",
            "Listo para comenzar",
            "Seleccione un proyecto para identificar los videos compatibles.",
        )

        # Se conservan referencias explícitas para evitar que Qt destruya los
        # objetos mientras el lote sigue activo.
        self.thread: Optional[QThread] = None
        self.worker: Optional["Worker"] = None
        self._close_requested = False

    @staticmethod
    def _copy_citation(citation: str, button: QPushButton) -> None:
        """Copia la cita sugerida y confirma la acción en el mismo botón."""
        QApplication.clipboard().setText(citation)
        button.setText("Cita copiada")
        QTimer.singleShot(1800, lambda: button.setText("Copiar cita"))

    def _set_status(self, state: str, title: str, detail: str):
        """Actualiza el resumen visible sin depender únicamente del color."""
        self.status_card.setProperty("state", state)
        self.status_title.setText(title)
        self.status_detail.setText(detail)
        self.status_card.setAccessibleName(title)
        self.status_card.setAccessibleDescription(detail)
        self.status_card.style().unpolish(self.status_card)
        self.status_card.style().polish(self.status_card)
        self.status_card.update()

    def _on_offset_changed(self, *_):
        """Explica en lenguaje directo el intervalo seleccionado."""
        seconds = self.offset_selector.currentData()
        if seconds == 0.5:
            hint = "Extrae 2 imágenes por segundo; útil cuando el animal aparece brevemente."
        elif seconds == 1.0:
            hint = "Extrae 1 imagen por segundo; opción recomendada para uso general."
        else:
            hint = f"Extrae 1 imagen {_interval_text(seconds)}."
        self.offset_hint.setText(hint)

    def _add_log(self, level: str, message: str):
        """Añade al registro un mensaje con etiqueta y color según su nivel."""
        colors = {
            "info": QColor("#176B87"),
            "warn": QColor("#8A6100"),
            "ok": QColor("#18794E"),
            "error": QColor("#B42318"),
        }
        labels = {"info": "INFO", "warn": "AVISO", "ok": "ÉXITO", "error": "ERROR"}
        row = self.log_table.rowCount()
        self.log_table.insertRow(row)

        titem = QTableWidgetItem(datetime.now().strftime("%H:%M:%S"))
        litem = QTableWidgetItem(labels.get(level, "INFO"))
        mitem = QTableWidgetItem(message)

        col = colors.get(level, QColor("#1f77b4"))
        litem.setForeground(col)
        mitem.setForeground(col)

        self.log_table.setItem(row, 0, titem)
        self.log_table.setItem(row, 1, litem)
        self.log_table.setItem(row, 2, mitem)
        self.log_table.scrollToBottom()

    def _log_from_backend(self, text: str):
        """Convierte los prefijos del backend en niveles del registro visual."""
        msg = (text or "").strip()
        lvl = "info"
        if msg.startswith("✅"):
            lvl = "ok"
            msg = msg.lstrip("✅ ").strip()
        elif msg.startswith("⚠️"):
            lvl = "warn"
            msg = msg.lstrip("⚠️ ").strip()
        elif msg.startswith("❌"):
            lvl = "error"
            msg = msg.lstrip("❌ ").strip()
        elif msg.startswith("🛑"):
            lvl = "warn"
            msg = msg.lstrip("🛑 ").strip()
        elif msg.startswith("🔵"):
            lvl = "info"
            msg = msg.lstrip("🔵 ").strip()
        self._add_log(lvl, msg)

    def reset_ui(self):
        """Restablece rutas, registro, progreso, cronómetro y controles."""
        self.input_path = None
        self.output_path = None
        self.project_label.setText("Ningún proyecto seleccionado")
        self.project_detail.setText("Seleccione la carpeta raíz que contiene los videos de cámaras trampa.")
        self.log_table.setRowCount(0)
        self._add_log("info", "Esperando acción del usuario…")

        self.progress.setValue(0)
        self.time_elapsed = QTime(0, 0)
        self.timer_label.setText("Tiempo: 00:00")
        self._set_status(
            "idle",
            "Listo para comenzar",
            "Seleccione un proyecto para identificar los videos compatibles.",
        )

        # Una nueva ejecución siempre comienza seleccionando un proyecto.
        self.btn_select.setEnabled(True)
        self.offset_selector.setEnabled(True)
        self.btn_start.setEnabled(False)
        self.btn_cancel.setEnabled(False)
        self.btn_open_out.setEnabled(False)
        self.btn_clear.setEnabled(False)

    def _is_processing(self) -> bool:
        """Indica si existe un hilo de procesamiento activo."""
        return bool(self.thread and self.thread.isRunning())

    def _confirm_close_during_processing(self) -> bool:
        """Solicita confirmación antes de cancelar un lote para cerrar."""
        dialog = QMessageBox(self)
        dialog.setIcon(QMessageBox.Warning)
        dialog.setWindowTitle("Procesamiento en curso")
        dialog.setText("Hay un procesamiento de videos en curso.")
        dialog.setInformativeText(
            "Si cancela y sale, se detendrá el video actual y se eliminarán todas las imágenes "
            "y la carpeta parcial de esta ejecución."
        )
        cancel_and_exit = dialog.addButton(
            "Cancelar procesamiento y salir",
            QMessageBox.DestructiveRole,
        )
        keep_processing = dialog.addButton(
            "Continuar procesando",
            QMessageBox.RejectRole,
        )
        dialog.setDefaultButton(keep_processing)
        dialog.exec_()
        return dialog.clickedButton() is cancel_and_exit

    def closeEvent(self, event):
        """Evita destruir la ventana mientras el worker o FFmpeg siguen activos."""
        if not self._is_processing():
            event.accept()
            return

        if self._close_requested:
            event.ignore()
            return

        if not self._confirm_close_during_processing():
            event.ignore()
            return

        self._close_requested = True
        self._set_status(
            "warning",
            "Cancelando de forma segura",
            "Se detendrá el video actual y se eliminarán los resultados parciales antes de cerrar.",
        )
        self.setEnabled(False)
        self.setWindowTitle("Img2WI - Cancelando de forma segura…")
        self.cancel_processing()
        event.ignore()

    def _on_thread_finished(self):
        """Libera referencias y completa un cierre solicitado por el usuario."""
        self.worker = None
        self.thread = None
        if self._close_requested:
            self.close()

    def open_output_folder(self):
        """Abre los resultados en el Explorador de Windows si la carpeta existe."""
        try:
            if self.output_path and self.output_path.exists():
                os.startfile(str(self.output_path))
            else:
                QMessageBox.information(self, "Abrir carpeta", "La carpeta de salida no existe todavía.")
        except Exception as e:
            QMessageBox.warning(self, "Abrir carpeta", f"No se pudo abrir la carpeta: {e}")

    # Extensiones conocidas que se reportan al usuario pero no se procesan.
    _OTHER_KNOWN_VIDEO_EXTS = frozenset({".flv", ".mpg", ".mpeg", ".webm", ".ts", ".vob"})

    def _scan_videos(self, base: Path):
        """Clasifica recursivamente videos admitidos y extensiones conocidas."""
        all_files = list(base.rglob("*"))
        vids_ok   = [p for p in all_files if p.suffix.lower() in VIDEO_EXTS]
        vids_skip = [p for p in all_files if p.suffix.lower() in self._OTHER_KNOWN_VIDEO_EXTS]
        return vids_ok, vids_skip, all_files

    def select_folder(self):
        """Selecciona y valida un proyecto antes de habilitar el procesamiento."""
        folder = QFileDialog.getExistingDirectory(
            self, "Seleccionar la carpeta del proyecto que contiene los videos",
            str(self._project_directory if self._project_directory.is_dir() else Path.home()),
        )
        if not folder:
            self._add_log("warn", "No se seleccionó ningún proyecto.")
            return

        self.input_path = Path(folder)
        self._project_directory = self.input_path

        ts = time.strftime("%H-%M-%S_%d_%m_%Y")
        self.output_path = self.input_path.parent / f"Img2WI_{self.input_path.name}_{ts}"

        vids_ok, vids_skip, all_files = self._scan_videos(self.input_path)
        if not all_files:
            QMessageBox.information(self, "Carpeta vacía", "La carpeta seleccionada está vacía.")
            self._add_log("warn", "Carpeta vacía.")
            self.project_label.setText(self.input_path.name)
            self.project_detail.setText(str(self.input_path))
            self._set_status("warning", "Proyecto sin archivos", "Seleccione una carpeta que contenga videos.")
            self.btn_start.setEnabled(False)
            return
        if not vids_ok:
            sample = "\n".join(f"• {p.name}" for p in vids_skip[:10])
            soportados = ", ".join(f".{e.lstrip('.').upper()}" for e in sorted(VIDEO_EXTS))
            QMessageBox.information(
                self, "Formatos no soportados",
                "No se encontraron videos compatibles en la carpeta seleccionada.\n"
                f"Formatos compatibles: {soportados}" +
                (f"\n\nEjemplos no compatibles:\n{sample}" if sample else "") +
                ("\n…" if len(vids_skip) > 10 else "")
            )
            self._add_log("warn", "No se encontraron videos compatibles.")
            self.project_label.setText(self.input_path.name)
            self.project_detail.setText(str(self.input_path))
            self._set_status(
                "warning",
                "Proyecto sin videos compatibles",
                f"Use alguno de estos formatos: {soportados}.",
            )
            self.btn_start.setEnabled(False)
            return

        self._add_log("ok",   f"Proyecto: {self.input_path}")
        self._add_log("info", f"Salida: {self.output_path}")
        unvalidated = [
            video for video in vids_ok
            if video.suffix.lower() not in VALIDATED_VIDEO_EXTS
        ]
        if unvalidated:
            extensions = ", ".join(
                sorted({video.suffix.upper() for video in unvalidated})
            )
            self._add_log(
                "warn",
                f"{len(unvalidated)} video(s) usan {extensions}: el motor los admite, "
                "pero estos formatos aún no han sido validados con material institucional.",
            )
        if vids_skip:
            self._add_log("warn", f"Se omitirán {len(vids_skip)} videos con formato no compatible.")

        self.project_label.setText(self.input_path.name)
        omitted = f" · {len(vids_skip)} no compatibles" if vids_skip else ""
        video_label = "video compatible" if len(vids_ok) == 1 else "videos compatibles"
        self.project_detail.setText(
            f"{len(vids_ok)} {video_label}{omitted}\n{self.input_path}"
        )
        self._set_status(
            "ready",
            "Proyecto listo para procesar",
            f"Se procesará {len(vids_ok)} video y la salida se guardará junto al proyecto."
            if len(vids_ok) == 1 else
            f"Se procesarán {len(vids_ok)} videos y la salida se guardará junto al proyecto.",
        )

        self.btn_start.setEnabled(bool(vids_ok))

    def start_processing(self):
        """Inicia el lote en un QThread y bloquea cambios de configuración."""
        if not self.input_path:
            QMessageBox.warning(self, "Proyecto no seleccionado", "Primero debes seleccionar una carpeta con videos.")
            return

        offset = float(self.offset_selector.currentData())

        # Los controles de entrada permanecen bloqueados mientras el worker
        # utiliza sus valores.
        self.progress.setValue(0)
        self.btn_select.setEnabled(False)
        self.offset_selector.setEnabled(False)
        self.btn_start.setEnabled(False)
        self.btn_cancel.setEnabled(True)
        self.btn_open_out.setEnabled(False)
        self.btn_clear.setEnabled(False)
        self._add_log("info", "Iniciando procesamiento…")
        self._set_status(
            "running",
            "Procesamiento en curso",
            f"Extrayendo imágenes {_interval_text(offset)}. Puede cancelar de forma segura.",
        )

        self.time_elapsed = QTime(0, 0)
        self.timer_label.setText("Tiempo: 00:00")
        self.timer.start(1000)

        self.worker = Worker(self.input_path, self.output_path, offset)
        self.thread = QThread()
        self.worker.moveToThread(self.thread)

        # Todas las actualizaciones visuales regresan al hilo principal por
        # medio de señales de Qt.
        self.thread.started.connect(self.worker.run)
        self.worker.status.connect(self._log_from_backend)
        self.worker.progress.connect(self.progress.setValue)
        self.worker.finished.connect(self.finish_processing)
        self.worker.finished.connect(self.thread.quit)
        self.worker.finished.connect(self.worker.deleteLater)
        self.thread.finished.connect(self._on_thread_finished)
        self.thread.finished.connect(self.thread.deleteLater)

        self.thread.start()

    def cancel_processing(self):
        """Solicita la cancelación del lote y actualiza el estado visible."""
        if self.worker:
            self.worker.request_cancel()
            self._add_log("warn", "Cancelando el procesamiento y eliminando resultados parciales…")
            self._set_status(
                "warning",
                "Cancelando de forma segura",
                "Se detendrá el video actual y se eliminarán las imágenes y la carpeta parciales.",
            )
            self.btn_cancel.setEnabled(False)

    def update_timer(self):
        """Actualiza el tiempo visible; se invoca cada segundo desde QTimer."""
        self.time_elapsed = self.time_elapsed.addSecs(1)
        self.timer_label.setText(f"Tiempo: {self.time_elapsed.toString('mm:ss')}")

    def finish_processing(self, result):
        """Presenta el resultado estructurado y habilita las acciones válidas."""
        self.timer.stop()
        tiempo = self.time_elapsed.toString("mm:ss")
        self.timer_label.setText(f"Duración: {tiempo}")

        # Si la finalización responde a "Cancelar procesamiento y salir", el
        # backend ya registró el resultado y el cierre se completará cuando el
        # QThread emita finished. No se muestran diálogos adicionales.
        if self._close_requested:
            return

        if result.status == "cancelled":
            if result.output_removed and result.images_generated == 0:
                message = (
                    "El procesamiento fue cancelado por el usuario. No se conservaron imágenes y se "
                    "eliminó la carpeta de resultados parciales. Seleccione «Preparar nueva extracción» para iniciar "
                    "una nueva ejecución."
                )
                self._add_log("warn", message)
                self._set_status("cancelled", "Procesamiento cancelado", message)
                QMessageBox.information(self, "Procesamiento cancelado", message)
            else:
                message = (
                    "El procesamiento fue cancelado, pero no fue posible eliminar todos los resultados "
                    "parciales. Revise la carpeta de salida antes de iniciar otra ejecución."
                )
                self._add_log("error", message)
                self._set_status("error", "Cancelación incompleta", message)
                QMessageBox.critical(self, "Cancelación incompleta", message)
            self.progress.setValue(0)
        elif result.status == "success":
            self._add_log(
                "ok",
                f"Procesamiento completado correctamente. Videos: {result.videos_succeeded} · "
                f"Imágenes: {result.images_generated}",
            )
            self._set_status(
                "success",
                "Procesamiento completado",
                f"{result.videos_succeeded} videos procesados · {result.images_generated} imágenes generadas.",
            )
            self.progress.setValue(100)
        elif result.status == "partial":
            failed = ", ".join(result.failed_videos) if result.failed_videos else "sin detalle"
            self._add_log(
                "warn",
                f"Procesamiento completado con errores. Exitosos: {result.videos_succeeded} · "
                f"Fallidos: {result.videos_failed} · Imágenes: {result.images_generated}. "
                f"Videos con error: {failed}",
            )
            self._set_status(
                "warning",
                "Procesamiento completado con novedades",
                f"{result.videos_succeeded} videos exitosos · {result.videos_failed} con error · "
                f"{result.images_generated} imágenes.",
            )
        elif result.status == "empty":
            self._add_log("warn", "No se encontraron videos compatibles para procesar.")
            self._set_status(
                "warning",
                "Sin videos para procesar",
                "No se encontraron videos compatibles en el proyecto seleccionado.",
            )
        else:
            failed = ", ".join(result.failed_videos) if result.failed_videos else "No disponible"
            self._add_log(
                "error",
                f"No fue posible completar el procesamiento. Videos con error: {failed}",
            )
            self._set_status(
                "error",
                "No se pudo completar el procesamiento",
                f"Videos con error: {failed}.",
            )

        self.btn_cancel.setEnabled(False)
        self.btn_open_out.setEnabled(
            result.images_generated > 0 and self.output_path is not None and self.output_path.exists()
        )
        self.btn_clear.setEnabled(True)
        self.btn_start.setEnabled(False)


class Worker(QObject):
    """Ejecuta el backend fuera del hilo gráfico y expone señales seguras."""

    finished = pyqtSignal(object)  # ProcessingResult
    status = pyqtSignal(str)
    progress = pyqtSignal(int)

    def __init__(self, input_path: Path, output_path: Path, offset: float):
        super().__init__()
        self.input_path = input_path
        self.output_path = output_path
        self.offset = offset
        self._cancel_requested = False

    def request_cancel(self):
        """Marca el lote para que el backend detenga FFmpeg y revierta la salida."""
        self._cancel_requested = True

    def _should_cancel(self) -> bool:
        """Callback consultado periódicamente durante todo el proceso."""
        return self._cancel_requested

    def _status_cb(self, msg: str):
        """Callback para emitir mensajes de estado al hilo principal."""
        self.status.emit(msg)

    def _progress_cb(self, val: int):
        """Callback para emitir progreso (0-100) al hilo principal."""
        self.progress.emit(int(val))

    def run(self):
        """Ejecuta el lote y siempre emite un ProcessingResult al finalizar."""
        from app.processor import ProcessingResult, process_videos
        try:
            result = process_videos(
                self.input_path,
                self.output_path,
                update_status=self._status_cb,
                update_progress=self._progress_cb,
                offset=self.offset,
                should_cancel=self._should_cancel,
            )
        except Exception as exc:
            self._status_cb(f"❌ Error no controlado durante el procesamiento: {exc}")
            result = ProcessingResult(status="failed")
        self.finished.emit(result)
