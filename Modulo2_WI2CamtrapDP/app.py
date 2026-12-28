# Copyright (c) 2025-2026 Instituto de Investigación de Recursos Biológicos Alexander von Humboldt (Red OTUS).
# SPDX-License-Identifier: GPL-3.0-or-later

"""Interfaz de conversión de proyectos de Wildlife Insights a Camtrap DP."""

import sys
import os
import re
import zipfile
import json
import threading
from pathlib import Path
from datetime import datetime

import pytz
from PyQt5 import QtWidgets, uic, QtCore, QtGui
from PyQt5.QtCore import Qt, QObject, QThread, pyqtSignal, QStandardPaths
from PyQt5.QtGui import QColor, QIcon, QPixmap
from PyQt5.QtWidgets import (
    QFileDialog, QMessageBox, QTableWidget, QTableWidgetItem,
    QLabel, QWidget, QHBoxLayout, QVBoxLayout, QGroupBox, QFrame,
    QDialog, QDialogButtonBox, QTextEdit, QPushButton
)

from camtrapdp.processor import process_zip as _proc_zip


class AspectLabel(QLabel):
    """Etiqueta que ajusta una imagen sin alterar su proporción."""
    
    def __init__(self, parent=None, fit="height"):
        super().__init__(parent)
        self._orig = None
        self._fit = fit
        self.setAlignment(Qt.AlignCenter)
    
    def setPixmap(self, pm: QPixmap):
        """Almacena el pixmap original y lo reescala según el tamaño actual."""
        self._orig = pm
        self._rescale()
    
    def resizeEvent(self, e):
        """Reescala la imagen cuando el widget cambia de tamaño."""
        super().resizeEvent(e)
        self._rescale()
    
    def _rescale(self):
        """Reescala el pixmap original según el modo de ajuste configurado."""
        if not isinstance(self._orig, QPixmap) or self._orig.isNull():
            super().setPixmap(QPixmap())
            return
        
        # Reescalar según el modo configurado
        if self._fit == "height":
            pm2 = self._orig.scaledToHeight(max(1, self.height()), Qt.SmoothTransformation)
        elif self._fit == "width":
            pm2 = self._orig.scaledToWidth(max(1, self.width()), Qt.SmoothTransformation)
        else:  # "both"
            pm2 = self._orig.scaled(self.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation)
        
        super().setPixmap(pm2)


class CopyableLogTable(QTableWidget):
    """Tabla de seguimiento con copia por teclado y menú contextual."""

    def _selection_text(self, all_rows: bool = False) -> str:
        indexes = []
        if all_rows:
            indexes = [
                self.model().index(row, column)
                for row in range(self.rowCount())
                for column in range(self.columnCount())
            ]
        else:
            indexes = sorted(
                self.selectedIndexes(),
                key=lambda index: (index.row(), index.column()),
            )
        if not indexes:
            return ""
        rows: dict[int, dict[int, str]] = {}
        for index in indexes:
            rows.setdefault(index.row(), {})[index.column()] = str(index.data() or "")
        return "\n".join(
            "\t".join(columns[column] for column in sorted(columns))
            for _, columns in sorted(rows.items())
        )

    def copy_selection(self, all_rows: bool = False) -> None:
        text = self._selection_text(all_rows=all_rows)
        if text:
            QtWidgets.QApplication.clipboard().setText(text)

    def keyPressEvent(self, event):
        if event.matches(QtGui.QKeySequence.Copy):
            self.copy_selection()
            event.accept()
            return
        super().keyPressEvent(event)

    def contextMenuEvent(self, event):
        menu = QtWidgets.QMenu(self)
        copy_selected = menu.addAction("Copiar selección")
        copy_all = menu.addAction("Copiar todo el seguimiento")
        selected = menu.exec_(event.globalPos())
        if selected is copy_selected:
            self.copy_selection()
        elif selected is copy_all:
            self.copy_selection(all_rows=True)


class ClosedComboWheelFilter(QObject):
    """Evita cambios accidentales con la rueda cuando el desplegable está cerrado."""

    def eventFilter(self, watched, event):
        if event.type() == QtCore.QEvent.Wheel and not watched.view().isVisible():
            event.ignore()
            return True
        return super().eventFilter(watched, event)


def _localized_exception_message(exc: Exception) -> str:
    """Convierte fallos técnicos frecuentes en mensajes accionables en español."""
    message = str(exc).strip()
    parser_match = re.search(
        r"Expected\s+(\d+)\s+fields?.*?line\s+(\d+).*?saw\s+(\d+)",
        message,
        flags=re.IGNORECASE,
    )
    if parser_match:
        expected, line, observed = parser_match.groups()
        return (
            f"La estructura del archivo CSV es inconsistente en la fila {line}: "
            f"se esperaban {expected} campos y se encontraron {observed}. Revise "
            "delimitadores adicionales, comillas sin cerrar o cambios manuales."
        )
    if isinstance(exc, zipfile.BadZipFile):
        return "El archivo seleccionado no es un ZIP válido o está dañado."
    if isinstance(exc, UnicodeDecodeError):
        return "No fue posible leer un CSV porque su codificación de texto no es compatible."
    if isinstance(exc, KeyError):
        field = message.strip("'\"")
        return f"No se encontró el campo requerido '{field}' en los datos de entrada."
    if message:
        spanish_markers = (
            " no ", " falta ", " archivo ", " datos ", " validación", " proceso",
            " registro", " columna", " fila", " proyecto", " requiere",
        )
        lowered = f" {message.casefold()} "
        if any(marker in lowered for marker in spanish_markers):
            return message
    return (
        "Se produjo un error técnico no previsto durante la conversión. Revise la "
        "estructura del ZIP y los datos de entrada. Si persiste, informe al equipo "
        f"técnico indicando la categoría {type(exc).__name__}."
    )


# Adaptador de la conversión

def _resolve_pipeline():
    """Crea el adaptador entre la interfaz y la API pública ``process_zip``."""

    def _check_artifacts(work_dir: Path):
        """Comprueba que existan el descriptor y al menos una tabla con contenido."""
        out = Path(work_dir) / "output"
        dp  = out / "datapackage.json"
        csvs = [out / "deployments.csv", out / "media.csv", out / "observations.csv"]
        ok = out.exists() and dp.exists() and any(p.exists() and p.stat().st_size > 0 for p in csvs)
        return ok, out, dp, csvs

    def run_pipeline(zip_path: Path, out_dir: Path, options: dict, log_cb, progress_cb):
        """Ejecuta la conversión y normaliza su resultado para la interfaz."""
        try:
            def safe_progress(*args, **kwargs):
                """Normaliza cualquier actualización como ``(porcentaje, mensaje)``."""
                try:
                    percentage = int(args[0]) if args else -1
                except (TypeError, ValueError):
                    percentage = -1
                message = ""
                if len(args) >= 2 and args[1] is not None:
                    message = str(args[1])
                elif "message" in kwargs:
                    message = str(kwargs.get("message") or "")
                try:
                    progress_cb(percentage, message)
                except Exception:
                    pass

            work_dir = Path(_proc_zip(
                zip_path,
                out_dir,
                logger=log_cb,
                report_progress=safe_progress,
                validate=bool(options.get("validate", True)),
                make_zip=bool(options.get("make_zip", True)),
                overwrite=bool(options.get("overwrite", False)),
                timezone_hint=str(options.get("timezone_hint", "America/Bogota")),
                is_cancelled=options.get("is_cancelled"),
            ))
            artifacts_ok, _, _, _ = _check_artifacts(work_dir)
            if not artifacts_ok:
                return False, str(work_dir), (
                    "No se generaron todos los artefactos requeridos. Revise los permisos, "
                    "el espacio disponible y el seguimiento de la ejecución."
                )
            return True, str(work_dir), "Proceso completado."
        except Exception as exc:
            return False, "", _localized_exception_message(exc)

    return run_pipeline

# Pipeline resuelto según la API disponible
RUN_PIPELINE = _resolve_pipeline()


# Conversión en segundo plano
class Worker(QObject):
    """Ejecuta la conversión en un hilo de Qt y comunica su resultado por señales."""
    
    # Señales Qt
    progress = pyqtSignal(int, str)        # (porcentaje, mensaje)
    finished = pyqtSignal(bool, str, str)  # (ok, work_dir, mensaje)
    
    def __init__(self, zip_path: Path, out_dir: Path, options: dict):
        super().__init__()
        self.zip_path = Path(zip_path)
        self.out_dir = Path(out_dir)
        self.options = options
        self._cancel_event = threading.Event()
        self.options["is_cancelled"] = self._cancel_event.is_set

    def cancel(self):
        """Registra una solicitud de cancelación que el procesador consulta de forma segura."""
        self._cancel_event.set()
    
    def _log(self, msg: str):
        """Emite un mensaje de log sin porcentaje de progreso."""
        self.progress.emit(-1, str(msg))
    
    def _progress(self, pct: int, msg: str = ""):
        """Emite una actualización de progreso con porcentaje."""
        self.progress.emit(int(pct), str(msg))
    
    def run(self):
        """Ejecuta el procesador y emite el resultado o el mensaje de error."""
        ok, work_dir, err_or_ok = RUN_PIPELINE(
            self.zip_path, self.out_dir, self.options,
            log_cb=self._log, progress_cb=self._progress
        )
        self.finished.emit(ok, work_dir, err_or_ok)



def resource_path(*parts) -> Path:
    """Resuelve un recurso del código fuente o del directorio temporal de PyInstaller."""
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
    return base.joinpath(*parts)


def _now() -> str:
    """Devuelve la hora local en formato HH:MM:SS."""
    return datetime.now().strftime("%H:%M:%S")


def _tz_items_with_gmt(ids):
    """Genera las opciones de zona horaria con su desfase GMT actual."""
    items = []
    for tzid in ids:
        try:
            tz = pytz.timezone(tzid)
            offset = datetime.now(tz).utcoffset()
            total_min = 0 if offset is None else int(offset.total_seconds() // 60)
            sign = "-" if total_min < 0 else "+"
            hh, mm = divmod(abs(total_min), 60)
            items.append((f"(GMT{sign}{hh:02d}:{mm:02d}) {tzid}", tzid))
        except Exception:
            items.append((tzid, tzid))
    return items


def _emoji_for(level: str) -> str:
    """Devuelve el icono asociado al nivel del mensaje."""
    return {"ERROR": "🔴", "WARN": "🟡", "OK": "🟢", "INFO": "🔵"}.get(level, "🔵")


def _level_from_msg(msg: str) -> str:
    """Infiere el nivel de seguimiento a partir del mensaje."""
    s = msg.strip().lower()
    for prefix in ("[error]", "[warn]", "[warning]", "[ok]", "[info]"):
        if s.startswith(prefix):
            s = s[len(prefix):].strip()
            if prefix == "[error]":
                return "ERROR"
            if prefix in ("[warn]", "[warning]"):
                return "WARN"
            if prefix == "[ok]":
                return "OK"
            break
    if s.startswith("error") or "traceback" in s:
        return "ERROR"
    if s.startswith("warn") or "warning" in s or "advertencia" in s:
        return "WARN"
    if s.startswith("validación: ok") or s.startswith("listo") or "proceso completado" in s:
        return "OK"
    return "INFO"


def _detect_initiative_zip(zip_path: Path) -> int:
    """Cuenta los archivos images_*.csv. Más de uno identifica una iniciativa."""
    count = 0
    with zipfile.ZipFile(str(zip_path), "r") as z:
        for n in z.namelist():
            base = os.path.basename(n).lower()
            if base.startswith("images_") and base.endswith(".csv"):
                count += 1
    return count


def _build_publication_email(
    datapackage: dict,
    datapackage_path: Path,
    work_dir: Path | None = None,
) -> str:
    """Construye el correo de solicitud de publicación a partir del descriptor."""

    def value(key: str, default="") -> str:
        raw = datapackage.get(key, default)
        return "" if raw is None else str(raw).strip()

    project = datapackage.get("project")
    project = project if isinstance(project, dict) else {}
    contributors = datapackage.get("contributors")
    contributors = contributors if isinstance(contributors, list) else []
    contact = next(
        (
            item
            for item in contributors
            if isinstance(item, dict) and item.get("role") == "contact"
        ),
        next((item for item in contributors if isinstance(item, dict)), {}),
    )
    title = value("title", project.get("title", "")) or "(título del proyecto)"
    project_id = value("id", "") or "(identificador no disponible)"
    description = value("description", "") or "(descripción no disponible)"
    organization = str(contact.get("organization") or title).strip()
    contact_name = str(contact.get("title") or "").strip()
    if not contact_name:
        contact_name = " ".join(
            str(contact.get(part) or "").strip()
            for part in ("firstName", "lastName")
        ).strip()
    contact_email = str(contact.get("email") or "").strip()
    processed_at = value("created", "")
    if not processed_at:
        processed_at = datetime.fromtimestamp(datapackage_path.stat().st_mtime).astimezone().strftime(
            "%Y-%m-%d %H:%M:%S %Z"
        )
    temporal = datapackage.get("temporal")
    temporal = temporal if isinstance(temporal, dict) else {}
    start_date = str(temporal.get("start") or "No indicada")
    end_date = str(temporal.get("end") or "No indicada")
    resource_names = [
        Path(str(resource.get("path"))).name
        for resource in datapackage.get("resources", [])
        if isinstance(resource, dict) and resource.get("path")
    ]
    package_name = f"{work_dir.name}.zip" if work_dir else "paquete Camtrap-DP generado"
    resource_list = "\n".join(f"• {item}" for item in resource_names)
    subject = f"Solicitud de publicación Camtrap-DP – {title}"

    return (
        "Para: sib@humboldt.org.co\n\n"
        f"Asunto: {subject}\n\n"
        "Apreciado equipo del SiB Colombia:\n\n"
        "Por medio de la presente solicito la revisión del conjunto de datos de cámaras "
        "trampa descrito a continuación, con el propósito de continuar su proceso de "
        "publicación:\n\n"
        f"• Proyecto: {title}\n"
        f"• Identificador de Wildlife Insights: {project_id}\n"
        f"• Organización responsable: {organization}\n"
        f"• Descripción: {description}\n"
        f"• Cobertura temporal: {start_date} a {end_date}\n"
        f"• Fecha y hora de generación del paquete: {processed_at}\n"
        "• Estándar de salida: Camtrap Data Package 1.0.2\n"
        "• Validación estructural: aprobada con Frictionless por WI2CamtrapDP 1.1.0\n\n"
        f"Adjunto el archivo «{package_name}», que contiene:\n"
        f"{resource_list}\n"
        "• datapackage.json\n\n"
        "Agradezco la revisión del paquete y quedo atento(a) a las observaciones o ajustes "
        "que sean necesarios para avanzar con la publicación.\n\n"
        "Cordial saludo,\n"
        f"{contact_name or '(nombre de la persona responsable)'}\n"
        f"{organization}\n"
        f"{('Correo: ' + contact_email) if contact_email else ''}\n"
    )



def main():
    if sys.platform == "win32":
        from ctypes import windll

        windll.shell32.SetCurrentProcessExplicitAppUserModelID(
            "InstitutoHumboldt.CamTrapFlow.WI2CamtrapDP"
        )
    """Configura la aplicación Qt y conecta los controles con la conversión."""
    # Escalado de Qt
    os.environ["QT_AUTO_SCREEN_SCALE_FACTOR"] = "1"
    os.environ["QT_ENABLE_HIGHDPI_SCALING"]   = "1"
    QtWidgets.QApplication.setAttribute(QtCore.Qt.AA_EnableHighDpiScaling, True)
    QtWidgets.QApplication.setAttribute(QtCore.Qt.AA_UseHighDpiPixmaps, True)
    # Oculta el botón «?» de los diálogos: la aplicación no ofrece ayuda contextual.
    QtWidgets.QApplication.setAttribute(QtCore.Qt.AA_DisableWindowContextHelpButton, True)

    app = QtWidgets.QApplication(sys.argv)
    app.setApplicationName("WI2CamtrapDP")
    app.setStyle("Fusion")
    app.setStyleSheet("""
        QWidget {
            color: #183247;
            font-size: 10pt;
        }
        QWidget#CamtrapDPTab, QMainWindow { background: #f4f7f8; }
        QFrame#headerCard, QFrame#statusCard {
            background: #ffffff;
            border: 1px solid #d7e1e5;
            border-radius: 10px;
        }
        QLabel#appTitle { color: #17324d; font-size: 19pt; font-weight: 700; }
        QLabel#appSubtitle { color: #536b7a; font-size: 10pt; }
        QLabel#versionBadge {
            color: white; background: #155f75; border-radius: 11px;
            padding: 6px 10px; font-weight: 700;
        }
        QLabel#workflowBar {
            color: #24485e; background: #eaf3f6; border: 1px solid #cfe0e6;
            border-radius: 6px; padding: 7px 12px;
        }
        QLabel#statusTitle { color: #17324d; font-weight: 700; font-size: 11pt; }
        QLabel#statusDetail { color: #536b7a; }
        QGroupBox {
            background: #ffffff; border: 1px solid #d7e1e5;
            border-radius: 8px; margin-top: 12px; padding-top: 8px;
            font-weight: 650;
        }
        QGroupBox::title {
            subcontrol-origin: margin; left: 12px; padding: 0 5px;
            color: #17324d;
        }
        QLineEdit, QComboBox, QPlainTextEdit, QTextEdit, QTableWidget {
            background: #ffffff; border: 1px solid #c8d5da; border-radius: 5px;
            padding: 5px; selection-background-color: #267c95;
        }
        QLineEdit:focus, QComboBox:focus { border: 2px solid #267c95; }
        QPushButton {
            min-height: 30px; padding: 3px 12px; border-radius: 5px;
            border: 1px solid #b9c9cf; background: #f7f9fa; font-weight: 600;
        }
        QPushButton:hover:enabled { background: #eaf3f6; border-color: #6d9eae; }
        QPushButton:disabled { color: #92a1a8; background: #eef1f2; }
        QPushButton[role="primary"] {
            color: white; background: #176b80; border-color: #176b80;
        }
        QPushButton[role="primary"]:hover:enabled { background: #12586a; }
        QPushButton[role="danger"] { color: #a33b32; background: #fff7f5; border-color: #d8aaa5; }
        /* Los selectores por rol tienen prioridad sobre :disabled genérico; se repite
           aquí para que los botones principal y de cancelar desactivados se vean grises. */
        QPushButton[role="primary"]:disabled, QPushButton[role="danger"]:disabled {
            color: #92a1a8; background: #eef1f2; border-color: #d7e1e5;
        }
        QProgressBar {
            min-height: 20px; border: 1px solid #c8d5da; border-radius: 5px;
            background: #eef2f3; text-align: center; font-weight: 600;
        }
        QProgressBar::chunk { background: #267c95; border-radius: 4px; }
        QHeaderView::section {
            background: #eaf0f2; color: #24485e; border: none;
            border-right: 1px solid #d7e1e5; padding: 6px; font-weight: 700;
        }
        QTableWidget { gridline-color: #e5ecef; alternate-background-color: #f7fafb; }
    """)

    # Interfaz y recursos
    icon_ico = resource_path("assets", "app_icon.ico")
    app_icon = QIcon(str(icon_ico))
    
    # Cargar diseño de interfaz desde archivo .ui
    ui_file = resource_path("ui", "camtrapdp.ui")
    w = uic.loadUi(str(ui_file))
    w.setWindowTitle("WI2CamtrapDP")
    
    # Aplicar icono a ventana y aplicación
    if not app_icon.isNull():
        app.setWindowIcon(app_icon)
        w.setWindowIcon(app_icon)

    # Aprovecha el área disponible sin introducir barras de desplazamiento externas.
    screen = w.screen() or app.primaryScreen()
    geo = screen.availableGeometry()
    target_width = min(1280, max(1000, int(geo.width() * 0.90)))
    target_height = min(960, max(720, int(geo.height() * 0.94)))
    w.resize(target_width, target_height)
    w.setMinimumSize(min(1000, geo.width()), min(720, geo.height()))

    # Encabezado principal de la suite
    central = w.centralWidget() if hasattr(w, "centralWidget") else w
    root_layout = central.layout()
    header = QFrame(); header.setObjectName("headerCard")
    header.setMaximumHeight(86)
    hv = QHBoxLayout(header); hv.setContentsMargins(16, 11, 16, 11); hv.setSpacing(12)
    header_icon = AspectLabel(fit="both"); header_icon.setFixedSize(48, 48)
    if not app_icon.isNull():
        header_icon.setPixmap(app_icon.pixmap(48, 48))
    hv.addWidget(header_icon)
    title_column = QVBoxLayout(); title_column.setSpacing(1)
    app_title = QLabel("WI2CamtrapDP"); app_title.setObjectName("appTitle")
    app_subtitle = QLabel("Exportaciones de Wildlife Insights → paquetes Camtrap-DP listos para revisión y publicación")
    app_subtitle.setObjectName("appSubtitle"); app_subtitle.setWordWrap(True)
    title_column.addWidget(app_title); title_column.addWidget(app_subtitle)
    hv.addLayout(title_column, 1)
    version_badge = QLabel("v1.1.0"); version_badge.setObjectName("versionBadge")
    version_badge.setAlignment(Qt.AlignCenter)
    hv.addWidget(version_badge, 0, Qt.AlignVCenter)
    if root_layout is not None:
        root_layout.insertWidget(0, header)

    workflow = QLabel(
        "1  Seleccione el proyecto     ›     2  Inicie la conversión     ›     "
        "3  Revise y comparta los resultados"
    )
    workflow.setObjectName("workflowBar"); workflow.setAlignment(Qt.AlignCenter)
    workflow.setMaximumHeight(42)
    if root_layout is not None:
        root_layout.insertWidget(1, workflow)

    # Guía rápida
    guide_box = QGroupBox("Guía rápida")
    guide_box.setMaximumHeight(82)
    gv = QVBoxLayout(guide_box)
    gv.setContentsMargins(10, 6, 10, 10)
    
    guide_html = (
        "Seleccione el ZIP exportado desde un <b>único proyecto</b> de Wildlife Insights, "
        "confirme la zona horaria y pulse <b>Iniciar conversión</b>. La herramienta valida, "
        "empaqueta y guarda los resultados junto al ZIP de entrada, en "
        "<code>WI2CamtrapDP_[proyecto]_[fecha-hora]</code>."
    )
    guide_label = QLabel(guide_html); guide_label.setWordWrap(True); gv.addWidget(guide_label)

    if root_layout is not None:
        root_layout.insertWidget(2, guide_box)

    # Sin altura máxima: con nombres de ZIP largos el detalle ocupa dos líneas y debe verse completo.
    status_card = QFrame(); status_card.setObjectName("statusCard")
    status_card.setStyleSheet("QFrame#statusCard { border-left: 4px solid #78909c; }")
    status_layout = QVBoxLayout(status_card); status_layout.setContentsMargins(14, 8, 14, 8); status_layout.setSpacing(1)
    status_title = QLabel("Listo para comenzar"); status_title.setObjectName("statusTitle")
    status_detail = QLabel("Seleccione una exportación ZIP de un proyecto de Wildlife Insights.")
    status_detail.setObjectName("statusDetail"); status_detail.setWordWrap(True)
    status_layout.addWidget(status_title); status_layout.addWidget(status_detail)
    if root_layout is not None:
        root_layout.insertWidget(3, status_card)

    # Seguimiento de la conversión
    gl = getattr(w, "groupLog", None)
    if gl and hasattr(w, "logConsole"):
        gl.setTitle("📋 Seguimiento de la conversión")
        w.logTable = CopyableLogTable(0, 3)
        w.logTable.setObjectName("logTable")
        w.logTable.setHorizontalHeaderLabels(["Hora", "Estado", "Actividad"])
        w.logTable.setColumnWidth(0, 86)
        w.logTable.setColumnWidth(1, 120)
        w.logTable.horizontalHeader().setStretchLastSection(True)
        w.logTable.verticalHeader().setVisible(False)
        w.logTable.setEditTriggers(QTableWidget.NoEditTriggers)
        w.logTable.setSelectionBehavior(QTableWidget.SelectItems)
        w.logTable.setSelectionMode(QTableWidget.ExtendedSelection)
        w.logTable.setAlternatingRowColors(True)
        w.logTable.setWordWrap(True)
        # Altura mínima para ~5 mensajes; el panel crece con el espacio libre de la ventana
        # (stretch del grupo de seguimiento) para mostrar más mensajes sin desplazarse.
        w.logTable.setMinimumHeight(155)
        w.logTable.setAccessibleName("Seguimiento de la conversión")
        gl.layout().removeWidget(w.logConsole)
        w.logConsole.deleteLater()
        gl.layout().addWidget(w.logTable)
        w.btnCopyLog = QPushButton("Copiar seguimiento", gl)
        w.btnCopyLog.setObjectName("btnCopyLog")
        w.btnCopyLog.setToolTip("Copiar todos los mensajes de seguimiento al portapapeles")
        w.btnCopyLog.clicked.connect(lambda: w.logTable.copy_selection(all_rows=True))
        gl.layout().addWidget(w.btnCopyLog, 0, Qt.AlignRight)

    # Cita sugerida
    footer = QFrame()
    fb = QHBoxLayout(footer)
    fb.setContentsMargins(0, 6, 0, 0)
    
    # Logo del Instituto Humboldt
    logo_lbl = AspectLabel(fit="height")
    logo_lbl.setFixedHeight(88)
    logo_path = resource_path("assets", "logo_humboldt.png")
    if logo_path.exists():
        pm = QPixmap(str(logo_path))
        if not pm.isNull():
            logo_lbl.setPixmap(pm)
    
    fb.addWidget(logo_lbl, 0, Qt.AlignLeft | Qt.AlignVCenter)
    fb.addSpacing(8)
    
    # Texto de citación
    full_citation = (
        "Acevedo, C. C., & Diaz-Pulido, A. (2026). WI2CamtrapDP: conversión de datos "
        "al estándar abierto impulsado por Biodiversity Information Standards (TDWG) "
        "para el intercambio y archivo justo (FAIR) de datos de cámaras trampa Camera "
        "Trap Data Package (Camtrap DP) para proyectos de Wildlife Insights. [Segundo "
        "módulo del aplicativo CamTrapFlow]. En: Acevedo, C. C., & Diaz-Pulido, A. "
        "(2026). CamTrapFlow (CTF) Herramienta de trabajo de escritorio, abierto y "
        "reproducible, para procesar y analizar datos de biodiversidad obtenidos por "
        "fototrampeo (v1.1.0) [Software]. Red OTUS, Instituto de Investigación de "
        "Recursos Biológicos Alexander von Humboldt."
    )
    citation_html = full_citation.replace(
        "WI2CamtrapDP: conversión de datos al estándar abierto impulsado por Biodiversity "
        "Information Standards (TDWG) para el intercambio y archivo justo (FAIR) de datos "
        "de cámaras trampa Camera Trap Data Package (Camtrap DP) para proyectos de "
        "Wildlife Insights.",
        "<i>WI2CamtrapDP: conversión de datos al estándar abierto impulsado por Biodiversity "
        "Information Standards (TDWG) para el intercambio y archivo justo (FAIR) de datos "
        "de cámaras trampa <b>Camera Trap Data Package</b> (Camtrap DP) para proyectos de "
        "Wildlife Insights</i>.",
    )
    footer_txt = QLabel(f"<b>Cita sugerida:</b> {citation_html}")
    footer_txt.setObjectName("footerText")
    footer_txt.setToolTip(full_citation)
    footer_txt.setStyleSheet("color:#666; font-size:11px;")
    footer_txt.setWordWrap(True)
    footer_txt.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
    footer_txt.setSizePolicy(QtWidgets.QSizePolicy.Expanding, QtWidgets.QSizePolicy.Preferred)
    fb.addWidget(footer_txt)

    copy_citation_btn = QPushButton("Copiar cita")
    copy_citation_btn.setObjectName("citationButton")
    copy_citation_btn.setToolTip("Copiar la cita sugerida al portapapeles")
    copy_citation_btn.setAccessibleName("Copiar cita sugerida")

    def copy_citation():
        QtWidgets.QApplication.clipboard().setText(full_citation)
        copy_citation_btn.setText("Cita copiada")
        QtCore.QTimer.singleShot(1800, lambda: copy_citation_btn.setText("Copiar cita"))

    copy_citation_btn.clicked.connect(copy_citation)
    copy_citation_btn.setStyleSheet(
        "QPushButton { color:#164E63; background:transparent; border:1px solid #8FB5C1; "
        "border-radius:5px; padding:5px 9px; font-size:11px; } "
        "QPushButton:hover { background:#E8F3F6; }"
    )
    fb.addWidget(copy_citation_btn, 0, Qt.AlignVCenter)
    fb.addSpacing(8)
    fb.setStretchFactor(logo_lbl, 0)
    fb.setStretch(fb.indexOf(footer_txt), 1)
    # Sin altura máxima: con escalas de 150 % la cita ocupa más líneas y debe verse completa.
    if root_layout is not None: root_layout.addWidget(footer)

    # Zonas horarias
    if hasattr(w, "cbTimezone"):
        w.cbTimezone.clear()
        for txt, tzid in _tz_items_with_gmt(sorted(pytz.all_timezones)):
            w.cbTimezone.addItem(txt, tzid)
        idx = max(0, w.cbTimezone.findData("America/Bogota"))
        w.cbTimezone.setCurrentIndex(idx)
        w._timezone_wheel_filter = ClosedComboWheelFilter(w.cbTimezone)
        w.cbTimezone._wheel_filter = w._timezone_wheel_filter
        w.cbTimezone.installEventFilter(w._timezone_wheel_filter)

    # Salida fija a carpeta del ZIP
    if hasattr(w, "leOut"):
        w.leOut.setReadOnly(True)
        w.leOut.setPlaceholderText("Se usará la misma carpeta del ZIP")
        w.leOut.clear()

    if hasattr(w, "groupInput"): w.groupInput.setTitle("Preparar conversión")
    if hasattr(w, "groupRun"): w.groupRun.setTitle("Procesamiento")
    if hasattr(w, "groupResults"): w.groupResults.setTitle("Archivos generados")
    if hasattr(w, "lblInputZip"): w.lblInputZip.setText("Proyecto de Wildlife Insights:")
    if hasattr(w, "btnZip"):
        w.btnZip.setText("Seleccionar archivo ZIP…")
        w.btnZip.setToolTip("Seleccione el ZIP exportado desde un único proyecto de Wildlife Insights.")
    if hasattr(w, "btnProcess"):
        w.btnProcess.setText("Iniciar conversión")
        w.btnProcess.setProperty("role", "primary")
        w.btnProcess.setEnabled(False)
    if hasattr(w, "btnClear"): w.btnClear.setText("Preparar nueva conversión")
    if hasattr(w, "groupInput"): w.groupInput.setMaximumHeight(150)
    if hasattr(w, "groupRun"): w.groupRun.setMaximumHeight(125)

    # Acciones sobre los resultados
    # Deshabilitar botón de limpiar inicialmente
    if hasattr(w, "btnClear"):
        w.btnClear.setEnabled(False)
    
    # Las acciones de resultados aparecen cuando existe una salida válida.
    for bn in ["btnOpenOut", "btnOpenDatapackage"]:
        if hasattr(w, bn):
            getattr(w, bn).setEnabled(False)
            getattr(w, bn).setVisible(True)
    if hasattr(w, "btnOpenOut"): w.btnOpenOut.setText("Abrir carpeta de resultados")
    if hasattr(w, "btnOpenDatapackage"): w.btnOpenDatapackage.setText("Abrir metadatos (datapackage.json)")
    if hasattr(w, "groupResults"): w.groupResults.setVisible(False)

    for label_name in ("lblDeploymentsPath", "lblMediaPath", "lblObservationsPath",
                       "lblDatapackagePath", "lblZipPath"):
        if hasattr(w, label_name):
            label = getattr(w, label_name)
            label.setTextInteractionFlags(Qt.TextSelectableByMouse)
            label.setWordWrap(False)
            label.setSizePolicy(QtWidgets.QSizePolicy.Ignored, QtWidgets.QSizePolicy.Preferred)

    # Controles de ejecución
    if hasattr(w, "groupRun") and w.groupRun.layout():
        run_grid = w.groupRun.layout()

        if not hasattr(w, "btnCancel"):
            w.btnCancel = QPushButton("Cancelar conversión", w.groupRun)
            w.btnCancel.setObjectName("btnCancel")
        w.btnCancel.setEnabled(False)
        w.btnCancel.setProperty("role", "danger")
        
        if hasattr(w, "btnProcess"):
            run_grid.addWidget(w.btnProcess, 0, 0, 1, 1)
        run_grid.addWidget(w.btnCancel, 0, 1, 1, 1)
        if hasattr(w, "btnClear"):
            run_grid.addWidget(w.btnClear, 0, 2, 1, 1)

        for c in range(3):
            run_grid.setColumnStretch(c, 1)
        run_grid.setHorizontalSpacing(12)
        run_grid.setContentsMargins(8, 8, 8, 8)
        if hasattr(w, "progressBar"):
            run_grid.addWidget(w.progressBar, 1, 0, 1, 3)
            w.progressBar.setSizePolicy(QtWidgets.QSizePolicy.Expanding, QtWidgets.QSizePolicy.Fixed)

    # La plantilla pertenece a las acciones del paquete ya generado.
    if hasattr(w, "groupResults") and w.groupResults.layout():
        results_grid = w.groupResults.layout()
        for row, label_name in enumerate((
            "lblDeploymentsPath",
            "lblMediaPath",
            "lblObservationsPath",
            "lblDatapackagePath",
            "lblZipPath",
        )):
            if hasattr(w, label_name):
                results_grid.addWidget(getattr(w, label_name), row, 1, 1, 2)
        if hasattr(w, "lblValidateResult"):
            results_grid.addWidget(w.lblValidateResult, 6, 1, 1, 2)
        w.btnEmailTemplate = QPushButton("Preparar correo de publicación", w.groupResults)
        w.btnEmailTemplate.setObjectName("btnEmailTemplate")
        w.btnEmailTemplate.setProperty("role", "primary")
        w.btnEmailTemplate.setEnabled(False)
        results_grid.addWidget(w.btnEmailTemplate, 7, 2, 1, 1)
        for column in range(3):
            results_grid.setColumnStretch(column, 1)

    # Orden de lectura: preparación, ejecución, seguimiento y resultados.
    if root_layout is not None and hasattr(w, "groupRun"):
        for section in (getattr(w, "groupLog", None), getattr(w, "groupResults", None)):
            if section is not None:
                root_layout.removeWidget(section)
        insertion_index = root_layout.indexOf(w.groupRun) + 1
        if hasattr(w, "groupLog"):
            root_layout.insertWidget(insertion_index, w.groupLog, 1)
            insertion_index += 1
        if hasattr(w, "groupResults"):
            root_layout.insertWidget(insertion_index, w.groupResults)

    # Estado del hilo de conversión y sus resultados
    w._thread = None              # QThread para procesamiento asíncrono
    w._worker = None              # Worker que ejecuta el pipeline
    w._last_work_dir = ""         # Último directorio de salida generado
    w._last_validation = ""       # Estado de validación: "OK" | "Con errores" | ""
    w._last_log_message = ""      # Evita duplicados consecutivos del procesador

    # Seguimiento y estado visual
    def append_log(level: str, message: str):
        """Agrega un evento claro y no redundante al seguimiento visual."""
        message = str(message).strip()
        for prefix in ("[INFO]", "[WARN]", "[WARNING]", "[ERROR]", "[OK]"):
            if message.upper().startswith(prefix):
                message = message[len(prefix):].strip()
                break
        message = message.lstrip("→✅⚠️❌🔄 ").strip()

        replacements = {
            "Iniciando procesamiento…": "Conversión iniciada. Preparando los datos del proyecto.",
            "Iniciando procesamiento...": "Conversión iniciada. Preparando los datos del proyecto.",
            "Proceso completado.": "Conversión finalizada correctamente.",
            "Datapackage válido (Frictionless).": (
                "Validación Frictionless aprobada: la estructura del paquete es válida."
            ),
            "Coberturas espacial, temporal y taxonómica verificadas.": (
                "Coberturas espacial, temporal y taxonómica verificadas."
            ),
        }
        message = replacements.get(message, message)
        if message.startswith("Escrito:"):
            generated_path = Path(message.partition(":")[2].strip())
            message = f"Archivo generado: {generated_path.name}."
        elif message.startswith("ZIP final:"):
            generated_path = Path(message.partition(":")[2].strip())
            message = f"Paquete ZIP final generado: {generated_path.name}."

        if not message or message == w._last_log_message:
            return
        w._last_log_message = message
        ts = _now()
        emoji = _emoji_for(level)
        level_labels = {
            "ERROR": "Error",
            "WARN": "Atención",
            "OK": "Completado",
            "INFO": "Información",
        }
        level_colors = {
            "ERROR": QColor("#b42318"),
            "WARN": QColor("#9a6700"),
            "OK": QColor("#067647"),
            "INFO": QColor("#175cd3"),
        }

        if hasattr(w, "logTable"):
            row = w.logTable.rowCount(); w.logTable.insertRow(row)
            values = [ts, f"{emoji} {level_labels.get(level, 'Información')}", message]
            for col, val in enumerate(values):
                it = QTableWidgetItem(val)
                if col == 1:
                    it.setForeground(level_colors.get(level, level_colors["INFO"]))
                    font = it.font(); font.setBold(True); it.setFont(font)
                it.setToolTip(val); w.logTable.setItem(row, col, it)
            w.logTable.resizeRowToContents(row)
            w.logTable.setRowHeight(row, max(30, min(62, w.logTable.rowHeight(row))))
            w.logTable.scrollToBottom()

    def set_status(kind: str, title: str, detail: str):
        """Actualiza la tarjeta de estado principal con semántica visual consistente."""
        colors = {
            "idle": "#78909c",
            "ready": "#267c95",
            "running": "#267c95",
            "success": "#2f855a",
            "warning": "#b7791f",
            "error": "#c0392b",
        }
        status_title.setText(title)
        status_detail.setText(detail)
        color = colors.get(kind, colors["idle"])
        status_card.setStyleSheet(
            f"QFrame#statusCard {{ background: #ffffff; border: 1px solid #d7e1e5; "
            f"border-left: 4px solid {color}; border-radius: 10px; }}"
        )

    def set_busy(busy: bool):
        if hasattr(w, "progressBar"): w.progressBar.setRange(0, 0 if busy else 100)

    def set_progress_bar_error_state():
        """Configura la barra de progreso en estado de error (roja, 100%)."""
        if hasattr(w, "progressBar"):
            w.progressBar.setValue(100)
            w.progressBar.setRange(0, 100)
            w.progressBar.setStyleSheet("""
                QProgressBar {
                    border: 2px solid #c0392b;
                    border-radius: 5px;
                    text-align: center;
                    background-color: #fadbd8;
                }
                QProgressBar::chunk {
                    background-color: #e74c3c;
                    width: 1px;
                }
            """)

    def set_progress_bar_success_state():
        """Configura la barra de progreso en estado exitoso (verde, 100%)."""
        if hasattr(w, "progressBar"):
            w.progressBar.setValue(100)
            w.progressBar.setRange(0, 100)
            w.progressBar.setStyleSheet("""
                QProgressBar {
                    border: 2px solid #27ae60;
                    border-radius: 5px;
                    text-align: center;
                    background-color: #d5f4e6;
                }
                QProgressBar::chunk {
                    background-color: #2ecc71;
                    width: 1px;
                }
            """)

    def reset_progress_bar_style():
        """Restaura el estilo por defecto de la barra de progreso."""
        if hasattr(w, "progressBar"):
            w.progressBar.setStyleSheet("")

    def enable_result_buttons(enabled: bool, has_dp: bool, out_dir: Path | None):
        if hasattr(w, "btnOpenOut"):        w.btnOpenOut.setEnabled(bool(enabled and out_dir and out_dir.exists()))
        if hasattr(w, "btnOpenDatapackage"): w.btnOpenDatapackage.setEnabled(enabled and has_dp)

    def update_email_button_state(work_dir: Path | None = None):
        """Habilita el botón si existe datapackage.json (desde label, work_dir o _last_work_dir)."""
        has_dp = False
        if hasattr(w, "lblDatapackagePath"):
            ptxt = (w.lblDatapackagePath.text() or "").strip()
            if ptxt and Path(ptxt).exists():
                has_dp = True
        if not has_dp and work_dir:
            cand = Path(work_dir) / "output" / "datapackage.json"
            has_dp = cand.exists()
        if not has_dp and getattr(w, "_last_work_dir", ""):
            cand = Path(w._last_work_dir) / "output" / "datapackage.json"
            has_dp = cand.exists()
        if hasattr(w, "btnEmailTemplate"):
            w.btnEmailTemplate.setEnabled(bool(has_dp))

    # Acciones de la interfaz
    documents = QStandardPaths.writableLocation(QStandardPaths.DocumentsLocation)
    zip_directory = Path(documents) if documents and Path(documents).is_dir() else Path.home()

    def choose_zip():
        nonlocal zip_directory
        path, _ = QFileDialog.getOpenFileName(
            w, "Seleccionar ZIP exportado de Wildlife Insights",
            str(zip_directory if zip_directory.is_dir() else Path.home()), "Archivos ZIP (*.zip)"
        )
        if path:
            zip_directory = Path(path).parent
            try:
                images_files = _detect_initiative_zip(Path(path))
            except Exception as exc:
                message = f"No fue posible inspeccionar el archivo seleccionado:\n{exc}"
                QMessageBox.warning(w, "ZIP no válido", message)
                set_status("error", "No se pudo leer el ZIP", "Seleccione una exportación válida de Wildlife Insights.")
                return
            if images_files != 1:
                if images_files > 1:
                    message = (
                        f"El ZIP contiene {images_files} archivos 'images_*.csv' y corresponde a una "
                        "iniciativa. Seleccione la exportación de un único proyecto de Wildlife Insights."
                    )
                    title = "Se requiere una exportación de proyecto"
                else:
                    message = (
                        "El ZIP no contiene un archivo 'images_*.csv'. Seleccione una exportación "
                        "válida de un proyecto de Wildlife Insights."
                    )
                    title = "El ZIP no corresponde a un proyecto válido"
                QMessageBox.warning(w, title, message)
                append_log("WARN", message)
                set_status("warning", "Entrada no compatible", message)
                return
            normalized_path = str(Path(path).resolve())
            w.leZip.setText(normalized_path)
            out_dir = str(Path(normalized_path).parent)
            if hasattr(w, "leOut"): w.leOut.setText(out_dir)
            append_log("INFO", f"Proyecto seleccionado: {Path(normalized_path).name}.")
            if hasattr(w, "btnProcess"): w.btnProcess.setEnabled(True)
            if hasattr(w, "groupResults"): w.groupResults.setVisible(False)
            set_status(
                "ready",
                "Proyecto listo para procesar",
                f"Archivo seleccionado: {Path(path).name}. Puede iniciar la conversión.",
            )
            enable_result_buttons(False, False, None)
            update_email_button_state(None)

    def _set_path_label(lbl_name: str, path_obj):
        """Muestra una ruta de salida o deja vacía su etiqueta."""
        if hasattr(w, lbl_name):
            txt = ""
            if path_obj is not None:
                try:
                    txt = str(Path(path_obj).resolve())
                except Exception:
                    txt = ""
            label = getattr(w, lbl_name)
            label.setText(txt)
            label.setToolTip(txt)

    def _open_email_template_dialog(parent):
        """Diálogo de plantilla de correo (rellena desde datapackage.json)."""
        dp_path = ""
        
        # Prioriza la ruta que devolvió la conversión.
        if hasattr(parent, "lblDatapackagePath") and parent.lblDatapackagePath.text().strip():
            dp_path = parent.lblDatapackagePath.text().strip()
        
        if not dp_path and getattr(parent, "_last_work_dir", ""):
            cand = Path(parent._last_work_dir) / "output" / "datapackage.json"
            if cand.exists(): 
                dp_path = str(cand)
        
        # Como respaldo, busca el resultado más reciente junto al ZIP.
        if not dp_path:
            if hasattr(parent, "leOut") and parent.leOut.text().strip():
                out_dir = Path(parent.leOut.text().strip())
                potential_dirs = list(out_dir.glob("WI2CamtrapDP_*"))
                if potential_dirs:
                    latest_dir = max(potential_dirs, key=lambda x: x.stat().st_mtime)
                    cand = latest_dir / "output" / "datapackage.json"
                    if cand.exists():
                        dp_path = str(cand)
        
        if not dp_path or not Path(dp_path).exists():
            error_msg = f"No se encontró el archivo datapackage.json."
            if dp_path:
                error_msg += f"\nRuta buscada: {dp_path}"
            if getattr(parent, "_last_work_dir", ""):
                error_msg += f"\nDirectorio de trabajo: {parent._last_work_dir}"
            QMessageBox.information(parent, "No disponible", error_msg)
            return
            
        try:
            with open(dp_path, "r", encoding="utf-8") as f:
                dp = json.load(f)
        except Exception as e:
            QMessageBox.warning(parent, "Error", f"No se pudo leer datapackage.json:\n{e}")
            return

        work_dir = Path(parent._last_work_dir) if getattr(parent, "_last_work_dir", "") else None
        cuerpo = _build_publication_email(dp, Path(dp_path), work_dir)

        dlg = QDialog(parent); dlg.setWindowTitle("Correo para solicitar publicación al SiB Colombia"); dlg.setModal(True)
        dlg.setWindowFlags(dlg.windowFlags() & ~Qt.WindowContextHelpButtonHint)  # sin botón «?»
        lay = QVBoxLayout(dlg); lay.addWidget(QLabel("<b>Plantilla de correo para revisión y publicación:</b>"))
        txt = QTextEdit(dlg); txt.setReadOnly(True); txt.setPlainText(cuerpo); txt.setMinimumSize(560, 260); lay.addWidget(txt)
        btns = QDialogButtonBox(dlg); btnCopiar = btns.addButton("Copiar al portapapeles", QDialogButtonBox.ActionRole)
        btnCerrar = btns.addButton(QDialogButtonBox.Close); btnCerrar.setText("Cerrar"); lay.addWidget(btns)
        btnCopiar.clicked.connect(lambda: (QtWidgets.QApplication.clipboard().setText(txt.toPlainText()),
                                           QMessageBox.information(dlg, "Copiado", "La plantilla se copió al portapapeles.")))
        btnCerrar.clicked.connect(dlg.accept)
        # Tamaño inicial dentro del área visible: en portátiles con escala de 150 %
        # los botones «Copiar» y «Cerrar» deben quedar sobre la barra de tareas.
        area = (parent.screen() or QtWidgets.QApplication.primaryScreen()).availableGeometry()
        dlg.resize(min(820, int(area.width() * 0.9)), min(640, int(area.height() * 0.88)))
        dlg.exec_()

    # Conexiones
    if hasattr(w, "btnZip"): w.btnZip.clicked.connect(choose_zip)
    if hasattr(w, "btnEmailTemplate"): w.btnEmailTemplate.clicked.connect(lambda: _open_email_template_dialog(w))

    def open_result(label_name: str, open_parent: bool = False):
        """Abre un resultado existente o informa claramente si ya no está disponible."""
        text_value = getattr(w, label_name).text().strip() if hasattr(w, label_name) else ""
        path = Path(text_value) if text_value else None
        target = path.parent if path and open_parent else path
        if target is None or not target.exists():
            QMessageBox.information(w, "Resultado no disponible", "El resultado seleccionado no existe en disco.")
            return
        try:
            os.startfile(str(target))
        except OSError as exc:
            QMessageBox.warning(w, "No fue posible abrir el resultado", str(exc))

    if hasattr(w, "btnOpenOut"):
        w.btnOpenOut.clicked.connect(lambda: open_result("lblDatapackagePath", open_parent=True))
    if hasattr(w, "btnOpenDatapackage"):
        w.btnOpenDatapackage.clicked.connect(lambda: open_result("lblDatapackagePath"))

    # Limpiar
    def clear_ui():
        running = False
        if w._thread:
            try: running = w._thread.isRunning()
            except RuntimeError: running = False
        if running:
            QMessageBox.information(
                w,
                "Conversión en curso",
                "Espere a que finalice la conversión antes de preparar una nueva.",
            )
            return
        for name in ["leZip","leOut","lblStatus","lblDeploymentsPath","lblMediaPath",
                     "lblObservationsPath","lblDatapackagePath","lblZipPath","lblValidateResult"]:
            if hasattr(w, name):
                obj = getattr(w, name); (obj.clear() if hasattr(obj,"clear") else obj.setText(""))
        if hasattr(w,"logTable"):   w.logTable.setRowCount(0)
        w._last_log_message = ""
        if hasattr(w,"progressBar"): 
            w.progressBar.setValue(0)
            w.progressBar.setRange(0,100)
            reset_progress_bar_style()
        if hasattr(w,"lblStatus"): 
            w.lblStatus.setStyleSheet("")  # Restaurar estilo por defecto
        if hasattr(w,"btnProcess"): w.btnProcess.setEnabled(bool(getattr(w,"leZip",None) and w.leZip.text().strip()))
        if hasattr(w,"btnClear"):   w.btnClear.setEnabled(False)
        if hasattr(w,"btnCancel"):  w.btnCancel.setEnabled(False)
        if hasattr(w,"groupResults"): w.groupResults.setVisible(False)
        set_status(
            "idle",
            "Listo para comenzar",
            "Seleccione una exportación ZIP de un proyecto de Wildlife Insights.",
        )
        update_email_button_state(None)
        enable_result_buttons(False, False, None)
        w._last_work_dir = ""
        w._last_validation = ""

    if hasattr(w, "btnClear"): w.btnClear.clicked.connect(clear_ui)

    # Procesar
    def on_process():
        zip_txt = w.leZip.text().strip() if hasattr(w, "leZip") else ""
        if not zip_txt or not Path(zip_txt).exists():
            QMessageBox.warning(
                w,
                "Archivo no seleccionado",
                "Seleccione un archivo ZIP válido exportado desde Wildlife Insights.",
            )
            return
        try: images_files = _detect_initiative_zip(Path(zip_txt))
        except Exception as e:
            QMessageBox.warning(
                w,
                "Archivo ZIP no válido",
                f"No fue posible revisar el contenido del archivo ZIP:\n{e}",
            )
            return
        if images_files > 1:
            msg = (
                f"El ZIP contiene {images_files} archivos 'images_*.csv', por lo que corresponde "
                "a una exportación de iniciativa de Wildlife Insights. WI2CamtrapDP procesa "
                "únicamente exportaciones de un solo proyecto. Seleccione un ZIP válido de proyecto."
            )
            append_log("WARN", msg)
            QMessageBox.warning(w, "Se requiere una exportación de proyecto", msg)
            if hasattr(w,"lblStatus"): w.lblStatus.setText("Entrada no compatible")
            set_status("warning", "El ZIP corresponde a una iniciativa", msg)
            set_busy(False); enable_result_buttons(False, False, None); update_email_button_state(None); return

        out_dir = str(Path(zip_txt).resolve().parent)
        if hasattr(w, "leOut"): w.leOut.setText(out_dir)

        options = {
            "timezone_hint": (w.cbTimezone.currentData() if hasattr(w, "cbTimezone") else "America/Bogota"),
            "validate": True,
            "make_zip": True,
            "open_folder": True,
            "overwrite": True,
        }

        if hasattr(w, "lblStatus"): 
            w.lblStatus.setText("🔄 Procesando…")
            w.lblStatus.setStyleSheet("")  # Restaurar estilo por defecto
        if hasattr(w, "groupResults"): w.groupResults.setVisible(False)
        set_status(
            "running",
            "Conversión en curso",
            "La herramienta está verificando y transformando los datos del proyecto.",
        )
        reset_progress_bar_style()
        set_busy(True)
        if hasattr(w,"btnProcess"): w.btnProcess.setEnabled(False)
        if hasattr(w,"btnClear"):   w.btnClear.setEnabled(False)
        if hasattr(w,"btnCancel"):  w.btnCancel.setEnabled(True)
        update_email_button_state(None)
        if hasattr(w,"logTable"):   w.logTable.setRowCount(0)
        w._last_log_message = ""
        if hasattr(w, "lblValidateResult"): w.lblValidateResult.setText("")
        append_log("INFO", "Conversión iniciada. Preparando los datos del proyecto.")
        enable_result_buttons(False, False, None)

        th = QThread(); worker = Worker(Path(zip_txt), Path(out_dir), options); worker.moveToThread(th)
        w._thread, w._worker = th, worker
        th.started.connect(worker.run)

        def on_cancel():
            if w._worker is None:
                return
            w._worker.cancel()
            if hasattr(w, "btnCancel"):
                w.btnCancel.setEnabled(False)
                w.btnCancel.setText("Cancelando…")
            if hasattr(w, "lblStatus"):
                w.lblStatus.setText("Cancelando de forma segura…")
            set_status(
                "warning",
                "Cancelando de forma segura",
                "Espere mientras se detiene el proceso y se eliminan los resultados parciales.",
            )
            append_log("INFO", "Solicitud de cancelación recibida; se eliminarán los resultados parciales.")

        try:
            w.btnCancel.clicked.disconnect()
        except TypeError:
            pass
        w.btnCancel.clicked.connect(on_cancel)

        def on_progress(pct: int, msg: str):
            if msg:
                append_log(_level_from_msg(msg), msg)
                low = msg.lower()
                low_norm = low.replace("ó","o").replace("á","a")
                if (("validación:" in low) or ("validacion:" in low_norm)
                        or ("frictionless" in low_norm and "válido" in low)):
                    w._last_validation = "OK" if (" ok" in low or " ok" in low_norm) else "Con errores"
                    if "frictionless" in low_norm and ("válido" in low or "valido" in low_norm):
                        w._last_validation = "Aprobada (Frictionless)"
                    if hasattr(w, "lblValidateResult"):
                        w.lblValidateResult.setText(w._last_validation)

            if hasattr(w,"progressBar") and pct >= 0:
                if w.progressBar.minimum() == 0 and w.progressBar.maximum() == 0: w.progressBar.setRange(0,100)
                w.progressBar.setValue(min(100, pct))

        from typing import Optional

        def _find_best_workdir(base_dir: Path, job_name: str) -> Optional[Path]:
            """Busca la carpeta de resultados más reciente del trabajo, incluidos los sufijos numéricos."""
            patt = f"WI2CamtrapDP_{job_name}"
            cands = []
            try:
                for p in base_dir.glob(patt + "*"):
                    if p.is_dir():
                        cands.append((p.stat().st_mtime, p))
                cands.sort(reverse=True)
                return cands[0][1] if cands else None
            except Exception:
                return None


        def on_finished(ok: bool, work_dir: str, message: str):
            set_busy(False)
            if hasattr(w, "btnCancel"):
                w.btnCancel.setEnabled(False)
                w.btnCancel.setText("Cancelar conversión")

            was_cancelled = "procesamiento cancelado por el usuario" in message.lower()

            if was_cancelled:
                append_log("INFO", message)
                if hasattr(w, "lblStatus"):
                    w.lblStatus.setText("Procesamiento cancelado")
                    w.lblStatus.setStyleSheet("color: #8a5a00; font-weight: bold;")
                if hasattr(w, "progressBar"):
                    w.progressBar.setRange(0, 100)
                    w.progressBar.setStyleSheet("")
                if hasattr(w, "groupResults"):
                    w.groupResults.setVisible(False)
                set_status(
                    "warning",
                    "Procesamiento cancelado",
                    "No se generaron archivos de salida. Seleccione «Preparar nueva conversión» para comenzar de nuevo.",
                )
                for nm in ("lblDeploymentsPath", "lblMediaPath", "lblObservationsPath",
                           "lblDatapackagePath", "lblZipPath"):
                    if hasattr(w, nm):
                        getattr(w, nm).setText("")
                w._last_work_dir = ""
                enable_result_buttons(False, False, None)
                update_email_button_state(None)
                if hasattr(w, "btnProcess"):
                    w.btnProcess.setEnabled(False)
                if hasattr(w, "btnClear"):
                    w.btnClear.setEnabled(True)
                return
            
            if ok:
                append_log("OK", message)
                append_log("INFO", "Los archivos generados están disponibles en la sección final.")
                if hasattr(w, "lblStatus"): 
                    w.lblStatus.setText("✅ Proceso completado con éxito")
                    w.lblStatus.setStyleSheet("")
                set_progress_bar_success_state()
                if hasattr(w, "groupResults"): w.groupResults.setVisible(True)
                set_status(
                    "success",
                    "Conversión completada",
                    "Los archivos Camtrap-DP fueron generados correctamente y están listos para revisión.",
                )
            else:
                taxonomy_error = "no cv result" in message.lower()
                if taxonomy_error:
                    append_log(
                        "ERROR",
                        "Conversión detenida: revise el archivo, las columnas y las filas CSV "
                        "indicadas en los eventos anteriores.",
                    )
                else:
                    append_log("ERROR", message)
                if hasattr(w, "lblStatus"): 
                    w.lblStatus.setText("❌ Conversión detenida — requiere revisión")
                    w.lblStatus.setStyleSheet("color: #c0392b; font-weight: bold;")
                set_progress_bar_error_state()
                if hasattr(w, "groupResults"): w.groupResults.setVisible(False)
                set_status(
                    "error",
                    "No fue posible completar la conversión",
                    (
                        "Se encontraron identificaciones 'No CV Result'. Revise el archivo, "
                        "las columnas y las filas señaladas en el seguimiento."
                        if taxonomy_error else
                        "Revise el seguimiento para identificar el dato que requiere corrección."
                    ),
                )
                append_log(
                    "INFO",
                    "Corrija los datos indicados y seleccione «Preparar nueva conversión» "
                    "antes de intentarlo nuevamente.",
                )

            # Resuelve la carpeta de resultados antes de activar las acciones.
            base_out_dir = Path(w.leOut.text().strip()) if hasattr(w, "leOut") and w.leOut.text().strip() else None
            job_name = Path(zip_txt).stem
            wd = None

            if work_dir and str(work_dir).strip().lower() != "none":
                wd = Path(work_dir)

            # Recupera la carpeta más reciente si no llegó la ruta del procesador.
            if ok and (not wd or not wd.exists()):
                if base_out_dir:
                    best = _find_best_workdir(base_out_dir, job_name)
                    if best and best.exists():
                        wd = best

            if not wd or not wd.exists():
                w._last_work_dir = ""
                for nm in ("lblDeploymentsPath","lblMediaPath","lblObservationsPath","lblDatapackagePath","lblZipPath"):
                    if hasattr(w, nm): getattr(w, nm).setText("")
                enable_result_buttons(False, False, None)
                if hasattr(w, "groupResults"): w.groupResults.setVisible(False)
                update_email_button_state(None)
                if hasattr(w,"btnProcess"): w.btnProcess.setEnabled(True)
                if hasattr(w,"btnClear"):   w.btnClear.setEnabled(True)
                
                # Solo mostrar mensaje genérico si NO es un error de datos conocido
                msg_lower = message.lower()
                is_known_error = any([
                    "no cv result" in msg_lower,
                    "validación fallida" in msg_lower or "validacion fallida" in msg_lower,
                    "validación de taxonomía" in msg_lower or "validacion de taxonomia" in msg_lower,
                    "datos incompletos" in msg_lower,
                    "campo requerido" in msg_lower,
                    "acción requerida" in msg_lower or "accion requerida" in msg_lower,
                    "registros afectados" in msg_lower
                ])
                
                if not is_known_error:
                    append_log("WARN", "⚠️ No se generaron archivos de salida. Revisa los errores anteriores para más detalles.")
                return

            w._last_work_dir = str(wd)

            out = wd / "output"
            zip_name = f"{wd.name}.zip"
            _set_path_label("lblDeploymentsPath",  out / "deployments.csv"   if out else None)
            _set_path_label("lblMediaPath",        out / "media.csv"         if out else None)
            _set_path_label("lblObservationsPath", out / "observations.csv"  if out else None)
            _set_path_label("lblDatapackagePath",  out / "datapackage.json"  if out else None)
            _set_path_label("lblZipPath", wd / zip_name)

            dp_file = out / "datapackage.json"
            has_dp  = dp_file.exists()
            enable_result_buttons(True, has_dp, out)
            update_email_button_state(wd)  # 1ª pasada
            # Comprueba de nuevo los archivos antes de habilitar las acciones.
            QtCore.QTimer.singleShot(150, lambda: update_email_button_state(wd))

            if hasattr(w, "lblValidateResult") and not (w.lblValidateResult.text() or "").strip():
                # Una ejecución exitosa solo llega aquí después de la validación obligatoria.
                w.lblValidateResult.setText("Aprobada (Frictionless)" if has_dp else "")

            if ok and out.exists():
                os.startfile(str(out))
            if hasattr(w,"btnProcess"): w.btnProcess.setEnabled(True)
            if hasattr(w,"btnClear"):   w.btnClear.setEnabled(True)


        worker.progress.connect(on_progress)
        worker.finished.connect(on_finished)
        worker.finished.connect(th.quit)
        worker.finished.connect(worker.deleteLater)
        th.finished.connect(th.deleteLater)
        th.start(); set_busy(True)

    if hasattr(w, "btnProcess"): w.btnProcess.clicked.connect(on_process)

    # Contenedor adaptable: mantiene toda la interfaz accesible con escalado de
    # Windows entre 100 % y 200 %, sin comprimir ni superponer controles.
    responsive_window = QtWidgets.QWidget()
    responsive_window.setWindowTitle(w.windowTitle())
    if not app_icon.isNull():
        responsive_window.setWindowIcon(app_icon)
    responsive_layout = QtWidgets.QVBoxLayout(responsive_window)
    responsive_layout.setContentsMargins(0, 0, 0, 0)
    responsive_scroll = QtWidgets.QScrollArea()
    responsive_scroll.setObjectName("mainScrollArea")
    responsive_scroll.setWidgetResizable(True)
    responsive_scroll.setFrameShape(QtWidgets.QFrame.NoFrame)
    responsive_scroll.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarAsNeeded)
    responsive_scroll.setVerticalScrollBarPolicy(QtCore.Qt.ScrollBarAsNeeded)
    w.setMinimumSize(900, 700)
    responsive_scroll.setWidget(w)
    responsive_layout.addWidget(responsive_scroll)
    responsive_window.setMinimumSize(760, 520)
    responsive_window.showMaximized()
    sys.exit(app.exec_())

if __name__ == "__main__":
    main()
