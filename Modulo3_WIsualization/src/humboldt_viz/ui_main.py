# Copyright (c) 2025-2026 Instituto de Investigación de Recursos Biológicos Alexander von Humboldt (Red OTUS).
# SPDX-License-Identifier: GPL-3.0-or-later

"""Interfaz gráfica de WIsualization."""

import os
import re
import sys
import unicodedata
from html import escape
from pathlib import Path

import pandas as pd

from PyQt5.QtCore import Qt, QDate, QThread, QTimer, pyqtSignal
from PyQt5.QtGui import QIcon, QPixmap
from PyQt5.QtWidgets import (
    QApplication, QMainWindow, QWidget, QFileDialog, QMessageBox,
    QVBoxLayout, QHBoxLayout, QBoxLayout, QPushButton, QLabel,
    QComboBox, QListWidget, QListWidgetItem, QSizePolicy, QFrame, QCheckBox,
    QDateEdit, QProgressBar, QStatusBar, QGroupBox, QGridLayout, QScrollArea,
    QRadioButton, QButtonGroup, QDialog
)

from matplotlib.backends.backend_qt5agg import FigureCanvasQTAgg as FigureCanvas
from matplotlib.figure import Figure

from humboldt_viz.core.io_detect import normalizar_images
from humboldt_viz.core.csv_export import CSV_EXPORT_FILTER, write_csv_export
from humboldt_viz.core.export_names import export_stem
from humboldt_viz.core.number_format import format_number
from humboldt_viz.core.sampling_completeness import estimate_sample_coverage
from humboldt_viz.core.visualization_catalog import VISUALIZATIONS
from humboldt_viz.core.seasons import (
    MAX_SEASONS, SEASON_METRICS, Season, original_seasons, project_bounds,
    seasonal_deployments,
)
from humboldt_viz.season_dialogs import SeasonEditorDialog, SeasonSelectionDialog
from humboldt_viz.core.quality import evaluate_data_quality
from humboldt_viz.core.ecological_metrics import (
    build_activity_pattern_table,
    build_diurnality_table,
    build_occupancy_table,
    build_relative_abundance_table,
    select_independent_records,
)
from humboldt_viz.core.project_summary import (
    build_project_indicators,
    build_species_ranking,
)
from humboldt_viz.core.visualization_data import (
    MAX_TIMELINE_STATIONS,
    sampling_station_labels,
    build_accumulation_table,
    build_deployment_ranges_table,
    build_presence_export_table,
    filter_deployments,
    filter_images,
)
from humboldt_viz.core.archive_loader import (
    WildlifeInsightsArchive,
    load_wildlife_insights_archive,
)

from humboldt_viz.core.plots_mpl import (
    plot_accumulation_curve_mpl,
    plot_site_dates_mpl,
    plot_activity_pattern_mpl,
    plot_diurnality_mpl,
    plot_occupancy_mpl,
    plot_presence_absence_mpl,
    plot_relative_abundance_mpl,
    scientific_name_text,
    _safe_tight_layout,
    save_figure_for_export,
)
from humboldt_viz.dialogs import (
    DataSummaryDialog,
    SamplingStationSelectionDialog,
    SpeciesSelectionDialog,
    WrappingLabel,
    documents_directory,
    suggested_export_path,
)


def _resource_path(*parts: str) -> str:
    """Resuelve un recurso en desarrollo o en un ejecutable de PyInstaller."""
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[1]))
    if base.name == "humboldt_viz":
        base = base.parent
    return str(base / "humboldt_viz" / "resources" / Path(*parts))


def _format_count(value: int) -> str:
    """Formatea conteos con separador de miles adecuado para la interfaz."""
    return format_number(int(value))


def _yes_no_message_box(parent, title: str, text: str) -> QMessageBox:
    """Crea una confirmación con botones localizados al español."""
    message_box = QMessageBox(QMessageBox.Question, title, text, parent=parent)
    message_box.setStandardButtons(QMessageBox.Yes | QMessageBox.No)
    message_box.setDefaultButton(QMessageBox.No)
    message_box.button(QMessageBox.Yes).setText("Sí")
    message_box.button(QMessageBox.No).setText("No")
    return message_box


class NoWheelComboBox(QComboBox):
    """Evita cambios accidentales con la rueda cuando la lista está cerrada."""

    def wheelEvent(self, event):
        if self.view().isVisible():
            super().wheelEvent(event)
        else:
            event.ignore()



class DataLoadingThread(QThread):
    """Carga y valida una exportación ZIP sin bloquear la interfaz."""
    progress = pyqtSignal(int)              # Progreso de carga (0-100%)
    finished_loading = pyqtSignal(object, str)  # (WildlifeInsightsArchive, mensaje)
    error_occurred = pyqtSignal(str)         # Mensaje de error
    
    def __init__(self, zip_path):
        super().__init__()
        self.zip_path = zip_path
    
    def run(self):
        """Ejecuta la carga y comunica su progreso o error."""
        try:
            archive = load_wildlife_insights_archive(
                self.zip_path,
                progress=lambda percent, _message: self.progress.emit(percent),
            )
            self.finished_loading.emit(archive, "Exportación validada y cargada")
                
        except Exception as e:
            self.error_occurred.emit(str(e))


class MplCanvas(FigureCanvas):
    """Lienzo adaptable para las visualizaciones de Matplotlib."""
    
    def __init__(self):
        """Inicializa el lienzo y su estado vacío."""
        self.fig = Figure(figsize=(6, 4), dpi=100)
        super().__init__(self.fig)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.updateGeometry()
        self.show_placeholder()

    def show_placeholder(
        self,
        title: str = "Sin visualización",
        detail: str = "Cargue una exportación, seleccione un proyecto y elija una visualización.",
    ):
        """Muestra el estado informativo cuando no hay una gráfica activa."""
        self.fig.clf()
        ax = self.fig.add_subplot(111)
        ax.axis("off")
        ax.text(
            0.5,
            0.54,
            title,
            ha="center",
            va="center",
            fontsize=14,
            fontweight="bold",
            color="#294A56",
            transform=ax.transAxes,
        )
        ax.text(
            0.5,
            0.45,
            detail,
            ha="center",
            va="center",
            fontsize=10,
            color="#6B7D85",
            transform=ax.transAxes,
        )
        self.draw()

    def clear(self):
        """Limpia completamente el lienzo y fuerza redibujado."""
        self.fig.clf()
        self.draw()


class MainWindow(QMainWindow):
    """Coordina la carga, los filtros, las gráficas y sus exportaciones."""
    
    def __init__(self):
        """Inicializa el estado y los componentes de la ventana principal."""
        super().__init__()
        self._archive_directory = documents_directory()

        # Qt añade automáticamente el nombre de la aplicación ("WIsualization") al título,
        # por eso aquí solo va la descripción; así el título no repite el nombre.
        self.setWindowTitle(
            "Análisis para datos de proyectos de fototrampeo gestionados en Wildlife Insights"
        )
        app_icon_path = _resource_path("icons", "app.ico")
        if os.path.exists(app_icon_path):
            self.setWindowIcon(QIcon(app_icon_path))
        
        self.setMinimumSize(900, 600)
        self.resize(1440, 900)
        self.showMaximized()

        # Estado del proyecto activo y de la última visualización.
        self.archive_data = None
        self.selected_project_id = None
        self.excluded_images_df = None
        self.excluded_deployments_df = None
        self.quality_summary = None
        self.images_df = None
        self.deployments_df = None
        self._last_plot_data = None
        self._last_plot_slug = None
        self._last_analysis_key = None
        self._independent_cache_key = None
        self._independent_records = None
        self._project_indicators = None
        self._species_ranking = None
        self._selected_species: list[str] = []
        self._species_scope = "all"
        self._selected_stations: list[str] = []
        self._season_overrides: dict[str, tuple[Season, ...]] = {}
        self._original_seasons: tuple[Season, ...] = ()
        self._selected_seasons: tuple[str, ...] = ()
        self._season_bounds = None
        self._summary_dialog = None
        self._changing_analysis = False
        
        self._class_col = None
        self._images_min_date = None
        self._images_max_date = None
        self._especies_cache = {}
        self._last_class_filter = None

        # ---------- Encabezado de producto ----------
        header_frame = QFrame()
        header_frame.setObjectName("headerCard")
        header_layout = QHBoxLayout(header_frame)
        header_layout.setContentsMargins(16, 10, 16, 10)
        header_layout.setSpacing(12)

        header_icon = QLabel()
        header_icon.setFixedSize(48, 48)
        header_icon.setAlignment(Qt.AlignCenter)
        if os.path.exists(app_icon_path):
            icon_pixmap = QIcon(app_icon_path).pixmap(44, 44)
            header_icon.setPixmap(icon_pixmap)
        header_layout.addWidget(header_icon)

        heading = QVBoxLayout()
        heading.setSpacing(1)
        self.header_title = QLabel("WIsualization")
        self.header_title.setObjectName("productTitle")
        self.header_desc = WrappingLabel(
            "1. Cargue la exportación   ›   2. Elija proyecto y gráfica   ›   3. Filtre, visualice y exporte"
        )
        self.header_desc.setObjectName("productSubtitle")
        self.header_desc.setWordWrap(True)
        self.header_desc.setMinimumWidth(0)
        self.header_desc.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        heading.addWidget(self.header_title)
        heading.addWidget(self.header_desc)
        header_layout.addLayout(heading, 1)

        version_badge = QLabel("v1.1.0")
        version_badge.setObjectName("versionBadge")
        version_badge.setAlignment(Qt.AlignCenter)
        header_layout.addWidget(version_badge, 0, Qt.AlignVCenter)

        # Estado de la sesión
        self.status_card = QFrame()
        self.status_card.setObjectName("statusCard")
        self.status_layout = QBoxLayout(QBoxLayout.LeftToRight, self.status_card)
        self.status_layout.setContentsMargins(14, 7, 14, 7)
        self.status_layout.setSpacing(12)
        self.status_title = QLabel("Listo para comenzar")
        self.status_title.setObjectName("statusTitle")
        self.status_detail = QLabel(
            "Cargue una exportación ZIP de un proyecto o iniciativa de Wildlife Insights."
        )
        self.status_detail.setObjectName("statusDetail")
        self.status_detail.setWordWrap(True)
        self.status_detail.setMinimumWidth(0)
        self.status_detail.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.status_layout.addWidget(self.status_title, alignment=Qt.AlignTop)
        self.status_layout.addWidget(self.status_detail, 1)

        # ---------- Barra de progreso (oculta por defecto) ----------
        self.progress_bar = QProgressBar()
        self.progress_bar.setVisible(False)
        self.progress_bar.setMaximum(100)

        # Controles de entrada
        self.btn_cargar = QPushButton("Cargar exportación…")
        self.btn_cargar.setObjectName("primaryButton")
        self.btn_cargar.setAccessibleDescription(
            "Selecciona un ZIP exportado desde Wildlife Insights."
        )
        self.btn_cargar.clicked.connect(self.cargar_zip)

        self.btn_resumen = QPushButton("Resumen de los datos")
        self.btn_resumen.setObjectName("secondaryButton")
        self.btn_resumen.setToolTip(
            "Abrir el resumen de calidad e indicadores del proyecto activo."
        )
        self.btn_resumen.setEnabled(False)
        self.btn_resumen.clicked.connect(self._show_data_summary)

        self.btn_ranking = QPushButton("Exportar resumen de especies…")
        self.btn_ranking.setObjectName("secondaryButton")
        self.btn_ranking.setToolTip(
            "Guardar el ranking taxonómico con imágenes y registros independientes."
        )
        self.btn_ranking.setEnabled(False)
        self.btn_ranking.clicked.connect(self._export_species_ranking)

        self.btn_limpiar = QPushButton("Limpiar filtros")
        self.btn_limpiar.setObjectName("secondaryButton")
        self.btn_limpiar.setToolTip("Restablecer los filtros de la visualización actual.")
        self.btn_limpiar.clicked.connect(self._accion_limpiar)
        self.btn_limpiar.setEnabled(False)

        self.btn_reiniciar = QPushButton("Cambiar de proyecto cargado")
        self.btn_reiniciar.setObjectName("secondaryButton")
        self.btn_reiniciar.setToolTip("Descartar el insumo actual y cargar otro archivo ZIP.")
        self.btn_reiniciar.clicked.connect(self._accion_reiniciar)
        self.btn_reiniciar.setEnabled(False)
        self.data_buttons = (
            self.btn_cargar,
            self.btn_resumen,
            self.btn_ranking,
            self.btn_reiniciar,
        )
        for button in self.data_buttons:
            button.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

        self.lbl_proyecto = QLabel("Proyecto:")
        self.cmb_proyecto = NoWheelComboBox()
        self.cmb_proyecto.setObjectName("projectCombo")
        self.cmb_proyecto.setMinimumWidth(0)
        self.cmb_proyecto.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.cmb_proyecto.setMinimumContentsLength(18)
        self.cmb_proyecto.setToolTip(
            "Seleccione el proyecto de la iniciativa que desea visualizar."
        )
        self.lbl_proyecto.setVisible(False)
        self.cmb_proyecto.setVisible(False)
        self.cmb_proyecto.currentIndexChanged.connect(self._on_project_selected)

        self.lbl_grafica = QLabel("Visualización:")
        self.cmb_grafica = NoWheelComboBox()
        self.cmb_grafica.setObjectName("analysisCombo")
        self.cmb_grafica.addItem("Seleccione una visualización…", None)
        for key, (title, _) in VISUALIZATIONS.items():
            self.cmb_grafica.addItem(title, key)
        self.cmb_grafica.setSizeAdjustPolicy(QComboBox.AdjustToContents)
        self.cmb_grafica.setEnabled(False)
        self.cmb_grafica.currentIndexChanged.connect(self._on_cambio_grafica)

        self.lbl_analysis_help = WrappingLabel(
            "Seleccione una visualización para consultar su propósito y metodología."
        )
        self.lbl_analysis_help.setObjectName("analysisHelp")
        self.lbl_analysis_help.setWordWrap(True)
        self.lbl_analysis_help.setTextFormat(Qt.PlainText)
        self.lbl_analysis_help.setMinimumWidth(0)
        description_policy = QSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        description_policy.setHeightForWidth(True)
        self.lbl_analysis_help.setSizePolicy(description_policy)

        self.temporal_group = QButtonGroup(self)
        self.rb_all_period = QRadioButton("Todo el periodo")
        self.rb_year = QRadioButton("Año")
        self.rb_date_range = QRadioButton("Rango de fechas")
        for temporal_button in (
            self.rb_all_period,
            self.rb_year,
            self.rb_date_range,
        ):
            self.temporal_group.addButton(temporal_button)
            temporal_button.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
            temporal_button.toggled.connect(self._on_temporal_mode_changed)

        self.lbl_year = QLabel("Año:")
        self.cmb_year = QComboBox()
        self.cmb_year.setObjectName("yearCombo")
        self.cmb_year.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.cmb_year.setMinimumContentsLength(6)
        self.cmb_year.setMinimumWidth(100)
        self.cmb_year.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
        self.lbl_year.setVisible(False)
        self.cmb_year.setVisible(False)
        self.cmb_year.currentIndexChanged.connect(self._on_filter_changed)

        self.btn_select_seasons = QPushButton("Seleccionar temporadas…")
        self.btn_select_seasons.clicked.connect(self._select_seasons)
        self.btn_edit_seasons = QPushButton("Editar temporadas…")
        self.btn_edit_seasons.setToolTip("Cree, modifique o restablezca las temporadas de análisis.")
        self.btn_edit_seasons.clicked.connect(self._edit_seasons)
        self.lbl_selected_seasons = QLabel()
        self.lbl_selected_seasons.setWordWrap(True)
        for control in (self.btn_select_seasons, self.btn_edit_seasons, self.lbl_selected_seasons):
            control.hide()

        self.lbl_independencia = QLabel("Independencia:")
        self.cmb_independencia = QComboBox()
        self.cmb_independencia.addItem("Sin intervalo", 0)
        self.cmb_independencia.addItem("30 minutos", 30)
        self.cmb_independencia.addItem("1 hora", 60)
        self.cmb_independencia.addItem("24 horas", 1440)
        self.cmb_independencia.setCurrentIndex(1)
        self.cmb_independencia.setMaximumWidth(190)
        self.cmb_independencia.setMinimumWidth(130)
        self.cmb_independencia.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
        self.cmb_independencia.setToolTip(
            "Tiempo mínimo entre registros conservados de la misma especie dentro de un evento de muestreo."
        )
        self.cmb_independencia.currentIndexChanged.connect(self._invalidate_plot)
        self.lbl_independencia.setVisible(False)
        self.cmb_independencia.setVisible(False)
        self.cmb_independencia.setVisible(False)

        # Controles de especie (según gráfica)
        self.lbl_especie = QLabel("Especie:")
        self.cmb_especie = QComboBox()
        self.cmb_especie.setObjectName("speciesCombo")
        self.cmb_especie.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.cmb_especie.setMinimumContentsLength(22)
        self.lbl_especie.setVisible(False)
        self.cmb_especie.setVisible(False)
        self.cmb_especie.currentIndexChanged.connect(self._invalidate_plot)

        self.lbl_especies_multi = QLabel("Especies (Ctrl/Shift):")
        self.list_especies = QListWidget()
        self.list_especies.setObjectName("speciesList")
        self.list_especies.setSelectionMode(QListWidget.MultiSelection)
        font = self.list_especies.font()
        font.setItalic(True)
        self.list_especies.setFont(font)
        self.lbl_especies_multi.setVisible(False)
        self.list_especies.setVisible(False)
        self.list_especies.setMinimumWidth(260)
        self.list_especies.setMaximumHeight(46)
        self.list_especies.itemSelectionChanged.connect(self._invalidate_plot)

        # Filtro por Clase y checkbox de “seleccionar todas”
        self.lbl_clase = QLabel("Clase:")
        self.cmb_clase = QComboBox()
        self.cmb_clase.setObjectName("classCombo")
        self.cmb_clase.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.cmb_clase.setMinimumContentsLength(12)
        self.cmb_clase.setMinimumWidth(130)
        self.cmb_clase.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
        self.chk_todas = QCheckBox("Seleccionar todas")
        self.lbl_clase.setVisible(False)
        self.cmb_clase.setVisible(False)
        self.chk_todas.setVisible(False)
        self.cmb_clase.currentIndexChanged.connect(self._on_class_changed)
        self.chk_todas.toggled.connect(self._toggle_select_all_species)

        self.btn_especies = QPushButton("Seleccionar especies…")
        self.btn_especies.setObjectName("secondaryButton")
        self.btn_especies.setToolTip(
            "Abrir una lista amplia para buscar y seleccionar especies."
        )
        self.btn_especies.setVisible(False)
        self.btn_especies.setMinimumWidth(180)
        self.btn_especies.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
        self.btn_especies.clicked.connect(self._open_species_dialog)
        self.lbl_species_selection = QLabel("Todas las especies")
        self.lbl_species_selection.setTextFormat(Qt.PlainText)
        self.lbl_species_selection.setObjectName("speciesSelectionSummary")
        self.lbl_species_selection.setWordWrap(True)
        self.lbl_species_selection.setVisible(False)

        self.lbl_station_dialog = QLabel("Estaciones:")
        self.lbl_station_dialog.setObjectName("filterSectionLabel")
        self.lbl_station_dialog.setVisible(False)
        self.btn_stations = QPushButton("Seleccionar estaciones…")
        self.btn_stations.setObjectName("secondaryButton")
        self.btn_stations.setToolTip(
            "Elegir las estaciones de muestreo incluidas en la visualización."
        )
        self.btn_stations.setVisible(False)
        self.btn_stations.setMinimumWidth(190)
        self.btn_stations.clicked.connect(self._open_station_dialog)
        self.lbl_station_selection = QLabel("Todas las estaciones")
        self.lbl_station_selection.setObjectName("speciesSelectionSummary")
        self.lbl_station_selection.setWordWrap(True)
        self.lbl_station_selection.setVisible(False)

        # Filtro temporal mediante fechas inclusivas
        self.lbl_fecha = QLabel("Periodo:")
        self.dt_desde = QDateEdit(calendarPopup=True)
        self.dt_hasta = QDateEdit(calendarPopup=True)
        for dt in (self.dt_desde, self.dt_hasta):
            dt.setDisplayFormat("dd/MM/yyyy")
            dt.setMinimumWidth(125)
            dt.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
            dt.dateChanged.connect(self._on_filter_changed)
        self.rb_all_period.setChecked(True)
        # Ocultos por defecto; se muestran solo en Presencia/Ausencia
        self.lbl_fecha.setVisible(False)
        self.dt_desde.setVisible(False)
        self.dt_hasta.setVisible(False)

        # Opciones estadísticas para la curva de acumulación
        self.chk_smooth_curve = QCheckBox("Curva suavizada")
        self.chk_smooth_curve.setToolTip("Aplicar suavizado semilogarítmico según Ugland et al. (2003)")
        self.chk_smooth_curve.setChecked(True)  # Activado por defecto
        self.chk_smooth_curve.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
        self.chk_smooth_curve.setVisible(False)
        self.chk_smooth_curve.toggled.connect(self._invalidate_plot)

        self.chk_confidence = QCheckBox("Intervalos de confianza")
        self.chk_confidence.setToolTip("Mostrar intervalos de confianza del 95% (bootstrap)")
        self.chk_confidence.setChecked(False)  # Desactivado por defecto para mejor performance
        self.chk_confidence.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
        self.chk_confidence.setVisible(False)
        self.chk_confidence.toggled.connect(self._invalidate_plot)

        self.btn_graficar = QPushButton("Generar gráfica")
        self.btn_graficar.setObjectName("primaryButton")
        self.btn_graficar.setEnabled(False)
        self.btn_graficar.clicked.connect(self._graficar)

        self.data_actions = QGridLayout()
        self.data_actions.setSpacing(6)
        self._data_action_columns = 0

        project_row = QHBoxLayout()
        project_row.setSpacing(8)
        project_row.addWidget(self.lbl_proyecto)
        project_row.addWidget(self.cmb_proyecto, 1)

        analysis_row = QHBoxLayout()
        analysis_row.setSpacing(8)
        analysis_row.addWidget(self.lbl_grafica)
        analysis_row.addWidget(self.cmb_grafica, 1)

        top_bar = QVBoxLayout()
        top_bar.setContentsMargins(12, 12, 12, 10)
        top_bar.setSpacing(7)
        top_bar.addLayout(self.data_actions)
        top_bar.addLayout(project_row)

        top_frame = QGroupBox("Cargar los datos")
        top_frame.setObjectName("preparationGroup")
        top_frame.setLayout(top_bar)

        self.filters_frame = QGroupBox("Filtros de la visualización")
        self.filters_frame.setObjectName("filtersGroup")
        self.filters_frame.setVisible(True)
        filters_layout = QGridLayout()
        filters_layout.setContentsMargins(12, 14, 12, 10)
        filters_layout.setHorizontalSpacing(9)
        filters_layout.setVerticalSpacing(8)

        self.lbl_filters_placeholder = QLabel(
            "Cargue los datos y seleccione una visualización para consultar sus filtros."
        )
        self.lbl_filters_placeholder.setObjectName("filterPlaceholder")
        self.lbl_filters_placeholder.setWordWrap(True)
        self.lbl_filters_placeholder.setAlignment(Qt.AlignCenter)
        self.lbl_filters_placeholder.setMinimumHeight(72)
        filters_layout.addWidget(self.lbl_filters_placeholder, 0, 0, 6, 6)

        self.lbl_temporal_filter = QLabel("Filtro temporal:")
        self.lbl_temporal_filter.setObjectName("filterSectionLabel")
        filters_layout.addWidget(self.lbl_temporal_filter, 0, 0)
        filters_layout.addWidget(self.rb_all_period, 0, 1)
        filters_layout.addWidget(self.rb_year, 0, 2)
        filters_layout.addWidget(self.rb_date_range, 0, 3)

        filters_layout.addWidget(self.lbl_year, 1, 0)
        filters_layout.addWidget(self.cmb_year, 1, 1)
        filters_layout.addWidget(self.lbl_fecha, 1, 2)
        filters_layout.addWidget(self.dt_desde, 1, 3)
        self.lbl_date_separator = QLabel("a")
        filters_layout.addWidget(self.lbl_date_separator, 1, 4)
        filters_layout.addWidget(self.dt_hasta, 1, 5)

        filters_layout.addWidget(self.lbl_independencia, 2, 3)
        filters_layout.addWidget(self.cmb_independencia, 2, 4, 1, 2)

        self.lbl_species_dialog = QLabel("Especies:")
        self.lbl_species_dialog.setObjectName("filterSectionLabel")
        self.lbl_species_dialog.setVisible(False)
        filters_layout.addWidget(self.lbl_species_dialog, 3, 0)
        filters_layout.addWidget(self.btn_especies, 3, 1, 1, 2)
        filters_layout.addWidget(self.lbl_species_selection, 3, 3, 1, 3)

        filters_layout.addWidget(self.lbl_station_dialog, 4, 0)
        filters_layout.addWidget(self.btn_stations, 4, 1, 1, 2)
        filters_layout.addWidget(self.lbl_station_selection, 4, 3, 1, 3)

        filters_layout.addWidget(self.chk_smooth_curve, 5, 1, 1, 2)
        filters_layout.addWidget(self.chk_confidence, 5, 3, 1, 3)
        filters_layout.addWidget(self.btn_select_seasons, 6, 0, 1, 3)
        filters_layout.addWidget(self.btn_edit_seasons, 6, 3, 1, 3)
        filters_layout.addWidget(self.lbl_selected_seasons, 7, 0, 1, 6)
        filters_layout.setColumnStretch(1, 1)
        filters_layout.setColumnStretch(3, 1)
        filters_layout.setColumnStretch(5, 1)
        self.filters_frame.setLayout(filters_layout)
        for widget in (
            self.lbl_temporal_filter,
            self.rb_all_period,
            self.rb_year,
            self.rb_date_range,
            self.lbl_date_separator,
        ):
            widget.setVisible(False)

        analysis_actions = QHBoxLayout()
        analysis_actions.setSpacing(8)
        analysis_actions.addWidget(self.btn_graficar)
        analysis_actions.addWidget(self.btn_limpiar)
        analysis_actions.addStretch(1)

        self.analysis_description = QFrame()
        self.analysis_description.setObjectName("analysisDescription")
        description_title = QLabel("Descripción de la visualización")
        description_title.setObjectName("analysisDescriptionTitle")
        description_layout = QVBoxLayout(self.analysis_description)
        description_layout.setContentsMargins(9, 5, 9, 6)
        description_layout.setSpacing(2)
        description_layout.addWidget(description_title)
        description_layout.addWidget(self.lbl_analysis_help)

        self.analysis_controls = QFrame()
        self.analysis_controls.setObjectName("analysisControls")
        self.analysis_controls.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Expanding)
        analysis_controls_layout = QVBoxLayout(self.analysis_controls)
        analysis_controls_layout.setContentsMargins(0, 4, 0, 0)
        analysis_controls_layout.setSpacing(8)
        analysis_controls_layout.addLayout(analysis_row)
        analysis_controls_layout.addWidget(self.analysis_description)
        analysis_controls_layout.addLayout(analysis_actions)
        analysis_controls_layout.addStretch(1)

        self.filters_frame.setMinimumWidth(500)
        self.filters_frame.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        self.analysis_columns = QHBoxLayout()
        self.analysis_columns.setSpacing(8)
        self.analysis_columns.addWidget(self.analysis_controls, 5)
        self.analysis_columns.addWidget(self.filters_frame, 6, Qt.AlignTop)
        analysis_layout = QVBoxLayout()
        analysis_layout.setContentsMargins(12, 12, 12, 10)
        analysis_layout.setSpacing(8)
        analysis_layout.addLayout(self.analysis_columns)
        analysis_frame = QGroupBox("Generar visualización")
        analysis_frame.setObjectName("analysisGroup")
        analysis_frame.setLayout(analysis_layout)

        # ---------- Área de visualización ----------
        self.lbl_plot_area = QLabel("Seleccione una visualización para generar la gráfica.")
        self.lbl_plot_area.setObjectName("plotHint")
        self.lbl_plot_area.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        self.lbl_plot_area.setMinimumWidth(0)
        self.lbl_plot_area.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.canvas = MplCanvas()
        self.canvas.setMinimumSize(0, 0)
        self.canvas.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Expanding)

        # Cita sugerida y marca institucional
        self.footer_logo = QLabel()
        logo_path = _resource_path("icons", "logo_humboldt.png")
        if os.path.exists(logo_path):
            pm = QPixmap(logo_path)
            if not pm.isNull():
                self.footer_logo.setPixmap(pm.scaledToHeight(88, Qt.SmoothTransformation))
        self.footer_logo.setAlignment(Qt.AlignVCenter | Qt.AlignLeft)

        full_citation = (
            "Acevedo, C. C., & Diaz-Pulido, A. (2026). WIsualization: análisis y "
            "visualización de datos para proyectos de fototrampeo exportados de Wildlife "
            "Insights. [Tercer módulo del aplicativo CamTrapFlow]. En: Acevedo, C. C., & "
            "Diaz-Pulido, A. (2026). CamTrapFlow (CTF) Herramienta de trabajo de "
            "escritorio, abierto y reproducible, para procesar y analizar datos de "
            "biodiversidad obtenidos por fototrampeo (v1.1.0) [Software]. Red OTUS, "
            "Instituto de Investigación de Recursos Biológicos Alexander von Humboldt."
        )
        citation_html = full_citation.replace(
            "WIsualization: análisis y visualización de datos para proyectos de "
            "fototrampeo exportados de Wildlife Insights.",
            "<i>WIsualization: análisis y visualización de datos para proyectos de "
            "fototrampeo exportados de Wildlife Insights</i>.",
        )
        self.footer_text = QLabel(f"<b>Cita sugerida:</b> {citation_html}")
        self.footer_text.setObjectName("footerText")
        self.footer_text.setToolTip(full_citation)
        self.footer_text.setWordWrap(True)
        self.footer_text.setMinimumWidth(0)
        self.footer_text.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.footer_text.setAlignment(Qt.AlignVCenter | Qt.AlignLeft)

        self.btn_copy_citation = QPushButton("Copiar cita")
        self.btn_copy_citation.setObjectName("secondaryButton")
        self.btn_copy_citation.setToolTip("Copiar la cita sugerida al portapapeles")
        self.btn_copy_citation.setAccessibleName("Copiar cita sugerida")
        self.btn_copy_citation.clicked.connect(
            lambda: self._copy_citation(full_citation)
        )

        # Botón de exportar (inicialmente deshabilitado)
        self.btn_export_plot = QPushButton("Exportar gráfica…")
        self.btn_export_plot.setObjectName("secondaryButton")
        self.btn_export_plot.setEnabled(False)
        self.btn_export_plot.clicked.connect(self._export_plot)

        self.btn_export_data = QPushButton("Exportar datos (CSV)…")
        self.btn_export_data.setObjectName("secondaryButton")
        self.btn_export_data.setEnabled(False)
        self.btn_export_data.setToolTip(
            "Guardar todos los datos disponibles para esta visualización en el proyecto "
            "(sin filtros ni límites de pantalla), en CSV UTF-8 compatible con Excel en español."
        )
        self.btn_export_data.clicked.connect(self._export_plot_data)

        plot_actions = QHBoxLayout()
        plot_actions.setContentsMargins(0, 2, 0, 0)
        plot_actions.setSpacing(8)
        plot_actions.addWidget(self.lbl_plot_area, 1)
        plot_actions.addWidget(self.btn_export_data)
        plot_actions.addWidget(self.btn_export_plot)

        plot_group = QGroupBox("Visualización")
        plot_group.setObjectName("plotGroup")
        plot_group.setMinimumHeight(510)
        plot_layout = QVBoxLayout(plot_group)
        plot_layout.setContentsMargins(10, 14, 10, 8)
        plot_layout.setSpacing(5)
        plot_layout.addWidget(self.canvas, 1)
        plot_layout.addLayout(plot_actions)

        footer_bar = QHBoxLayout()
        footer_bar.setContentsMargins(2, 3, 2, 0)
        footer_bar.setSpacing(10)
        footer_bar.addWidget(self.footer_logo)
        footer_bar.addWidget(self.footer_text, stretch=1)
        footer_bar.addWidget(self.btn_copy_citation)

        footer_frame = QFrame()
        footer_frame.setLayout(footer_bar)
        footer_frame.setFrameShape(QFrame.NoFrame)

        # Distribución de las secciones
        main_layout = QVBoxLayout()
        main_layout.setContentsMargins(10, 8, 10, 6)
        main_layout.setSpacing(5)
        main_layout.addWidget(header_frame)
        main_layout.addWidget(top_frame)
        main_layout.addWidget(analysis_frame)
        main_layout.addWidget(self.status_card)
        main_layout.addWidget(self.progress_bar)
        main_layout.addWidget(plot_group, stretch=1)
        main_layout.addWidget(footer_frame)

        container = QWidget()
        container.setObjectName("centralWidget")
        container.setLayout(main_layout)
        scroll_area = QScrollArea()
        scroll_area.setObjectName("mainScrollArea")
        scroll_area.setWidgetResizable(True)
        scroll_area.setFrameShape(QFrame.NoFrame)
        scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll_area.setWidget(container)
        self.setCentralWidget(scroll_area)
        
        # ---------- Barra de estado ----------
        self.status_bar = QStatusBar()
        self.setStatusBar(self.status_bar)
        self.status_bar.showMessage("Listo para cargar datos")
        self._apply_theme()
        self._update_analysis_layout()
        self._set_status(
            "ready",
            "Listo para comenzar",
            "Cargue una exportación ZIP de un proyecto o iniciativa de Wildlife Insights.",
        )
        # El grupo se hace visible después de integrarlo al layout para evitar
        # que Qt conserve el estado oculto al reasignar su widget padre.
        self.filters_frame.show()

    # Utilidades
    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._update_analysis_layout()

    def _update_analysis_layout(self):
        if not hasattr(self, "analysis_columns"):
            return
        panel_width = self.analysis_controls.minimumSizeHint().width()
        filter_width = max(self.filters_frame.minimumWidth(), self.filters_frame.minimumSizeHint().width())
        breakpoint = max(1180, panel_width + filter_width + 60)
        stacked = self.width() < breakpoint
        direction = QBoxLayout.TopToBottom if stacked else QBoxLayout.LeftToRight
        self.analysis_columns.setDirection(direction)
        self.analysis_columns.setStretch(0, 0 if stacked else 5)
        self.analysis_columns.setStretch(1, 0 if stacked else 6)
        self.status_layout.setDirection(direction)
        self.status_layout.setSpacing(1 if stacked else 12)
        self._update_data_actions()

    def _update_data_actions(self):
        required = sum(button.sizeHint().width() for button in self.data_buttons)
        columns = 4 if self.width() >= required + 72 else 2
        if columns == self._data_action_columns:
            return
        self._data_action_columns = columns
        for button in self.data_buttons:
            self.data_actions.removeWidget(button)
        span = 4 // columns
        for index, button in enumerate(self.data_buttons):
            row, column = divmod(index, columns)
            self.data_actions.addWidget(button, row, column * span, 1, span)
            self.data_actions.setColumnStretch(index, 1)

    def _apply_native_taskbar_icon(self):
        """Asigna el icono de la aplicación al identificador nativo de Windows."""
        if sys.platform != "win32":
            return

        icon_path = _resource_path("icons", "app.ico")
        if not os.path.exists(icon_path):
            return

        try:
            import ctypes
            from ctypes import wintypes

            user32 = ctypes.windll.user32
            user32.LoadImageW.argtypes = (
                wintypes.HINSTANCE,
                wintypes.LPCWSTR,
                wintypes.UINT,
                ctypes.c_int,
                ctypes.c_int,
                wintypes.UINT,
            )
            user32.LoadImageW.restype = wintypes.HANDLE
            user32.SendMessageW.argtypes = (
                wintypes.HWND,
                wintypes.UINT,
                wintypes.WPARAM,
                wintypes.LPARAM,
            )
            user32.SendMessageW.restype = wintypes.LPARAM

            image_icon = 1
            load_from_file = 0x0010
            wm_seticon = 0x0080
            icon_small = 0
            icon_big = 1
            hwnd = int(self.winId())

            small_handle = user32.LoadImageW(
                None, icon_path, image_icon, 16, 16, load_from_file
            )
            big_handle = user32.LoadImageW(
                None, icon_path, image_icon, 32, 32, load_from_file
            )
            if small_handle:
                user32.SendMessageW(hwnd, wm_seticon, icon_small, int(small_handle))
            if big_handle:
                user32.SendMessageW(hwnd, wm_seticon, icon_big, int(big_handle))

            # Conservar las referencias mientras la ventana esté abierta.
            self._native_icon_handles = (small_handle, big_handle)
        except (AttributeError, OSError, TypeError, ValueError):
            # Qt conserva el icono configurado como alternativa multiplataforma.
            pass

    def _apply_theme(self):
        """Aplica la identidad visual compartida por los módulos de CamTrapFlow."""
        self.setStyleSheet("""
            QMainWindow, QWidget#centralWidget, QScrollArea#mainScrollArea {
                background: #F4F7F8;
            }
            QScrollArea#mainScrollArea { border: none; }
            QWidget { color: #24333A; font-size: 11pt; }
            QFrame#headerCard {
                background: #FFFFFF; border: 1px solid #D8E0E4; border-radius: 9px;
            }
            QLabel#productTitle { color: #163F4C; font-size: 21px; font-weight: 700; }
            QLabel#productSubtitle { color: #50656E; font-size: 11pt; }
            QLabel#versionBadge {
                color: #FFFFFF; background: #164E63; border-radius: 11px;
                padding: 5px 10px; font-size: 9pt; font-weight: 700;
            }
            QFrame#statusCard {
                background: #EEF3F5; border: 1px solid #D7E0E3;
                border-left: 4px solid #78909C; border-radius: 6px;
            }
            QFrame#statusCard[state="ready"], QFrame#statusCard[state="loading"] {
                background: #EAF4F7; border-left-color: #16738A;
            }
            QFrame#statusCard[state="success"] {
                background: #EAF6EF; border-left-color: #18794E;
            }
            QFrame#statusCard[state="warning"] {
                background: #FFF7E6; border-left-color: #9A6700;
            }
            QFrame#statusCard[state="filters-changed"],
            QFrame#statusCard[state="project-required"] {
                background: #FFEDB8; border-color: #E2C56E; border-left-color: #9A6700;
            }
            QFrame#statusCard[state="error"] {
                background: #FDECEC; border-left-color: #B42318;
            }
            QLabel#statusTitle { color: #24333A; font-weight: 700; font-size: 11.5pt; }
            QLabel#statusDetail, QLabel#plotHint, QLabel#footerText {
                color: #5D6D74; font-size: 9.5pt;
            }
            QLabel#independenceBadge {
                color: #125A6B; background: #E5F3F6; border: 1px solid #B8DDE5;
                border-radius: 5px; padding: 4px 8px; font-weight: 600;
            }
            QGroupBox {
                background: #FFFFFF; border: 1px solid #D8E0E4;
                border-radius: 7px; margin-top: 10px; padding-top: 7px;
                font-weight: 700; color: #294A56;
            }
            QGroupBox::title {
                subcontrol-origin: margin; subcontrol-position: top left;
                left: 10px; padding: 0 6px;
            }
            QComboBox, QDateEdit, QListWidget {
                background: #FFFFFF; border: 1px solid #C5D1D6;
                border-radius: 5px; padding: 5px; min-height: 25px;
                selection-background-color: #267C95;
            }
            QComboBox:focus, QDateEdit:focus, QListWidget:focus {
                border: 2px solid #16738A;
            }
            QListWidget { alternate-background-color: #F5F8F9; }
            QPushButton {
                min-height: 34px; background: #F8FAFA; border: 1px solid #B8C5CA;
                border-radius: 5px; padding: 2px 12px; font-weight: 600;
            }
            QPushButton:hover:enabled { background: #EDF3F5; border-color: #78909C; }
            QPushButton:focus { border: 2px solid #16738A; }
            QPushButton:disabled { color: #8D999E; background: #EEF1F2; border-color: #D7DDE0; }
            QPushButton#primaryButton {
                color: #FFFFFF; background: #146C7C; border-color: #146C7C;
            }
            QPushButton#primaryButton:hover:enabled { background: #105B69; }
            /* El selector por nombre tiene prioridad sobre :disabled genérico; se repite
               aquí para que un botón principal desactivado se vea gris. */
            QPushButton#primaryButton:disabled {
                color: #8D999E; background: #EEF1F2; border-color: #D7DDE0;
            }
            QFrame#analysisDescription {
                background: #F2F7F8; border: 1px solid #D7E5E8; border-radius: 5px;
            }
            QLabel#analysisDescriptionTitle {
                color: #294A56; font-size: 10pt; font-weight: 700;
            }
            QLabel#analysisHelp { color: #50656E; font-size: 9.5pt; }
            QLabel#speciesSelectionSummary { color: #50656E; font-style: italic; }
            QLabel#dialogTitle { color: #163F4C; font-size: 17pt; font-weight: 700; }
            QLabel#dialogSubtitle { color: #50656E; font-size: 11pt; }
            QFrame#metricCard {
                background: #F5FAFB; border: 1px solid #D5E4E8; border-radius: 7px;
            }
            QLabel#metricValue { color: #146C7C; font-size: 16pt; font-weight: 700; }
            QLabel#metricLabel { color: #50656E; font-size: 9.5pt; }
            QProgressBar {
                min-height: 18px; border: 1px solid #C8D5DA; border-radius: 5px;
                background: #EEF2F3; text-align: center; font-weight: 600;
            }
            QProgressBar::chunk { background: #267C95; border-radius: 4px; }
            QStatusBar { background: #F4F7F8; color: #5D6D74; }
            QToolTip { background: #FFFFFF; color: #24333A; border: 1px solid #B8C5CA; }
        """)

    def _set_status(self, state: str, title: str, detail: str):
        """Actualiza el estado persistente sin depender de diálogos modales."""
        self.status_card.setProperty("state", state)
        self.status_title.setText(title)
        self.status_detail.setText(detail)
        self.status_card.setAccessibleName(title)
        self.status_card.setAccessibleDescription(detail)
        self.status_card.style().unpolish(self.status_card)
        self.status_card.style().polish(self.status_card)
        self.status_card.update()

    @staticmethod
    def _find_col_case_insensitive(df: pd.DataFrame, target: str):
        lower = {c.lower(): c for c in df.columns}
        return lower.get(target.lower())

    def _poblar_combo_anios_deployments(self):
        years = set()
        if self.images_df is not None and "timestamp" in self.images_df.columns:
            timestamps = pd.to_datetime(self.images_df["timestamp"], errors="coerce")
            years.update(int(year) for year in timestamps.dropna().dt.year.unique())
        if self.deployments_df is not None and "start_date" in self.deployments_df.columns:
            starts = pd.to_datetime(self.deployments_df["start_date"], errors="coerce")
            ends = pd.to_datetime(self.deployments_df["end_date"], errors="coerce")
            if starts.notna().any() and ends.notna().any():
                years.update(range(int(starts.min().year), int(ends.max().year) + 1))

        years = sorted(years)
        self.cmb_year.blockSignals(True)
        self.cmb_year.clear()
        self.cmb_year.addItem("Todos")
        for y in years:
            self.cmb_year.addItem(str(y))
        self.cmb_year.blockSignals(False)

    def _current_filter_values(self):
        """Obtiene los filtros visibles con límites temporales inclusivos."""
        year = None
        date_start = None
        date_end = None
        if self.rb_year.isChecked():
            year_text = self.cmb_year.currentText().strip()
            year = int(year_text) if year_text and year_text != "Todos" else None
        elif self.rb_date_range.isChecked():
            start_qdate = self.dt_desde.date()
            end_qdate = self.dt_hasta.date()
            date_start = pd.Timestamp(
                start_qdate.year(), start_qdate.month(), start_qdate.day()
            )
            date_end = pd.Timestamp(end_qdate.year(), end_qdate.month(), end_qdate.day())
            if date_start > date_end:
                raise ValueError("La fecha inicial no puede ser posterior a la fecha final.")
        class_value = {
            "mammals": "Mammalia",
            "birds": "Aves",
        }.get(self._species_scope, "Todos")
        return year, date_start, date_end, class_value

    def _on_temporal_mode_changed(self, *_):
        """Habilita un único mecanismo de filtro temporal."""
        if self.rb_year.isChecked() and self.cmb_year.currentText() == "Todos":
            if self.cmb_year.count() > 1:
                self.cmb_year.setCurrentIndex(1)
        self.cmb_year.setEnabled(self.rb_year.isChecked())
        range_enabled = self.rb_date_range.isChecked()
        self.dt_desde.setEnabled(range_enabled)
        self.dt_hasta.setEnabled(range_enabled)
        self._on_filter_changed()

    def _species_catalog(self) -> pd.DataFrame:
        if self.images_df is None or self.images_df.empty:
            return pd.DataFrame(columns=["scientific_name", "class"])
        columns = ["scientific_name"]
        class_column = self._class_col if self._class_col in self.images_df else None
        if class_column:
            columns.append(class_column)
        frame = self.images_df[columns].copy()
        if class_column and class_column != "class":
            frame = frame.rename(columns={class_column: "class"})
        if "class" not in frame:
            frame["class"] = ""
        return frame.dropna(subset=["scientific_name"]).drop_duplicates()

    def _open_species_dialog(self):
        analysis_key = self.cmb_grafica.currentData()
        single = analysis_key == "presence"
        dialog = SpeciesSelectionDialog(
            self._species_catalog(),
            selected=self._selected_species,
            single_selection=single,
            scope=self._species_scope,
            parent=self,
        )
        if dialog.exec_() != QDialog.Accepted:
            return
        self._selected_species = dialog.selected_species()
        self._species_scope = dialog.scope
        self._update_species_selection_label()
        self._invalidate_plot()

    def _update_species_selection_label(self):
        if self._selected_species:
            if len(self._selected_species) == 1:
                text = self._selected_species[0]
            else:
                text = f"{len(self._selected_species)} especies seleccionadas"
        else:
            text = {
                "mammals": "Todos los mamíferos",
                "birds": "Todas las aves",
            }.get(self._species_scope, "Todas las especies")
        self.lbl_species_selection.setText(text)
        self.lbl_species_selection.setToolTip(
            "<br>".join(f"<i>{escape(name)}</i>" for name in self._selected_species)
            if self._selected_species else text
        )

    @staticmethod
    def _sampling_station_names(deployments: pd.DataFrame) -> list[str]:
        """Ordena las estaciones con los mismos nombres que usan las gráficas."""
        return sorted(sampling_station_labels(deployments).dropna().unique(), key=str.casefold)

    def _open_station_dialog(self):
        dialog = SamplingStationSelectionDialog(
            self._sampling_station_names(self.deployments_df),
            selected=self._selected_stations,
            parent=self,
        )
        if dialog.exec_() != QDialog.Accepted:
            return
        self._selected_stations = dialog.selected_stations()
        self._update_station_selection_label()
        self._invalidate_plot()

    def _update_station_selection_label(self):
        if not self._selected_stations:
            text = f"Selección automática (hasta {MAX_TIMELINE_STATIONS})"
        elif len(self._selected_stations) == 1:
            text = self._selected_stations[0]
        else:
            text = f"{len(self._selected_stations)} estaciones seleccionadas"
        self.lbl_station_selection.setText(text)
        self.lbl_station_selection.setToolTip(
            "\n".join(self._selected_stations) if self._selected_stations else text
        )

    def _reset_filters_for_analysis(self, analysis_key: str | None):
        """Aplica los valores iniciales de cada visualización."""
        self._changing_analysis = True
        try:
            self.rb_all_period.setChecked(True)
            if self.cmb_year.count():
                self.cmb_year.setCurrentIndex(0)
            if self._images_min_date is not None and self._images_max_date is not None:
                self.dt_desde.setDate(
                    QDate(
                        self._images_min_date.year,
                        self._images_min_date.month,
                        self._images_min_date.day,
                    )
                )
                self.dt_hasta.setDate(
                    QDate(
                        self._images_max_date.year,
                        self._images_max_date.month,
                        self._images_max_date.day,
                    )
                )
            self.cmb_independencia.setCurrentIndex(1)
            self.chk_smooth_curve.setChecked(True)
            self.chk_confidence.setChecked(False)
            self._species_scope = "all"
            self._selected_species = []
            self._selected_stations = []
            if analysis_key == "presence" and self.images_df is not None:
                ranking = self.images_df["scientific_name"].value_counts()
                if not ranking.empty:
                    self._selected_species = [str(ranking.index[0])]
            self._update_species_selection_label()
            self._update_station_selection_label()
            self._on_temporal_mode_changed()
        finally:
            self._changing_analysis = False
        self._invalidate_plot()

    def _update_analysis_help(self):
        """Actualiza la explicación visible de la visualización seleccionada."""
        analysis_key = self.cmb_grafica.currentData()
        description = (
            VISUALIZATIONS[analysis_key][1] if analysis_key in VISUALIZATIONS
            else "Seleccione una visualización para consultar su propósito y metodología."
        )
        self.lbl_analysis_help.setText(description.replace("\n\n", "\n").replace(" %", "\u00a0%"))
        self.analysis_description.setVisible(analysis_key in VISUALIZATIONS)

    @staticmethod
    def _interval_label(minutes: int) -> str:
        return {
            0: "sin intervalo",
            30: "30 minutos",
            60: "1 hora",
            1440: "24 horas",
        }.get(minutes, f"{minutes} minutos")

    @staticmethod
    def _metric_unavailable_message(
        analysis_key: str,
        independent: pd.DataFrame,
        deployments: pd.DataFrame,
    ) -> str:
        """Explica con conteos por qué una métrica ecológica no puede calcularse."""
        metric = {
            "occupancy": "la ocupación observada",
            "diurnality": "la diurnalidad",
            "relative_abundance": "el índice de abundancia relativa (RAI)",
            "activity_pattern": "el patrón de actividad",
        }.get(analysis_key, "la métrica seleccionada")
        record_count = len(independent)
        deployment_count = int(deployments["deployment_id"].nunique())
        return (
            f"No es posible calcular {metric}. Se requiere como mínimo "
            "un registro asociado a un evento de muestreo con fechas de inicio y fin utilizables. "
            f"Después de aplicar los filtros quedaron {record_count} registros "
            f"y {deployment_count} eventos de muestreo."
        )

    @staticmethod
    def _filename_part(value: str) -> str:
        """Convierte un texto visible en un segmento seguro para nombres de archivo."""
        normalized = unicodedata.normalize("NFKD", str(value))
        ascii_text = normalized.encode("ascii", "ignore").decode("ascii")
        return re.sub(r"[^A-Za-z0-9]+", "-", ascii_text).strip("-").lower()

    def _selection_descriptor(self, analysis_key: str, data: pd.DataFrame) -> str:
        """Describe de manera fiel las especies que realmente muestra la gráfica."""
        if analysis_key == "ranges":
            return ""
        if analysis_key == "presence":
            return self._selected_species[0] if self._selected_species else "especie seleccionada"
        if analysis_key == "accumulation":
            return self.lbl_species_selection.text().lower()

        species_count = (
            int(data["scientific_name"].nunique())
            if data is not None and "scientific_name" in data
            else len(self._selected_species)
        )
        if self._selected_species:
            return f"{species_count} especies seleccionadas"
        group = {
            "mammals": "mamíferos",
            "birds": "aves",
        }.get(self._species_scope, "especies")
        return f"top {species_count} de {group}"

    def _visualization_title(self, analysis_key: str, data: pd.DataFrame) -> str:
        base = VISUALIZATIONS[analysis_key][0]
        descriptor = self._selection_descriptor(analysis_key, data)
        if analysis_key == "presence" and self._selected_species:
            descriptor = scientific_name_text(descriptor)
        return f"{base} - {descriptor}" if descriptor else base

    def _build_export_stem(
        self,
        analysis_key: str,
        data: pd.DataFrame,
        independence_minutes: int | None,
    ) -> str:
        """Genera un nombre trazable con proyecto, periodo y filtros principales."""
        analysis = VISUALIZATIONS[analysis_key][0]
        parts = []
        if self.rb_year.isChecked():
            parts.append(f"anio-{self.cmb_year.currentText()}")
        elif self.rb_date_range.isChecked():
            parts.append(
                f"periodo-{self.dt_desde.date().toString('yyyyMMdd')}-"
                f"{self.dt_hasta.date().toString('yyyyMMdd')}"
            )
        elif self._images_min_date is not None and self._images_max_date is not None:
            parts.append(
                f"periodo-{self._images_min_date.strftime('%Y%m%d')}-"
                f"{self._images_max_date.strftime('%Y%m%d')}"
            )

        descriptor = self._selection_descriptor(analysis_key, data)
        if descriptor:
            parts.append(self._filename_part(descriptor))
        if analysis_key in {"ranges", "presence"} and self._selected_stations:
            parts.append(f"estaciones-{len(self._selected_stations)}")
        if analysis_key in {
            "occupancy", "activity_pattern", "diurnality", "relative_abundance"
        }:
            if analysis_key in SEASON_METRICS:
                season_names = data["sampling_event"].unique()
                if len(season_names) == 1:
                    parts.append(f"temporada-{self._filename_part(season_names[0])}")
                else:
                    parts.append(f"temporadas-{len(season_names)}")
            interval = {0: "sin-intervalo", 30: "30min", 60: "1h", 1440: "24h"}.get(
                int(independence_minutes or 0),
                f"{int(independence_minutes or 0)}min",
            )
            parts.append(f"independencia-{interval}")
        return export_stem(analysis, self.cmb_proyecto.currentText(), *parts)

    def _plot_filter_context(
        self,
        filtered_images: pd.DataFrame,
        *,
        independence_minutes: int | None = None,
        station_counts: tuple[int, int] | None = None,
    ) -> str:
        if self.rb_year.isChecked():
            period = f"Año {self.cmb_year.currentText()}"
        elif self.rb_date_range.isChecked():
            period = (
                f"{self.dt_desde.date().toString('dd/MM/yyyy')} a "
                f"{self.dt_hasta.date().toString('dd/MM/yyyy')}"
            )
        elif self._images_min_date is not None and self._images_max_date is not None:
            period = (
                f"{self._images_min_date.strftime('%d/%m/%Y')} a "
                f"{self._images_max_date.strftime('%d/%m/%Y')}"
            )
        else:
            period = "Todo el periodo"
        parts = [period, f"{_format_count(len(filtered_images))} registros"]
        if station_counts is not None:
            shown, total = station_counts
            parts.append(f"{_format_count(shown)} de {_format_count(total)} estaciones de muestreo")
        elif self.cmb_grafica.currentData() == "accumulation":
            parts.append("Todas las especies")
        if independence_minutes is not None:
            parts.append(f"Independencia: {self._interval_label(independence_minutes)}")
        return " | ".join(parts)

    def _invalidate_plot(self, *_):
        """Inhabilita exportaciones cuando los controles ya no representan la gráfica."""
        had_plot = self._last_plot_data is not None
        self._last_plot_data = None
        self._last_plot_slug = None
        if hasattr(self, "btn_export_plot"):
            self.btn_export_plot.setEnabled(False)
        if hasattr(self, "btn_export_data"):
            self.btn_export_data.setEnabled(False)
        if had_plot:
            self.lbl_plot_area.setText(
                "Los filtros cambiaron. Genere nuevamente la gráfica para actualizarla."
            )
            self._set_status(
                "filters-changed",
                "Filtros modificados",
                "Seleccione «Generar gráfica» para aplicar los cambios y habilitar las exportaciones.",
            )

    def _on_filter_changed(self, *_):
        self._invalidate_plot()
        if (
            hasattr(self, "cmb_clase")
            and self.cmb_clase.isVisible()
            and self.images_df is not None
        ):
            self._refrescar_listado_especies()

    def _on_class_changed(self, *_):
        self._refrescar_listado_especies()
        self._invalidate_plot()

    def _refrescar_listado_especies(self):
        """Rellena list_especies y cmb_especie según filtro de Clase (si existe)."""
        if self.images_df is None:
            return
        
        # Usar cache para evitar recalcular si no hay cambios
        if not hasattr(self, '_especies_cache'):
            self._especies_cache = {}
        
        clase_sel = self.cmb_clase.currentText() if self.cmb_clase.isVisible() else "Todos"
        try:
            year, date_start, date_end, _class_value = self._current_filter_values()
        except ValueError:
            year = date_start = date_end = None
        cache_key = (clase_sel, year, date_start, date_end)
        
        if cache_key in self._especies_cache:
            especies = self._especies_cache[cache_key]
        else:
            df = filter_images(
                self.images_df,
                class_column=self._class_col,
                class_value=clase_sel,
                year=year,
                date_start=date_start,
                date_end=date_end,
            )
            
            especies = sorted(df["scientific_name"].dropna().unique().astype(str))
            self._especies_cache[cache_key] = especies
        
        # Lista de nombres científicos.
        self.list_especies.clear()
        for sp in especies:
            item = QListWidgetItem(sp)
            # Almacenar el nombre original como dato para uso posterior
            item.setData(Qt.UserRole, sp)
            self.list_especies.addItem(item)
        # Selector individual para presencia diaria.
        self.cmb_especie.clear()
        self.cmb_especie.addItems(especies)
        self.cmb_especie.setStyleSheet("""
            QComboBox {
                font-style: italic;
            }
            QComboBox QAbstractItemView {
                font-style: italic;
            }
        """)

        # Si el check "todas" está activo, seleccionar todo
        if self.chk_todas.isChecked():
            for i in range(self.list_especies.count()):
                self.list_especies.item(i).setSelected(True)

    def _toggle_select_all_species(self, checked: bool):
        for i in range(self.list_especies.count()):
            self.list_especies.item(i).setSelected(checked)

    def _reset_estado_ui(self):
        """Deshabilita/limpia controles y restablece el lienzo."""
        self._independent_cache_key = None
        self._independent_records = None
        self._close_summary()
        self._season_overrides.clear()
        self._original_seasons = ()
        self._selected_seasons = ()
        self._season_bounds = None
        self.cmb_proyecto.blockSignals(True)
        self.cmb_proyecto.clear()
        self.cmb_proyecto.blockSignals(False)
        self.lbl_proyecto.setVisible(False)
        self.cmb_proyecto.setVisible(False)
        self.cmb_grafica.setEnabled(False)
        self.btn_graficar.setEnabled(False)
        self.cmb_grafica.setCurrentIndex(0)
        self.cmb_year.clear()
        self.cmb_year.addItem("Todos")
        self.lbl_year.setVisible(False)
        self.cmb_year.setVisible(False)

        self.lbl_independencia.setVisible(False)
        self.cmb_independencia.setVisible(False)

        self.lbl_especie.setVisible(False)
        self.cmb_especie.setVisible(False)
        self.cmb_especie.clear()

        self.lbl_especies_multi.setVisible(False)
        self.list_especies.setVisible(False)
        self.list_especies.clear()

        self.lbl_clase.setVisible(False)
        self.cmb_clase.setVisible(False)
        self.cmb_clase.clear()
        self.chk_todas.setVisible(False)
        self.chk_todas.setChecked(False)

        self.lbl_fecha.setVisible(False)
        self.dt_desde.setVisible(False)
        self.dt_hasta.setVisible(False)

        # Opciones de curva de acumulación
        self.chk_smooth_curve.setVisible(False)
        self.chk_confidence.setVisible(False)
        self.btn_especies.setVisible(False)
        self.lbl_species_selection.setVisible(False)
        self.lbl_species_dialog.setVisible(False)
        self._selected_species = []
        self._species_scope = "all"
        self._selected_stations = []
        self.lbl_station_dialog.setVisible(False)
        self.btn_stations.setVisible(False)
        self.lbl_station_selection.setVisible(False)
        self._update_station_selection_label()

        # Mantener visible la sección de filtros con un estado informativo.
        self.filters_frame.setVisible(True)
        self.lbl_filters_placeholder.setVisible(True)
        for widget in (
            self.lbl_temporal_filter,
            self.rb_all_period,
            self.rb_year,
            self.rb_date_range,
            self.lbl_date_separator,
        ):
            widget.setVisible(False)
        self._invalidate_plot()
        self.btn_limpiar.setEnabled(False)
        self.btn_reiniciar.setEnabled(False)
        self.btn_resumen.setEnabled(False)
        self.btn_ranking.setEnabled(False)
        self._update_analysis_help()
        self.canvas.show_placeholder()



    def _export_plot(self):
        """Exporta la gráfica con un nombre trazable y profesional."""
        if hasattr(self, 'canvas') and self.canvas.fig.get_axes():
            stem = self._last_plot_slug or export_stem(
                "Visualizacion", self.cmb_proyecto.currentText()
            )
            suggested = suggested_export_path(f"{stem}.png")
            filename, selected_filter = QFileDialog.getSaveFileName(
                self, "Exportar gráfica", suggested,
                "PNG (*.png);;PDF (*.pdf);;SVG (*.svg);;JPG (*.jpg)"
            )
            if filename:
                try:
                    expected_extension = {
                        "PNG (*.png)": ".png",
                        "PDF (*.pdf)": ".pdf",
                        "SVG (*.svg)": ".svg",
                        "JPG (*.jpg)": ".jpg",
                    }.get(selected_filter, Path(filename).suffix.lower() or ".png")
                    current_extension = Path(filename).suffix.lower()
                    supported_extensions = {".png", ".pdf", ".svg", ".jpg", ".jpeg"}
                    if current_extension not in supported_extensions:
                        filename += expected_extension
                    elif selected_filter and current_extension != expected_extension:
                        filename = str(Path(filename).with_suffix(expected_extension))
                    dpi = 300  # Alta resolución
                    save_figure_for_export(self.canvas.fig, filename, dpi=dpi)
                    self.canvas.draw_idle()
                    self.status_bar.showMessage(f"Gráfica exportada: {filename}", 3000)
                    self._set_status(
                        "success",
                        "Gráfica exportada",
                        "El archivo se guardó correctamente en la ubicación seleccionada.",
                    )
                except Exception as e:
                    self._set_status("error", "No se pudo exportar la gráfica", str(e))
                    QMessageBox.critical(
                        self,
                        "No fue posible exportar la gráfica",
                        f"No fue posible guardar el archivo seleccionado:\n{e}",
                    )
        else:
            QMessageBox.information(
                self,
                "Gráfica no disponible",
                "Genere una visualización antes de exportar la gráfica.",
            )

    def _copy_citation(self, citation: str) -> None:
        """Copia la cita sugerida y confirma la acción en el mismo botón."""
        QApplication.clipboard().setText(citation)
        self.btn_copy_citation.setText("Cita copiada")
        QTimer.singleShot(1800, lambda: self.btn_copy_citation.setText("Copiar cita"))

    def _build_complete_export_data(self, analysis_key: str) -> pd.DataFrame:
        """Arma la tabla completa de la visualización, sin filtros ni límites de pantalla.

        La gráfica puede mostrar solo una parte de los datos (periodo, grupo, especies,
        estaciones o el top de especies que cabe en pantalla). La descarga CSV, en cambio,
        incluye todos los registros del proyecto activo que sirven a esa visualización:
        todo el periodo, todas las especies, todas las estaciones y todas las temporadas.
        El intervalo de independencia elegido se conserva, porque define qué es un registro.
        """
        images = self.images_df.copy()
        deployments = self.deployments_df.copy()
        minutes = int(self.cmb_independencia.currentData() or 0)

        if analysis_key == "accumulation":
            coverage = estimate_sample_coverage(images, deployments)
            return build_accumulation_table(images).assign(
                sample_coverage_percent=coverage.percent,
                coverage_sampling_units=coverage.units,
                coverage_incidences=coverage.incidences,
                coverage_q1=coverage.uniques,
                coverage_q2=coverage.duplicates,
            )
        if analysis_key == "ranges":
            return build_deployment_ranges_table(deployments)
        if analysis_key == "presence":
            return build_presence_export_table(images, deployments)
        if analysis_key == "activity_pattern":
            independent = select_independent_records(images, deployments, minutes=minutes)
            all_species = max(1, int(independent["scientific_name"].nunique()))
            return build_activity_pattern_table(independent, top_n=all_species)

        seasons = self._available_seasons()
        metric_deployments = seasonal_deployments(deployments, seasons)
        independent = select_independent_records(images, metric_deployments, minutes=minutes)
        all_species = max(1, int(independent["scientific_name"].nunique()))
        build_table = {
            "occupancy": build_occupancy_table,
            "diurnality": build_diurnality_table,
            "relative_abundance": build_relative_abundance_table,
        }[analysis_key]
        data = build_table(
            independent, metric_deployments, top_n=all_species, max_events=None
        )
        if data.empty:
            return data
        order = {season.name: index for index, season in enumerate(seasons)}
        data = data.sort_values(
            "sampling_event", key=lambda names: names.map(order), kind="stable"
        ).reset_index(drop=True)
        season_dates = {season.name: season for season in seasons}
        data.insert(1, "season_start", data["sampling_event"].map(
            lambda name: season_dates[name].start if name in season_dates else None
        ))
        data.insert(2, "season_end", data["sampling_event"].map(
            lambda name: season_dates[name].end if name in season_dates else None
        ))
        return data

    def _complete_export_stem(self, analysis_key: str) -> str:
        """Nombre del CSV completo: proyecto, visualización y periodo total."""
        parts = ["datos-completos"]
        if self._images_min_date is not None and self._images_max_date is not None:
            parts.append(
                f"periodo-{self._images_min_date.strftime('%Y%m%d')}-"
                f"{self._images_max_date.strftime('%Y%m%d')}"
            )
        if analysis_key in {"occupancy", "activity_pattern", "diurnality", "relative_abundance"}:
            minutes = int(self.cmb_independencia.currentData() or 0)
            interval = {0: "sin-intervalo", 30: "30min", 60: "1h", 1440: "24h"}.get(
                minutes, f"{minutes}min"
            )
            parts.append(f"independencia-{interval}")
        return export_stem(
            VISUALIZATIONS[analysis_key][0], self.cmb_proyecto.currentText(), *parts
        )

    def _export_plot_data(self):
        """Guarda todos los datos disponibles para la visualización de la última gráfica."""
        if self._last_plot_data is None:
            QMessageBox.information(
                self,
                "Sin datos para exportar",
                "Genere una gráfica antes de exportar sus datos.",
            )
            return
        analysis_key = self._last_analysis_key
        try:
            complete_data = self._build_complete_export_data(analysis_key)
        except Exception as exc:
            self._set_status("error", "No se pudieron preparar los datos", str(exc))
            QMessageBox.critical(
                self, "Error al preparar los datos",
                f"No fue posible reunir los datos completos de la visualización:\n{exc}",
            )
            return
        stem = self._complete_export_stem(analysis_key)
        suggested = suggested_export_path(f"{stem}.csv")
        filename, _ = QFileDialog.getSaveFileName(
            self,
            "Exportar datos de la gráfica",
            suggested,
            CSV_EXPORT_FILTER,
        )
        if not filename:
            return
        if not filename.lower().endswith(".csv"):
            filename += ".csv"
        try:
            write_csv_export(complete_data, filename)
            self.status_bar.showMessage(
                f"Datos exportados: {_format_count(len(complete_data))} filas.",
                5000,
            )
            self._set_status(
                "success",
                "Datos exportados",
                f"El CSV contiene los {_format_count(len(complete_data))} registros disponibles "
                "para esta visualización en todo el proyecto, sin filtros ni límites de pantalla.",
            )
        except Exception as exc:
            self._set_status("error", "No se pudieron exportar los datos", str(exc))
            QMessageBox.critical(
                self, "Error al exportar datos", f"No fue posible guardar el CSV:\n{exc}"
            )

    def _show_data_summary(self):
        """Abre el resumen flotante del proyecto activo."""
        if (
            self.archive_data is None
            or self.selected_project_id is None
            or self.quality_summary is None
            or self._project_indicators is None
        ):
            return
        descriptor = next(
            item
            for item in self.archive_data.descriptors
            if item.project_id == self.selected_project_id
        )
        self._close_summary()
        dialog = DataSummaryDialog(
            descriptor.label,
            self.quality_summary,
            self._project_indicators,
            self,
            excluded_images=self.excluded_images_df,
            excluded_deployments=self.excluded_deployments_df,
            included_deployments=self.deployments_df,
            source_images=self.archive_data.images,
            source_deployments=self.archive_data.deployments,
            image_filename=descriptor.image_file,
            deployment_filename=Path(self.archive_data.deployment_file).name,
            season_message=self._season_message() if self._season_bounds is not None else "",
            season_warning=not self._defined_seasons(),
        )
        dialog.seasons_requested.connect(self._edit_seasons)
        dialog.finished.connect(lambda: setattr(self, "_summary_dialog", None))
        dialog.setAttribute(Qt.WA_DeleteOnClose, True)
        dialog.show()
        dialog.raise_()
        dialog.activateWindow()
        self._summary_dialog = dialog

    def _close_summary(self):
        if self._summary_dialog is not None:
            self._summary_dialog.close()
            self._summary_dialog = None

    def _defined_seasons(self) -> tuple[Season, ...]:
        return self._season_overrides.get(self.selected_project_id, self._original_seasons)

    def _available_seasons(self) -> tuple[Season, ...]:
        seasons = self._defined_seasons()
        if not seasons and self._season_bounds is not None:
            return (Season("Todo el periodo", *self._season_bounds),)
        return seasons

    def _season_message(self) -> str:
        introduction = (
            "Una temporada agrupa los datos de un periodo de muestreo. "
            "Defina dos o más si desea comparar periodos."
        )
        if not self._defined_seasons():
            heading = (
                "Este proyecto no tiene temporadas asignadas." if not self._original_seasons
                else "No hay temporadas activas en esta sesión."
            )
            return (
                f"{heading} Se usará todo el periodo operativo para ocupación, diurnalidad y RAI. "
                + introduction
            )
        return introduction + " Puede ajustar los nombres y las fechas durante esta sesión."

    def _reset_season_selection(self):
        self._selected_seasons = tuple(
            season.name for season in self._available_seasons()[-MAX_SEASONS:]
        )
        self._update_season_selection_label()

    def _update_season_selection_label(self):
        self.lbl_selected_seasons.setText(
            "Temporadas seleccionadas: " + ", ".join(self._selected_seasons)
            if self._selected_seasons else "No hay temporadas disponibles."
        )

    def _select_seasons(self):
        seasons = self._available_seasons()
        if not seasons:
            return
        dialog = SeasonSelectionDialog(seasons, self._selected_seasons, self)
        if dialog.exec_() == QDialog.Accepted:
            selected = dialog.selected_names()
            if selected != self._selected_seasons:
                self._selected_seasons = selected
                self._update_season_selection_label()
                self._invalidate_plot()

    def _edit_seasons(self):
        if self._season_bounds is None:
            return
        sender = self.sender()
        parent = sender if isinstance(sender, DataSummaryDialog) else self
        original = self._defined_seasons()
        dialog = SeasonEditorDialog(
            original, self._original_seasons, self._season_bounds, self.deployments_df, parent
        )
        if dialog.exec_() != QDialog.Accepted or tuple(dialog.seasons) == original:
            return
        self._season_overrides[self.selected_project_id] = tuple(dialog.seasons)
        self._reset_season_selection()
        self._independent_cache_key = None
        if self._summary_dialog is not None:
            self._summary_dialog.set_season_message(self._season_message(), not self._defined_seasons())
        if self.cmb_grafica.currentData() in SEASON_METRICS:
            self._invalidate_plot()

    def _export_species_ranking(self):
        """Exporta el ranking taxonómico del proyecto activo en CSV UTF-8."""
        if self.images_df is None or self.deployments_df is None:
            return
        if self._species_ranking is None:
            self._species_ranking = build_species_ranking(
                self.images_df,
                self.deployments_df,
                interval_minutes=30,
            )
        stem = export_stem(
            "Resumen_especies", self.cmb_proyecto.currentText(), "independencia-30min"
        )
        suggested = suggested_export_path(f"{stem}.csv")
        filename, _ = QFileDialog.getSaveFileName(
            self,
            "Descargar resumen de especies",
            suggested,
            CSV_EXPORT_FILTER,
        )
        if not filename:
            return
        if not filename.lower().endswith(".csv"):
            filename += ".csv"
        try:
            write_csv_export(self._species_ranking, filename)
            self._set_status(
                "success",
                "Resumen de especies descargado",
                f"Se guardaron {_format_count(len(self._species_ranking))} especies con "
                "un intervalo de independencia de 30 minutos.",
            )
        except Exception as exc:
            self._set_status("error", "No se pudo descargar el resumen", str(exc))
            QMessageBox.critical(
                self,
                "Error al descargar el resumen",
                f"No fue posible guardar el archivo CSV:\n{exc}",
            )



    def _activate_project(self, project_id: str):
        """Prepara un único proyecto; nunca entrega toda la iniciativa a una gráfica."""
        self._close_summary()
        raw_images, deployments = self.archive_data.select_project(project_id)
        normalized = normalizar_images(raw_images)
        quality_result = evaluate_data_quality(normalized, deployments)
        quality = quality_result.report

        self.selected_project_id = project_id
        self.images_df = quality_result.included_images
        self.excluded_images_df = quality_result.excluded_images
        self.quality_summary = quality
        self.deployments_df = quality_result.included_deployments
        self._season_bounds = project_bounds(self.deployments_df)
        self._original_seasons = original_seasons(self.deployments_df)
        self._reset_season_selection()
        self.excluded_deployments_df = quality_result.excluded_deployments
        self._class_col = None
        self._images_min_date = None
        self._images_max_date = None
        self._especies_cache.clear()
        self._independent_cache_key = None
        self._independent_records = None
        self._project_indicators = None
        self._species_ranking = None

        self.cmb_grafica.setCurrentIndex(0)
        self._invalidate_plot()
        self.canvas.show_placeholder(
            "Proyecto listo",
            "Seleccione una visualización. La gráfica inicial se generará con los filtros predeterminados.",
        )

        date_minimums = []
        date_maximums = []
        timestamps = self.images_df["timestamp"].dropna()
        if not timestamps.empty:
            date_minimums.append(timestamps.min().normalize())
            date_maximums.append(timestamps.max().normalize())
        deployment_starts = pd.to_datetime(
            self.deployments_df["start_date"], errors="coerce"
        ).dropna()
        deployment_ends = pd.to_datetime(
            self.deployments_df["end_date"], errors="coerce"
        ).dropna()
        if not deployment_starts.empty:
            date_minimums.append(deployment_starts.min().normalize())
        if not deployment_ends.empty:
            date_maximums.append(deployment_ends.max().normalize())
        if date_minimums and date_maximums:
            self._images_min_date = min(date_minimums)
            self._images_max_date = max(date_maximums)

        for candidate in ("class", "taxon_class", "class_name"):
            column = self._find_col_case_insensitive(self.images_df, candidate)
            if column:
                self._class_col = column
                break

        self.cmb_clase.blockSignals(True)
        self.cmb_clase.clear()
        self.cmb_clase.addItem("Todos")
        if self._class_col:
            classes = (
                self.images_df[self._class_col]
                .dropna()
                .astype(str)
                .str.strip()
                .str.capitalize()
                .replace({"Mamalia": "Mammalia"})
                .unique()
            )
            preferred = ["Aves", "Mammalia"]
            remaining = sorted(value for value in classes if value not in preferred)
            for value in preferred + remaining:
                if value in classes:
                    self.cmb_clase.addItem(value)
        self.cmb_clase.blockSignals(False)

        if self._images_min_date is not None and self._images_max_date is not None:
            minimum = QDate(
                self._images_min_date.year,
                self._images_min_date.month,
                self._images_min_date.day,
            )
            maximum = QDate(
                self._images_max_date.year,
                self._images_max_date.month,
                self._images_max_date.day,
            )
            for control in (self.dt_desde, self.dt_hasta):
                control.blockSignals(True)
                control.setDateRange(minimum, maximum)
            self.dt_desde.setDate(minimum)
            self.dt_hasta.setDate(maximum)
            for control in (self.dt_desde, self.dt_hasta):
                control.blockSignals(False)

        self._poblar_combo_anios_deployments()
        self._refrescar_listado_especies()
        has_data = not self.images_df.empty and not self.deployments_df.empty
        self._project_indicators = build_project_indicators(
            self.images_df,
            self.deployments_df,
            interval_minutes=30,
            class_column=self._class_col,
        )
        self.cmb_grafica.setEnabled(has_data)
        self.btn_graficar.setEnabled(has_data)
        self._update_analysis_help()
        self.btn_resumen.setEnabled(True)
        self.btn_ranking.setEnabled(has_data)
        self.status_bar.showMessage(
            f"Proyecto {project_id}: {_format_count(quality.included_records)} registros utilizados de "
            f"{_format_count(quality.total_records)} disponibles; "
            f"{_format_count(quality.excluded_records)} excluidos.",
            6000,
        )
        self.btn_limpiar.setEnabled(has_data)
        self.btn_reiniciar.setEnabled(True)
        state = "success" if has_data else "warning"
        title = "Proyecto listo para analizar" if has_data else "Proyecto sin datos utilizables"
        self._set_status(
            state,
            title,
            f"Se utilizarán {_format_count(quality.included_records)} registros y se "
            f"excluirán {_format_count(quality.excluded_records)} según las reglas de calidad.",
        )
        QTimer.singleShot(0, self._show_data_summary)

    def _on_project_selected(self, _index: int):
        """Cambia el proyecto activo de una iniciativa."""
        project_id = self.cmb_proyecto.currentData()
        if not project_id or self.archive_data is None:
            self._close_summary()
            self.selected_project_id = None
            self.images_df = None
            self.deployments_df = None
            self.excluded_images_df = None
            self.excluded_deployments_df = None
            self.quality_summary = None
            self._project_indicators = None
            self._species_ranking = None
            self._independent_cache_key = None
            self._independent_records = None
            self._invalidate_plot()
            self.cmb_grafica.setCurrentIndex(0)
            self.cmb_grafica.setEnabled(False)
            self.btn_graficar.setEnabled(False)
            self.btn_resumen.setEnabled(False)
            self.btn_ranking.setEnabled(False)
            self.canvas.show_placeholder(
                "Seleccione un proyecto",
                "Elija uno de los proyectos de la iniciativa para continuar.",
            )
            self._set_status(
                "project-required",
                "Seleccione un proyecto",
                "La iniciativa está cargada. Elija un proyecto para habilitar las visualizaciones.",
            )
            return
        self._activate_project(str(project_id))

    # Acciones
    def cargar_zip(self):
        path_zip, _ = QFileDialog.getOpenFileName(
            self,
            "Seleccione una exportación de Wildlife Insights",
            str(self._archive_directory if self._archive_directory.is_dir() else documents_directory()),
            "Archivos ZIP (*.zip)",
        )
        if not path_zip:
            return
        self._archive_directory = Path(path_zip).parent
        
        # Restablece el proyecto activo antes de cargar otro ZIP.
        self.archive_data = None
        self.selected_project_id = None
        self.excluded_images_df = None
        self.excluded_deployments_df = None
        self.quality_summary = None
        self.images_df = None
        self.deployments_df = None
        self._class_col = None
        self._images_min_date = None
        self._images_max_date = None
        self._especies_cache.clear()
        self._project_indicators = None
        self._species_ranking = None
        self._reset_estado_ui()
        
        self.progress_bar.setVisible(True)
        self.progress_bar.setValue(0)
        self.btn_cargar.setEnabled(False)
        self.status_bar.showMessage("Cargando datos...")
        self._set_status(
            "loading",
            "Validando la exportación",
            "Leyendo la estructura, consolidando proyectos y evaluando los archivos requeridos.",
        )
        
        # Carga el ZIP en segundo plano para mantener la interfaz disponible.
        self.loading_thread = DataLoadingThread(path_zip)
        self.loading_thread.progress.connect(self.progress_bar.setValue)
        self.loading_thread.finished_loading.connect(self._on_data_loaded)
        self.loading_thread.error_occurred.connect(self._on_loading_error)
        self.loading_thread.start()

    def _on_data_loaded(self, archive_data, message):
        """Configura la interfaz después de validar y consolidar el ZIP."""
        try:
            if not isinstance(archive_data, WildlifeInsightsArchive):
                raise TypeError("El cargador no devolvió una exportación válida.")

            self.archive_data = archive_data
            self.cmb_proyecto.blockSignals(True)
            self.cmb_proyecto.clear()
            if archive_data.is_initiative:
                self.cmb_proyecto.addItem("Seleccione un proyecto…", None)
                for descriptor in archive_data.descriptors:
                    self.cmb_proyecto.addItem(descriptor.label, descriptor.project_id)
                self.lbl_proyecto.setVisible(True)
                self.cmb_proyecto.setVisible(True)
                self.cmb_proyecto.setCurrentIndex(0)
            else:
                descriptor = archive_data.descriptors[0]
                self.cmb_proyecto.addItem(descriptor.label, descriptor.project_id)
                self.lbl_proyecto.setVisible(False)
                self.cmb_proyecto.setVisible(False)
            self.cmb_proyecto.blockSignals(False)

            if archive_data.is_initiative:
                self._on_project_selected(0)
            else:
                self._activate_project(archive_data.descriptors[0].project_id)

            self.progress_bar.setVisible(False)
            self.btn_cargar.setEnabled(True)
            self.btn_reiniciar.setEnabled(True)
            if archive_data.is_initiative:
                self.status_bar.showMessage(
                    f"Iniciativa cargada: {len(archive_data.descriptors)} proyectos. "
                    "Seleccione uno para continuar.",
                    6000,
                )
                self._set_status(
                    "project-required",
                    "Iniciativa cargada",
                    f"Se consolidaron {_format_count(len(archive_data.descriptors))} proyectos y "
                    f"{_format_count(len(archive_data.images))} registros. Seleccione un proyecto.",
                )

        except Exception as e:
            self._on_loading_error(str(e))
            
    def _on_loading_error(self, error_message):
        """Callback cuando hay error en la carga"""
        self.progress_bar.setVisible(False)
        self.btn_cargar.setEnabled(True)
        self.status_bar.showMessage("No fue posible cargar la exportación", 3000)
        self._set_status(
            "error",
            "No fue posible cargar la exportación",
            "Revise el mensaje de error y seleccione un ZIP válido de Wildlife Insights.",
        )
        QMessageBox.critical(self, "Error al cargar la exportación", error_message)

    def _on_cambio_grafica(self, _idx: int):
        analysis_key = self.cmb_grafica.currentData()
        has_chart = analysis_key is not None
        is_ranges = analysis_key == "ranges"
        is_accumulation = analysis_key == "accumulation"
        is_independent_metric = analysis_key in {
            "occupancy", "activity_pattern", "diurnality", "relative_abundance"
        }
        uses_species = has_chart and analysis_key not in {"ranges", "accumulation"}
        uses_stations = analysis_key in {"ranges", "presence"}

        self.filters_frame.setVisible(True)
        self.lbl_filters_placeholder.setVisible(not has_chart)
        for widget in (
            self.lbl_temporal_filter,
            self.rb_all_period,
            self.rb_year,
            self.rb_date_range,
            self.lbl_date_separator,
        ):
            widget.setVisible(has_chart)
        self.lbl_year.setVisible(has_chart)
        self.cmb_year.setVisible(has_chart)
        self.lbl_fecha.setVisible(has_chart)
        self.dt_desde.setVisible(has_chart)
        self.dt_hasta.setVisible(has_chart)
        for control in (self.btn_select_seasons, self.btn_edit_seasons, self.lbl_selected_seasons):
            control.setVisible(analysis_key in SEASON_METRICS)
        self.lbl_independencia.setVisible(is_independent_metric)
        self.cmb_independencia.setVisible(is_independent_metric)

        self.lbl_clase.setVisible(False)
        self.cmb_clase.setVisible(False)
        self.lbl_especies_multi.setVisible(False)
        self.list_especies.setVisible(False)
        self.chk_todas.setVisible(False)
        self.lbl_especie.setVisible(False)
        self.cmb_especie.setVisible(False)
        self.lbl_species_dialog.setVisible(uses_species)
        self.btn_especies.setVisible(uses_species)
        self.lbl_species_selection.setVisible(uses_species)
        self.lbl_station_dialog.setVisible(uses_stations)
        self.btn_stations.setVisible(uses_stations)
        self.lbl_station_selection.setVisible(uses_stations)

        self.chk_smooth_curve.setVisible(is_accumulation)
        self.chk_confidence.setVisible(is_accumulation)
        self._update_analysis_layout()
        self._update_analysis_help()
        self._reset_filters_for_analysis(analysis_key)
        if has_chart:
            self._set_status(
                "ready",
                "Generando visualización inicial",
                "Se aplicarán los valores predeterminados para el proyecto activo.",
            )
            QTimer.singleShot(0, self._graficar)

    def _accion_limpiar(self):
        """Restablece todos los filtros de la visualización actual."""
        analysis_key = self.cmb_grafica.currentData()
        if analysis_key is None:
            return
        if analysis_key in SEASON_METRICS:
            self._reset_season_selection()
        self._reset_filters_for_analysis(analysis_key)
        self._set_status(
            "ready",
            "Filtros restablecidos",
            "Se recuperaron los valores predeterminados del proyecto y la visualización.",
        )
        QTimer.singleShot(0, self._graficar)

    def _accion_reiniciar(self):
        """Permite cambiar de insumo: resetea estado y vuelve a abrir el diálogo."""
        message_box = _yes_no_message_box(
            self,
            "Cambiar de proyecto cargado",
            "Se cerrará la exportación actual y podrá seleccionar un nuevo archivo ZIP.\n\n"
            "¿Desea continuar?",
        )
        resp = message_box.exec_()
        if resp == QMessageBox.Yes:
            self.cargar_zip()

    def _graficar(self):
        if self.images_df is None or self.deployments_df is None:
            QMessageBox.warning(
                self,
                "Datos no disponibles",
                "Cargue primero una exportación ZIP válida de Wildlife Insights.",
            )
            return

        opcion = self.cmb_grafica.currentText()
        analysis_key = self.cmb_grafica.currentData()
        try:
            self._invalidate_plot()
            year, date_start, date_end, class_value = self._current_filter_values()
            filtered_images = filter_images(
                self.images_df,
                class_column=self._class_col,
                class_value=class_value,
                year=year,
                date_start=date_start,
                date_end=date_end,
            )
            filtered_deployments = filter_deployments(
                self.deployments_df,
                year=year,
                date_start=date_start,
                date_end=date_end,
            )
            station_counts = None
            if analysis_key in {"ranges", "presence"}:
                active_stations = self._sampling_station_names(filtered_deployments)
                selected_stations = (self._selected_stations or active_stations)[:MAX_TIMELINE_STATIONS]
                station_labels = sampling_station_labels(filtered_deployments)
                shown = station_labels.isin(selected_stations)
                filtered_deployments = filtered_deployments.loc[shown]
                station_counts = (
                    station_labels.loc[shown].nunique(),
                    len(self._sampling_station_names(self.deployments_df)),
                )
                valid_deployments = set(
                    filtered_deployments["deployment_id"].dropna().astype(str)
                )
                filtered_images = filtered_images.loc[
                    filtered_images["deployment_id"].astype(str).isin(valid_deployments)
                ].copy()
            all_species_filtered_images = filtered_images.copy()
            if self._selected_species:
                filtered_images = filter_images(
                    filtered_images,
                    species=self._selected_species,
                )
            self.canvas.fig.clf()
            export_data = None
            omitted_seasons = 0
            independence_minutes = int(self.cmb_independencia.currentData() or 0)

            if analysis_key == "accumulation":
                if filtered_images.empty:
                    raise ValueError("No hay registros para los filtros seleccionados.")
                ax = self.canvas.fig.add_subplot(111)
                use_confidence = (
                    self.chk_confidence.isChecked()
                    and self.chk_confidence.isVisible()
                )
                use_smooth = (self.chk_smooth_curve.isChecked() and 
                             self.chk_smooth_curve.isVisible())
                
                coverage = estimate_sample_coverage(filtered_images, filtered_deployments)
                plot_accumulation_curve_mpl(
                    filtered_images, filtered_deployments, ax,
                    confidence_interval=use_confidence, smooth_curve=use_smooth, coverage=coverage,
                )
                export_data = build_accumulation_table(filtered_images).assign(
                    sample_coverage_percent=coverage.percent,
                    coverage_sampling_units=coverage.units,
                    coverage_incidences=coverage.incidences,
                    coverage_q1=coverage.uniques,
                    coverage_q2=coverage.duplicates,
                )

            elif analysis_key == "ranges":
                if filtered_deployments.empty:
                    raise ValueError(
                        "No hay estaciones de muestreo activas en el periodo seleccionado."
                    )
                ax = self.canvas.fig.add_subplot(111)
                plot_site_dates_mpl(filtered_deployments, ax)
                export_data = build_deployment_ranges_table(filtered_deployments)

            elif analysis_key == "presence":
                especie = self._selected_species[0] if self._selected_species else ""
                if not especie:
                    QMessageBox.warning(
                        self,
                        "Seleccione una especie",
                        "Seleccione una especie para la matriz de presencia diaria.",
                    )
                    return
                if filtered_deployments.empty:
                    raise ValueError(
                        "No hay estaciones de muestreo activas en el periodo seleccionado."
                    )
                ax = self.canvas.fig.add_subplot(111)
                plot_presence_absence_mpl(
                    filtered_images, filtered_deployments, especie, ax,
                    class_col=self._class_col,
                    class_filter=class_value,
                )
                export_data = build_presence_export_table(
                    all_species_filtered_images,
                    filtered_deployments,
                )

            elif analysis_key in {
                "occupancy", "activity_pattern", "diurnality", "relative_abundance"
            }:
                seasonal = analysis_key in SEASON_METRICS
                active_seasons = self._available_seasons() if seasonal else ()
                metric_deployments = (
                    seasonal_deployments(filtered_deployments, active_seasons)
                    if seasonal else filtered_deployments
                )
                cache_key = (
                    self.selected_project_id,
                    year,
                    date_start.isoformat() if date_start is not None else None,
                    date_end.isoformat() if date_end is not None else None,
                    class_value,
                    tuple(self._selected_species),
                    independence_minutes,
                    active_seasons,
                )
                if cache_key != self._independent_cache_key:
                    self._independent_records = select_independent_records(
                        filtered_images,
                        metric_deployments,
                        minutes=independence_minutes,
                    )
                    self._independent_cache_key = cache_key
                independent = self._independent_records
                if seasonal:
                    selected_names = list(self._selected_seasons)
                    independent = independent.loc[independent["sampling_event"].isin(selected_names)]
                    metric_deployments = metric_deployments.loc[
                        metric_deployments["subproject_name"].isin(selected_names)
                    ]
                    omitted_seasons = len(selected_names) - metric_deployments["subproject_name"].nunique()
                if independent.empty or metric_deployments.empty:
                    detail = (
                        "Las temporadas y los filtros elegidos deben coincidir con al menos "
                        "un evento activo y un registro. Revise las fechas, las temporadas o las especies."
                        if seasonal else "Revise las fechas o las especies seleccionadas."
                    )
                    self.canvas.show_placeholder("Sin registros en la selección", detail)
                    self._set_status("warning", "Sin registros en la selección", detail)
                    self.lbl_plot_area.setText("Ajuste los filtros y vuelva a generar la gráfica.")
                    return
                ax = self.canvas.fig.add_subplot(111)
                if not seasonal:
                    export_data = build_activity_pattern_table(
                        independent,
                        top_n=max(10, len(self._selected_species)),
                    )
                    plot_activity_pattern_mpl(
                        export_data, ax, interval_minutes=independence_minutes
                    )
                else:
                    build_table, plot_metric = {
                        "occupancy": (build_occupancy_table, plot_occupancy_mpl),
                        "diurnality": (build_diurnality_table, plot_diurnality_mpl),
                        "relative_abundance": (build_relative_abundance_table, plot_relative_abundance_mpl),
                    }[analysis_key]
                    export_data = build_table(
                        independent, metric_deployments, top_n=max(15, len(self._selected_species))
                    )
                    if not export_data.empty:
                        order = {name: index for index, name in enumerate(selected_names)}
                        export_data = export_data.sort_values(
                            "sampling_event", key=lambda names: names.map(order), kind="stable"
                        ).reset_index(drop=True)
                        season_dates = {season.name: season for season in active_seasons}
                        export_data.insert(1, "season_start", export_data["sampling_event"].map(
                            lambda name: season_dates[name].start
                        ))
                        export_data.insert(2, "season_end", export_data["sampling_event"].map(
                            lambda name: season_dates[name].end
                        ))
                        plot_metric(export_data, ax)
                if export_data.empty:
                    raise ValueError(
                        self._metric_unavailable_message(
                            analysis_key,
                            independent,
                            metric_deployments,
                        )
                    )

            else:
                self.canvas.show_placeholder()
                return

            filter_context = self._plot_filter_context(
                filtered_images,
                station_counts=station_counts,
                independence_minutes=(
                    independence_minutes
                    if analysis_key in {
                        "occupancy", "activity_pattern", "diurnality", "relative_abundance"
                    }
                    else None
                ),
            )
            if self.canvas.fig.axes:
                ax.set_title(
                    self._visualization_title(analysis_key, export_data),
                    fontsize=12,
                    fontweight="bold",
                    loc="left",
                )
            self.canvas.fig.text(
                0.01,
                0.012,
                f"{self.cmb_proyecto.currentText()} | Filtros aplicados: {filter_context}",
                fontsize=8.5,
                color="#50656E",
                ha="left",
            )

            _safe_tight_layout(self.canvas.fig)
            self.canvas.draw()
            
            self._last_plot_data = export_data
            self._last_analysis_key = analysis_key
            self._last_plot_slug = self._build_export_stem(
                analysis_key,
                export_data,
                independence_minutes=(
                    independence_minutes
                    if analysis_key in {
                        "occupancy", "activity_pattern", "diurnality", "relative_abundance"
                    }
                    else None
                ),
            )
            self.btn_export_plot.setEnabled(True)
            self.btn_export_data.setEnabled(export_data is not None)
            self.status_bar.showMessage(
                f"Gráfica generada con {_format_count(len(export_data))} filas exportables.",
                5000,
            )
            self.lbl_plot_area.setText(
                f"{opcion} · {_format_count(len(export_data))} filas disponibles para exportar"
            )
            omitted_note = (
                f" Temporadas sin operación en el rango filtrado: {omitted_seasons}."
                if omitted_seasons else ""
            )
            self._set_status(
                "success",
                "Visualización generada",
                "La gráfica está lista. Puede exportar la imagen o todos los datos disponibles para esta visualización."
                + omitted_note,
            )

        except Exception as e:
            self._set_status(
                "error",
                "No fue posible generar la visualización",
                str(e),
            )
            QMessageBox.critical(self, "Error al generar la visualización", str(e))
            self._invalidate_plot()


def main():
    """Configura Qt para Windows y ejecuta la ventana principal."""
    os.environ.setdefault("QT_AUTO_SCREEN_SCALE_FACTOR", "1")
    os.environ.setdefault("QT_ENABLE_HIGHDPI_SCALING", "1")
    if sys.platform == "win32":
        try:
            import ctypes

            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(
                "InstitutoHumboldt.CamTrapFlow.WIsualization"
            )
        except (AttributeError, OSError):
            pass
    QApplication.setAttribute(Qt.AA_EnableHighDpiScaling, True)
    QApplication.setAttribute(Qt.AA_UseHighDpiPixmaps, True)
    # Oculta el botón «?» de los diálogos: la aplicación no ofrece ayuda contextual.
    QApplication.setAttribute(Qt.AA_DisableWindowContextHelpButton, True)
    try:
        QApplication.setHighDpiScaleFactorRoundingPolicy(
            Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
        )
    except (AttributeError, TypeError):
        pass
    app = QApplication(sys.argv)
    app.setApplicationName("WIsualization")
    app.setApplicationDisplayName("WIsualization")
    app.setOrganizationName("Instituto Humboldt")
    app_icon_path = _resource_path("icons", "app.ico")
    if os.path.exists(app_icon_path):
        app.setWindowIcon(QIcon(app_icon_path))
    app.setStyle("Fusion")
    win = MainWindow()
    # La ventana ya se maximiza en __init__(), pero aseguramos que se muestre
    win.show()
    QTimer.singleShot(0, win._apply_native_taskbar_icon)
    sys.exit(app.exec_())


if __name__ == "__main__" and __package__ is None:
    main()
