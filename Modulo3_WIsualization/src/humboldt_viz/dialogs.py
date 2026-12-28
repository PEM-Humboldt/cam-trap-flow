# Copyright (c) 2025-2026 Instituto de Investigación de Recursos Biológicos Alexander von Humboldt (Red OTUS).
# SPDX-License-Identifier: GPL-3.0-or-later

"""Diálogos auxiliares de WIsualization."""

from __future__ import annotations

import re
from html import escape
from pathlib import Path

import pandas as pd
from PyQt5.QtCore import QRect, QStandardPaths, Qt, pyqtSignal
from PyQt5.QtGui import QKeySequence
from PyQt5.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QBoxLayout,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QShortcut,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from .core.csv_export import CSV_EXPORT_FILTER, write_csv_export
from .core.export_names import export_stem
from .core.number_format import format_number
from .core.exclusion_details import (
    DETAIL_COLUMNS,
    EVENT_EVIDENCE,
    IMAGE_EVIDENCE,
    exclusion_details,
    summarize_exclusions,
)
from .core.quality import DEPLOYMENT_RULE_LABELS, IMAGE_RULE_LABELS
from .core.visualization_data import MAX_TIMELINE_STATIONS


def documents_directory() -> Path:
    """Devuelve la carpeta Documentos o la carpeta de usuario."""
    location = QStandardPaths.writableLocation(QStandardPaths.DocumentsLocation)
    return Path(location) if location and Path(location).is_dir() else Path.home()


def suggested_export_path(filename: str) -> str:
    """Sugiere guardar en Descargas o, si no está disponible, en Documentos."""
    downloads = QStandardPaths.writableLocation(QStandardPaths.DownloadLocation)
    directory = Path(downloads) if downloads and Path(downloads).is_dir() else documents_directory()
    return str(directory / filename)


EXCLUSION_COLUMNS = ("Archivo fuente WI", "Fila de ejemplo", "Motivo y ejemplo", "Cantidad")

IMAGE_RULE_EXAMPLES = {
    "TIMESTAMP_INVALID": (
        "En el CSV de imágenes, revise el campo timestamp de la fila indicada.",
        "El campo está vacío o contiene una fecha imposible como 31/02/2026.",
    ),
    "TAXON_INVALID": (
        "Revise el género (genus), la especie (species) y la marca de imagen vacía (is_blank) "
        "en los campos disponibles del archivo.",
        "En species aparece «No CV Result» o la imagen está marcada como vacía.",
    ),
    "DEPLOYMENT_ID_MISSING": (
        "Revise el identificador del evento (deployment_id) en el CSV de imágenes.",
        "La foto tiene fecha y especie, pero el campo deployment_id está vacío.",
    ),
    "IMAGE_DUPLICATE": (
        "Busque filas con el mismo image_id, género (genus) y especie (species). "
        "La herramienta conserva la primera aparición de esa combinación.",
        "La imagen I-10 aparece dos veces con la misma especie.",
    ),
    "DEPLOYMENT_NOT_FOUND": (
        "Busque el deployment_id de la fila en el CSV de eventos del mismo proyecto "
        "y compare también el project_id.",
        "La imagen señala el evento E-01, pero E-01 solo aparece en otro proyecto.",
    ),
    "DEPLOYMENT_PERIOD_INVALID": (
        "Busque el deployment_id de la imagen en el CSV de eventos y revise "
        "start_date y end_date. Para ese evento no se encontró un periodo con ambas fechas legibles y en orden.",
        "El evento E-01 aparece en el archivo, pero le falta la fecha de cierre.",
    ),
    "TIMESTAMP_OUTSIDE_DEPLOYMENT": (
        "Compare el día de captura (timestamp) con los días de inicio y cierre del "
        "evento (start_date y end_date). Se incluyen ambos días y se revisan todos "
        "los periodos utilizables del evento.",
        "La foto se tomó el 8 de mayo y el evento solo estuvo activo del 10 al 20 de mayo.",
    ),
}

DEPLOYMENT_RULE_EXAMPLES = {
    "DEPLOYMENT_ID_MISSING": (
        "Revise el campo deployment_id de la fila indicada en el CSV de eventos.",
        "El evento tiene fechas de operación, pero su identificador está vacío.",
    ),
    "DEPLOYMENT_DATE_INVALID": (
        "Revise los campos start_date y end_date de la fila indicada.",
        "La fecha de inicio figura como 10/05/2026 y la fecha de cierre está vacía.",
    ),
    "DEPLOYMENT_PERIOD_REVERSED": (
        "Compare la fecha y hora de inicio (start_date) con las de cierre (end_date).",
        "El mismo evento figura con inicio el 20 de mayo y cierre el 10 de mayo.",
    ),
    "DEPLOYMENT_DUPLICATE": (
        "Compare project_id, deployment_id, start_date, end_date y, cuando exista, "
        "la temporada (subproject_name). Se conserva la primera coincidencia.",
        "Dentro del mismo proyecto y temporada, E-01 aparece dos veces con el mismo inicio y cierre.",
    ),
}


def fit_dialog_to_screen(dialog, width: int, height: int) -> None:
    """Ajusta el tamaño inicial del diálogo al área visible de la pantalla.

    En portátiles con escala de 150 % el área útil puede medir unos 1280 × 670 px
    lógicos; sin este ajuste, los botones inferiores quedarían bajo la barra de tareas.
    """
    parent = dialog.parentWidget()
    screen = (parent.screen() if parent is not None else None) or QApplication.primaryScreen()
    if screen is None:
        dialog.resize(width, height)
        return
    available = screen.availableGeometry()
    fitted_width = min(width, int(available.width() * 0.95))
    fitted_height = min(height, int(available.height() * 0.92))
    dialog.resize(fitted_width, fitted_height)
    minimum = dialog.minimumSize()
    dialog.setMinimumSize(
        min(minimum.width(), fitted_width), min(minimum.height(), fitted_height)
    )


def _format_count(value: int | float) -> str:
    """Muestra conteos enteros y, si hay decimales, dos cifras con la convención es-CO."""
    if isinstance(value, float) and not float(value).is_integer():
        return format_number(value, 2)
    return format_number(int(value))


class WrappingLabel(QLabel):
    """Mantiene visible el texto completo al cambiar su ancho."""

    def setText(self, text: str) -> None:
        super().setText(text)
        self._fit_height(self.width())

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if event.size().width() != event.oldSize().width():
            self._fit_height(event.size().width())

    def _fit_height(self, width: int) -> None:
        text_width = self.contentsRect().width() - 2 * self.margin()
        if width > 0 and text_width > 0:
            bounds = self.fontMetrics().boundingRect(
                QRect(0, 0, text_width, 0), Qt.TextWordWrap, self.text()
            )
            margins = self.height() - self.contentsRect().height() + 2 * self.margin()
            self.setMinimumHeight(bounds.height() + margins)


class _MetricCard(QFrame):
    def __init__(self, label: str, value: int | float, parent=None):
        super().__init__(parent)
        self.setObjectName("metricCard")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 9, 12, 9)
        layout.setSpacing(2)
        value_label = QLabel(_format_count(value))
        value_label.setObjectName("metricValue")
        description = QLabel(label)
        description.setObjectName("metricLabel")
        description.setWordWrap(True)
        layout.addWidget(value_label)
        layout.addWidget(description)


class CopyableTableWidget(QTableWidget):
    """Tabla de solo lectura con copia por teclado y menú contextual."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.setContextMenuPolicy(Qt.CustomContextMenu)
        self.customContextMenuRequested.connect(self._show_copy_menu)
        QShortcut(QKeySequence.Copy, self, activated=self.copy_selection)

    def copy_selection(self) -> None:
        ranges = self.selectedRanges()
        if not ranges:
            return
        selected = ranges[0]
        rows = []
        for row in range(selected.topRow(), selected.bottomRow() + 1):
            values = []
            for column in range(selected.leftColumn(), selected.rightColumn() + 1):
                item = self.item(row, column)
                values.append(item.text() if item else "")
            rows.append("\t".join(values))
        QApplication.clipboard().setText("\n".join(rows))

    def _show_copy_menu(self, position) -> None:
        menu = QMenu(self)
        action = menu.addAction("Copiar selección")
        action.setEnabled(bool(self.selectedRanges()))
        action.triggered.connect(self.copy_selection)
        menu.exec_(self.viewport().mapToGlobal(position))


class DataSummaryDialog(QDialog):
    """Presenta alcance, calidad e indicadores del proyecto activo."""

    seasons_requested = pyqtSignal()

    def __init__(
        self,
        project_label: str,
        quality,
        indicators: dict,
        parent=None,
        *,
        excluded_images: pd.DataFrame | None = None,
        excluded_deployments: pd.DataFrame | None = None,
        included_deployments: pd.DataFrame | None = None,
        source_images: pd.DataFrame | None = None,
        source_deployments: pd.DataFrame | None = None,
        image_filename: str | None = None,
        deployment_filename: str = "deployments.csv",
        season_message: str = "",
        season_warning: bool = False,
    ):
        super().__init__(parent)
        self.setWindowTitle("Resumen de los datos")
        self.setWindowFlags(
            (self.windowFlags() & ~Qt.WindowContextHelpButtonHint)
            | Qt.WindowMaximizeButtonHint
        )
        self.setMinimumSize(700, 520)
        fit_dialog_to_screen(self, 1080, 720)

        root = QVBoxLayout(self)
        root.setContentsMargins(14, 14, 14, 14)
        root.setSpacing(10)
        title = QLabel("Resumen de los datos del proyecto")
        title.setObjectName("dialogTitle")
        subtitle = QLabel(project_label)
        subtitle.setObjectName("dialogSubtitle")
        subtitle.setWordWrap(True)
        root.addWidget(title)
        root.addWidget(subtitle)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        content = QWidget()
        content_layout = QVBoxLayout(content)
        content_layout.setContentsMargins(0, 0, 0, 0)
        content_layout.setSpacing(10)

        if season_message:
            season_group = QGroupBox("Temporadas de análisis")
            season_layout = QVBoxLayout(season_group)
            self.season_message = QLabel()
            self.season_message.setWordWrap(True)
            self.set_season_message(season_message, season_warning)
            season_layout.addWidget(self.season_message)
            manage = QPushButton("Crear o editar temporadas…")
            manage.clicked.connect(self.seasons_requested.emit)
            season_layout.addWidget(manage, alignment=Qt.AlignLeft)
            content_layout.addWidget(season_group)

        quality_group = QGroupBox("Calidad y disponibilidad")
        quality_layout = QGridLayout(quality_group)
        quality_values = (
            ("Registros disponibles", quality.total_records),
            ("Registros utilizados", quality.included_records),
            ("Registros excluidos", quality.excluded_records),
            ("Eventos de muestreo utilizados", quality.included_deployments),
            ("Eventos de muestreo excluidos", quality.excluded_deployments),
        )
        for index, (label, value) in enumerate(quality_values):
            quality_layout.addWidget(_MetricCard(label, value), index // 3, index % 3)
        content_layout.addWidget(quality_group)

        indicators_group = QGroupBox(
            "Indicadores operacionales y de biodiversidad - independencia de 30 minutos"
        )
        indicators_layout = QGridLayout(indicators_group)
        indicator_values = (
            ("Imágenes", indicators["images"]),
            ("Registros independientes", indicators["independent_records"]),
            ("Estaciones de muestreo", indicators["sampling_stations"]),
            ("Trampas/noche", indicators["camera_nights"]),
            ("Especies", indicators["species"]),
            ("Mamíferos", indicators["mammals"]),
            ("Aves", indicators["birds"]),
            ("Hill q=0 - riqueza", indicators["hill_0"]),
            ("Hill q=1 - exp. Shannon", indicators["hill_1"]),
            ("Hill q=2 - inv. Simpson", indicators["hill_2"]),
        )
        for index, (label, value) in enumerate(indicator_values):
            indicators_layout.addWidget(_MetricCard(label, value), index // 3, index % 3)
        content_layout.addWidget(indicators_group)

        self._project_label = project_label
        project_id = re.sub(
            r"[^\w-]+", "-", project_label.split(" - ", 1)[0]
        ).strip(" -") or "sin-id"
        self._image_filename = image_filename or f"images_{project_id}.csv"
        self._deployment_filename = deployment_filename
        self._indicator_export = pd.DataFrame(
            [
                (project_label, section, label, value)
                for section, metrics in (
                    (quality_group.title(), quality_values),
                    (indicators_group.title(), indicator_values),
                )
                for label, value in metrics
            ],
            columns=("Proyecto", "Sección", "Indicador", "Valor"),
        )
        indicators_button = QPushButton("Exportar indicadores (CSV)…")
        indicators_button.clicked.connect(
            lambda: self._export_summary_csv(self._indicator_export, "indicadores")
        )
        indicators_layout.addWidget(indicators_button, 3, 1, 1, 2, Qt.AlignLeft)
        image_details = exclusion_details(excluded_images, source_images)
        event_details = exclusion_details(excluded_deployments, source_deployments)
        self._exclusion_export = pd.concat(
            [image_details.loc[:, DETAIL_COLUMNS], event_details.loc[:, DETAIL_COLUMNS]],
            ignore_index=True,
        )
        issues = (
            summarize_exclusions(
                image_details, IMAGE_EVIDENCE, included_deployments=included_deployments
            )
            + summarize_exclusions(event_details, EVENT_EVIDENCE)
        )
        issues_group = QGroupBox("Resumen de registros excluidos")
        issues_layout = QVBoxLayout(issues_group)
        if issues:
            table = CopyableTableWidget(len(issues), len(EXCLUSION_COLUMNS))
            table.setHorizontalHeaderLabels(EXCLUSION_COLUMNS)
            table.setEditTriggers(QAbstractItemView.NoEditTriggers)
            table.setSelectionBehavior(QAbstractItemView.SelectItems)
            table.setSelectionMode(QAbstractItemView.ExtendedSelection)
            table.verticalHeader().setVisible(False)
            for row, (source_file, source_row, reason, count) in enumerate(issues):
                for column, value in enumerate((source_file, source_row, reason)):
                    item = QTableWidgetItem(str(value))
                    item.setToolTip(str(value))
                    table.setItem(row, column, item)
                count_item = QTableWidgetItem(_format_count(count))
                count_item.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                table.setItem(row, 3, count_item)
            table.horizontalHeader().setStretchLastSection(False)
            table.horizontalHeader().setSectionResizeMode(0, table.horizontalHeader().ResizeToContents)
            table.horizontalHeader().setSectionResizeMode(1, table.horizontalHeader().ResizeToContents)
            table.horizontalHeader().setSectionResizeMode(2, table.horizontalHeader().Stretch)
            table.horizontalHeader().setSectionResizeMode(3, table.horizontalHeader().ResizeToContents)
            table.setTextElideMode(Qt.ElideNone)
            table.resizeRowsToContents()
            table.horizontalHeader().sectionResized.connect(table.resizeRowsToContents)
            table.setMinimumHeight(min(260, 58 + len(issues) * 30))
            issues_layout.addWidget(table)
            copy_hint = QLabel(
                "Cada motivo muestra una fila de ejemplo del archivo fuente. "
                "Use Ctrl+C para copiar las celdas seleccionadas."
            )
            copy_hint.setWordWrap(True)
            issues_layout.addWidget(copy_hint)
        else:
            issues_layout.addWidget(QLabel("No se identificaron exclusiones para este proyecto."))
        criteria_button = QPushButton("Conocer criterios de exclusión…")
        criteria_button.setStyleSheet(
            "QPushButton { background: #E9F4FA; color: #15536B; border-color: #A8C9D8; }"
            "QPushButton:hover { background: #DCEEF7; }"
        )
        criteria_button.clicked.connect(self._show_exclusion_criteria)
        exclusions_button = QPushButton("Descargar el detalle de las exclusiones")
        exclusions_button.setToolTip("Guarda un CSV con una fila por exclusión.")
        exclusions_button.clicked.connect(self._export_exclusions)
        self._exclusion_actions = QBoxLayout(QBoxLayout.LeftToRight)
        self._exclusion_buttons = (criteria_button, exclusions_button)
        for button in self._exclusion_buttons:
            self._exclusion_actions.addWidget(button, alignment=Qt.AlignLeft)
        self._exclusion_actions.addStretch(1)
        issues_layout.addLayout(self._exclusion_actions)
        content_layout.addWidget(issues_group)
        content_layout.addStretch(1)
        scroll.setWidget(content)
        root.addWidget(scroll, 1)

        buttons = QDialogButtonBox(QDialogButtonBox.Close)
        buttons.button(QDialogButtonBox.Close).setText("Cerrar")
        buttons.rejected.connect(self.reject)
        root.addWidget(buttons)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if hasattr(self, "_exclusion_actions"):
            required = sum(button.sizeHint().width() for button in self._exclusion_buttons)
            direction = QBoxLayout.LeftToRight if event.size().width() >= required + 80 else QBoxLayout.TopToBottom
            self._exclusion_actions.setDirection(direction)

    def set_season_message(self, message: str, warning: bool) -> None:
        colors = "background: #FFF0BF; color: #624409;" if warning else "background: #E9F4FA; color: #15536B;"
        self.season_message.setStyleSheet(colors + " border-radius: 5px; padding: 7px;")
        self.season_message.setText(message)

    def _show_exclusion_criteria(self) -> None:
        dialog = QDialog(self)
        dialog.setWindowTitle("Criterios de exclusión")
        dialog.setWindowFlags(dialog.windowFlags() & ~Qt.WindowContextHelpButtonHint)
        fit_dialog_to_screen(dialog, 730, 580)

        layout = QVBoxLayout(dialog)
        intro = QLabel(
            "Una exclusión es una fila que WIsualization deja fuera del análisis porque "
            "le falta información, sus datos no concuerdan o está repetida. Si hay varios "
            "problemas en una fila, el resumen muestra el primero que detecta."
        )
        intro.setWordWrap(True)
        layout.addWidget(intro)
        directions = QLabel(
            "Abra el archivo señalado en «Archivo fuente WI» dentro del ZIP original. "
            "La fila 1 corresponde al encabezado. El detalle descargable indica la fila "
            "de cada exclusión."
        )
        directions.setWordWrap(True)
        layout.addWidget(directions)

        tabs = QTabWidget(dialog)
        for tab, heading, labels, examples in (
            (
                "Imágenes",
                f"Identificación de registros excluidos en el archivo {self._image_filename}",
                IMAGE_RULE_LABELS,
                IMAGE_RULE_EXAMPLES,
            ),
            (
                "Eventos de muestreo",
                f"Identificación de eventos excluidos en el archivo {self._deployment_filename}",
                DEPLOYMENT_RULE_LABELS,
                DEPLOYMENT_RULE_EXAMPLES,
            ),
        ):
            guide = QTextBrowser()
            sections = [f"<h3>{escape(heading)}</h3>"]
            for code, label in labels.items():
                explanation, example = examples[code]
                sections.append(
                    "<table width='100%' bgcolor='#EEF5F8' cellspacing='0' cellpadding='8'>"
                    f"<tr><td><b>{escape(label)}</b></td></tr></table>"
                    f"<p><b>Qué revisar.</b> {escape(explanation)}<br>"
                    f"<b>Ejemplo.</b> {escape(example)}</p>"
                )
            guide.setHtml("".join(sections))
            tabs.addTab(guide, tab)
        layout.addWidget(tabs)

        buttons = QDialogButtonBox(QDialogButtonBox.Close)
        buttons.button(QDialogButtonBox.Close).setText("Cerrar")
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        dialog.exec_()

    def _export_exclusions(self) -> None:
        self._export_summary_csv(self._exclusion_export, "exclusiones")

    def _export_summary_csv(self, data: pd.DataFrame, kind: str) -> None:
        filename, _ = QFileDialog.getSaveFileName(
            self,
            f"Exportar {kind} del proyecto",
            suggested_export_path(f"{export_stem(kind.capitalize(), self._project_label)}.csv"),
            CSV_EXPORT_FILTER,
        )
        if not filename:
            return
        if not filename.lower().endswith(".csv"):
            filename += ".csv"
        try:
            write_csv_export(data, filename)
        except OSError:
            message = QMessageBox(
                QMessageBox.Critical,
                "No se pudo guardar el CSV",
                "Revise que el archivo esté cerrado y que pueda escribir en la carpeta elegida.",
                QMessageBox.Ok,
                self,
            )
            message.button(QMessageBox.Ok).setText("Aceptar")
            message.exec_()


class SpeciesSelectionDialog(QDialog):
    """Facilita la búsqueda y selección taxonómica en una ventana amplia."""

    def __init__(
        self,
        species_data: pd.DataFrame,
        *,
        selected: list[str] | None = None,
        single_selection: bool = False,
        scope: str = "all",
        parent=None,
    ):
        super().__init__(parent)
        self.setWindowTitle("Seleccionar especies")
        self.setWindowFlags(self.windowFlags() & ~Qt.WindowContextHelpButtonHint)
        self.setMinimumSize(580, 480)
        fit_dialog_to_screen(self, 720, 650)
        self._single_selection = single_selection
        self._selected_initial = set(selected or [])
        self._data = species_data.copy()
        self._data["scientific_name"] = self._data["scientific_name"].astype(str)
        if "class" not in self._data:
            self._data["class"] = ""

        root = QVBoxLayout(self)
        root.setContentsMargins(14, 14, 14, 14)
        root.setSpacing(9)
        title = QLabel("Selección de especies")
        title.setObjectName("dialogTitle")
        instruction = QLabel(
            "Busque por nombre científico y limite la lista a todas las especies, mamíferos o aves."
        )
        instruction.setWordWrap(True)
        root.addWidget(title)
        root.addWidget(instruction)

        controls = QHBoxLayout()
        controls.addWidget(QLabel("Mostrar:"))
        self.scope_combo = QComboBox()
        self.scope_combo.addItem("Todas las especies", "all")
        self.scope_combo.addItem("Solo mamíferos", "mammals")
        self.scope_combo.addItem("Solo aves", "birds")
        index = self.scope_combo.findData(scope)
        self.scope_combo.setCurrentIndex(max(0, index))
        controls.addWidget(self.scope_combo)
        controls.addWidget(QLabel("Buscar:"))
        self.search = QLineEdit()
        self.search.setPlaceholderText("Escriba parte del nombre científico")
        controls.addWidget(self.search, 1)
        root.addLayout(controls)

        self.list_widget = QListWidget()
        self.list_widget.setAlternatingRowColors(True)
        self.list_widget.setSelectionMode(
            QAbstractItemView.SingleSelection
            if single_selection
            else QAbstractItemView.NoSelection
        )
        self.list_widget.setStyleSheet("QListWidget { font-style: italic; }")
        root.addWidget(self.list_widget, 1)

        if not single_selection:
            selection_actions = QHBoxLayout()
            select_all = QPushButton("Seleccionar todas")
            clear = QPushButton("Quitar selección")
            select_all.clicked.connect(self._select_visible)
            clear.clicked.connect(self._clear_selection)
            selection_actions.addWidget(select_all)
            selection_actions.addWidget(clear)
            selection_actions.addStretch(1)
            root.addLayout(selection_actions)

        self.selection_status = QLabel()
        self.selection_status.setWordWrap(True)
        self.selection_status.setMinimumHeight(34)
        root.addWidget(self.selection_status)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Ok).setText("Aceptar")
        buttons.button(QDialogButtonBox.Cancel).setText("Cancelar")
        buttons.accepted.connect(self._accept_if_valid)
        buttons.rejected.connect(self.reject)
        root.addWidget(buttons)

        self.scope_combo.currentIndexChanged.connect(self._refresh)
        self.search.textChanged.connect(self._refresh)
        self.list_widget.itemChanged.connect(self._update_status)
        self.list_widget.itemSelectionChanged.connect(self._update_status)
        self._refresh()

    @property
    def scope(self) -> str:
        return str(self.scope_combo.currentData())

    def _filtered_species(self) -> list[str]:
        frame = self._data
        scope = self.scope
        classes = frame["class"].astype("string").str.strip().str.casefold()
        if scope == "mammals":
            frame = frame.loc[classes.eq("mammalia")]
        elif scope == "birds":
            frame = frame.loc[classes.eq("aves")]
        query = self.search.text().strip().casefold()
        if query:
            frame = frame.loc[frame["scientific_name"].str.casefold().str.contains(query, regex=False)]
        return sorted(frame["scientific_name"].dropna().unique().tolist())

    def _refresh(self, *_):
        current = set(self.selected_species()) | self._selected_initial
        self.list_widget.blockSignals(True)
        self.list_widget.clear()
        for species in self._filtered_species():
            item = QListWidgetItem(species)
            item.setData(Qt.UserRole, species)
            if self._single_selection:
                if species in current:
                    item.setSelected(True)
            else:
                item.setFlags(item.flags() | Qt.ItemIsUserCheckable)
                item.setCheckState(Qt.Checked if species in current else Qt.Unchecked)
            self.list_widget.addItem(item)
        self.list_widget.blockSignals(False)
        self._update_status()

    def _select_visible(self):
        self.list_widget.blockSignals(True)
        for index in range(self.list_widget.count()):
            self.list_widget.item(index).setCheckState(Qt.Checked)
        self.list_widget.blockSignals(False)
        self._update_status()

    def _clear_selection(self):
        self._selected_initial.clear()
        self.list_widget.blockSignals(True)
        for index in range(self.list_widget.count()):
            item = self.list_widget.item(index)
            if self._single_selection:
                item.setSelected(False)
            else:
                item.setCheckState(Qt.Unchecked)
        self.list_widget.blockSignals(False)
        self._update_status()

    def selected_species(self) -> list[str]:
        if self._single_selection:
            return [
                str(item.data(Qt.UserRole)) for item in self.list_widget.selectedItems()
            ]
        return [
            str(self.list_widget.item(index).data(Qt.UserRole))
            for index in range(self.list_widget.count())
            if self.list_widget.item(index).checkState() == Qt.Checked
        ]

    def _update_status(self, *_):
        count = len(self.selected_species())
        total = self.list_widget.count()
        if self._single_selection:
            self.selection_status.setText(
                "Seleccione una especie." if count == 0 else "1 especie seleccionada."
            )
        else:
            self.selection_status.setText(
                f"{count} de {total} especies visibles seleccionadas. "
                "Sin selección explícita se utilizarán todas las especies del grupo mostrado."
            )

    def _accept_if_valid(self):
        if self._single_selection and not self.selected_species():
            return
        self.accept()


class SamplingStationSelectionDialog(QDialog):
    """Permite buscar y seleccionar estaciones de muestreo."""

    def __init__(self, stations: list[str], *, selected=None, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Seleccionar estaciones de muestreo")
        self.setWindowFlags(self.windowFlags() & ~Qt.WindowContextHelpButtonHint)
        self.setMinimumSize(520, 440)
        fit_dialog_to_screen(self, 640, 620)
        self._stations = sorted({str(value) for value in stations if str(value).strip()})
        self._stations.sort(key=str.casefold)
        self._selected = set(sorted(set(selected or []) & set(self._stations), key=str.casefold)[
            :MAX_TIMELINE_STATIONS
        ])

        root = QVBoxLayout(self)
        root.setContentsMargins(14, 14, 14, 14)
        root.setSpacing(9)
        title = QLabel("Selección de estaciones de muestreo")
        title.setObjectName("dialogTitle")
        instruction = QLabel(
            f"Busque y seleccione hasta {MAX_TIMELINE_STATIONS} estaciones. "
            "Si deja la selección vacía, se mostrarán las primeras estaciones activas "
            "del periodo en orden alfabético."
        )
        instruction.setWordWrap(True)
        root.addWidget(title)
        root.addWidget(instruction)

        search_row = QHBoxLayout()
        search_row.addWidget(QLabel("Buscar:"))
        self.search = QLineEdit()
        self.search.setPlaceholderText("Escriba parte del nombre de la estación")
        search_row.addWidget(self.search, 1)
        root.addLayout(search_row)

        self.list_widget = QListWidget()
        self.list_widget.setAlternatingRowColors(True)
        self.list_widget.setSelectionMode(QAbstractItemView.NoSelection)
        root.addWidget(self.list_widget, 1)

        actions = QHBoxLayout()
        select_all = QPushButton("Seleccionar visibles hasta el límite")
        clear = QPushButton("Quitar selección")
        select_all.clicked.connect(self._select_visible)
        clear.clicked.connect(self._clear_selection)
        actions.addWidget(select_all)
        actions.addWidget(clear)
        actions.addStretch(1)
        root.addLayout(actions)

        self.selection_status = QLabel()
        self.selection_status.setWordWrap(True)
        self.selection_status.setMinimumHeight(34)
        root.addWidget(self.selection_status)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Ok).setText("Aceptar")
        buttons.button(QDialogButtonBox.Cancel).setText("Cancelar")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        root.addWidget(buttons)

        self.search.textChanged.connect(self._refresh)
        self.list_widget.itemChanged.connect(self._change_station)
        self._refresh()

    def _visible_stations(self) -> list[str]:
        query = self.search.text().strip().casefold()
        if not query:
            return self._stations
        return [value for value in self._stations if query in value.casefold()]

    def _refresh(self, *_):
        self.list_widget.blockSignals(True)
        self.list_widget.clear()
        for station in self._visible_stations():
            item = QListWidgetItem(station)
            item.setData(Qt.UserRole, station)
            item.setFlags(item.flags() | Qt.ItemIsUserCheckable)
            item.setCheckState(Qt.Checked if station in self._selected else Qt.Unchecked)
            self.list_widget.addItem(item)
        self.list_widget.blockSignals(False)
        self._update_status()

    def _select_visible(self):
        available = MAX_TIMELINE_STATIONS - len(self._selected)
        visible = [station for station in self._visible_stations() if station not in self._selected]
        self._selected.update(visible[:available])
        self._refresh()

    def _clear_selection(self):
        self._selected.clear()
        self._refresh()

    def selected_stations(self) -> list[str]:
        return sorted(self._selected, key=str.casefold)

    def _change_station(self, item: QListWidgetItem):
        station = str(item.data(Qt.UserRole))
        if item.checkState() == Qt.Unchecked:
            self._selected.discard(station)
        elif len(self._selected) < MAX_TIMELINE_STATIONS:
            self._selected.add(station)
        else:
            self.list_widget.blockSignals(True)
            item.setCheckState(Qt.Unchecked)
            self.list_widget.blockSignals(False)
        self._update_status()

    def _update_status(self):
        count = len(self._selected)
        detail = "Quite una estación para elegir otra." if count == MAX_TIMELINE_STATIONS else ""
        self.selection_status.setText(
            f"{count} seleccionadas · Máximo {MAX_TIMELINE_STATIONS}. {detail}".strip()
        )

