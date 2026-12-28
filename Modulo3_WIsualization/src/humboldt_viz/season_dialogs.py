# Copyright (c) 2025-2026 Instituto de Investigación de Recursos Biológicos Alexander von Humboldt (Red OTUS).
# SPDX-License-Identifier: GPL-3.0-or-later

"""Edición y selección de temporadas de análisis."""

from PyQt5.QtCore import QDate, Qt
from PyQt5.QtWidgets import (
    QDateEdit, QDialog, QDialogButtonBox, QFormLayout, QGridLayout, QLabel,
    QLineEdit, QListWidget, QListWidgetItem, QPushButton, QVBoxLayout,
)

from .core.seasons import MAX_SEASONS, Season, ordered_seasons, validate_season
from .dialogs import WrappingLabel, fit_dialog_to_screen


def _season_label(season: Season) -> str:
    return f"{season.name}  ·  {season.start:%d/%m/%Y} al {season.end:%d/%m/%Y}"


class SeasonEditorDialog(QDialog):
    """Edita una copia de las temporadas y devuelve los cambios al aplicarlos."""
    def __init__(self, seasons, originals, bounds, deployments, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Crear o editar temporadas")
        self.setWindowFlags(self.windowFlags() & ~Qt.WindowContextHelpButtonHint)
        fit_dialog_to_screen(self, 730, 490)
        self.seasons = list(seasons)
        self._originals = originals
        self._bounds = bounds
        self._deployments = deployments
        self._index = None

        layout = QVBoxLayout(self)
        guide = QLabel(
            f"Periodo operativo disponible: {bounds[0]:%d/%m/%Y} al {bounds[1]:%d/%m/%Y}. "
            "Incluye días con eventos de muestreo activos aunque no haya detecciones. "
            "Las fechas de inicio y fin cuentan como días de la temporada. "
            "Los rangos nuevos o modificados deben quedar separados."
        )
        guide.setWordWrap(True)
        layout.addWidget(guide)
        self.entries = QListWidget()
        self.entries.currentRowChanged.connect(self._load_entry)
        layout.addWidget(self.entries, 1)

        self.actions = QGridLayout()
        self.new_button = QPushButton("Nueva temporada")
        self.new_button.clicked.connect(self._new_entry)
        self.actions.addWidget(self.new_button, 0, 0)
        self.remove_button = QPushButton("Quitar temporada")
        self.remove_button.clicked.connect(self._remove_entry)
        self.actions.addWidget(self.remove_button, 0, 1)
        self.restore_button = QPushButton("Restablecer origen")
        self.restore_button.setToolTip("Recupera las temporadas de la exportación original.")
        self.restore_button.clicked.connect(self._restore)
        self.actions.addWidget(self.restore_button, 1, 0, 1, 3, Qt.AlignLeft)
        self.actions.setColumnStretch(3, 1)
        layout.addLayout(self.actions)

        form = QFormLayout()
        self.name = QLineEdit()
        self.name.setPlaceholderText("Por ejemplo, Primera campaña")
        self.name.setMaxLength(70)
        form.addRow("Nombre de la temporada:", self.name)
        self.start = QDateEdit()
        self.end = QDateEdit()
        for control in (self.start, self.end):
            control.setCalendarPopup(True)
            control.setDisplayFormat("dd/MM/yyyy")
            control.setDateRange(QDate(bounds[0]), QDate(bounds[1]))
        form.addRow("Inicio:", self.start)
        form.addRow("Fin:", self.end)
        layout.addLayout(form)
        self.feedback = WrappingLabel()
        self.feedback.setTextFormat(Qt.PlainText)
        self.feedback.setWordWrap(True)
        layout.addWidget(self.feedback)

        buttons = QDialogButtonBox(QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Cancel).setText("Cancelar")
        save = QPushButton("Guardar temporada")
        save.clicked.connect(self._save_entry)
        layout.addWidget(save, alignment=Qt.AlignLeft)
        apply = buttons.addButton("Aplicar temporadas", QDialogButtonBox.AcceptRole)
        apply.setDefault(True)
        buttons.accepted.connect(self._apply)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self._refresh(0 if self.seasons else -1)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if not hasattr(self, "actions"):
            return
        margins = self.layout().contentsMargins()
        available = event.size().width() - margins.left() - margins.right()
        buttons = (self.new_button, self.remove_button, self.restore_button)
        required = sum(button.sizeHint().width() for button in buttons) + 2 * self.actions.horizontalSpacing()
        if available >= required:
            position = (0, 2, 1, 1)
        else:
            position = (1, 0, 1, 3)
        index = self.actions.indexOf(self.restore_button)
        if self.actions.getItemPosition(index) != position:
            self.actions.removeWidget(self.restore_button)
            self.actions.addWidget(self.restore_button, *position, Qt.AlignLeft)

    def _refresh(self, row=-1):
        self.entries.blockSignals(True)
        self.entries.clear()
        self.entries.addItems([_season_label(season) for season in self.seasons])
        self.entries.setCurrentRow(row)
        self.entries.blockSignals(False)
        self.new_button.setEnabled(len(self.seasons) < MAX_SEASONS)
        self._load_entry(row)

    def _load_entry(self, row):
        self._index = row if row >= 0 else None
        self.remove_button.setEnabled(row >= 0)
        season = self.seasons[row] if row >= 0 else Season("", *self._bounds)
        self.name.setText(season.name)
        self.start.setDate(QDate(season.start))
        self.end.setDate(QDate(season.end))
        self.feedback.setText(
            "Guarde la temporada antes de editar otra. Los cambios se conservan en esta sesión. "
            "Si la lista queda vacía, se usará todo el periodo."
        )
        self.feedback.setStyleSheet("")

    def _new_entry(self):
        self.entries.setCurrentRow(-1)
        self._load_entry(-1)
        self.name.setFocus()

    def _remove_entry(self):
        if self._index is not None:
            del self.seasons[self._index]
            self._refresh()

    def _restore(self):
        self.seasons = list(self._originals)
        self._refresh(0 if self.seasons else -1)

    def _entry(self):
        source = self.seasons[self._index].source_name if self._index is not None else None
        return Season(
            self.name.text().strip(), self.start.date().toPyDate(), self.end.date().toPyDate(), source
        )

    def _save_entry(self):
        season = self._entry()
        try:
            validate_season(season, self.seasons, self._index, self._deployments, self._bounds)
        except ValueError as error:
            self.feedback.setText(str(error))
            self.feedback.setStyleSheet("color: #9B381E;")
            return False
        if self._index is None:
            self.seasons.append(season)
        else:
            self.seasons[self._index] = season
        self.seasons = list(ordered_seasons(self.seasons))
        self._refresh(self.seasons.index(season))
        self.feedback.setText("Temporada guardada en la lista. Pulse «Aplicar temporadas» para usarla.")
        return True

    def _apply(self):
        entry = self._entry()
        previous = self.seasons[self._index] if self._index is not None else Season("", *self._bounds)
        if entry == previous or self._save_entry():
            self.accept()


class SeasonSelectionDialog(QDialog):
    """Permite elegir hasta cinco temporadas para una visualización."""
    def __init__(self, seasons, selected, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Seleccionar temporadas")
        self.setWindowFlags(self.windowFlags() & ~Qt.WindowContextHelpButtonHint)
        fit_dialog_to_screen(self, 610, 440)
        layout = QVBoxLayout(self)
        text = QLabel("Elija entre una y cinco temporadas. Seleccione al menos dos para compararlas.")
        text.setWordWrap(True)
        layout.addWidget(text)
        self.entries = QListWidget()
        for season in seasons:
            item = QListWidgetItem(_season_label(season), self.entries)
            item.setData(Qt.UserRole, season.name)
            item.setCheckState(Qt.Checked if season.name in selected else Qt.Unchecked)
        layout.addWidget(self.entries, 1)
        self.feedback = QLabel()
        layout.addWidget(self.feedback)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        self.apply_button = buttons.button(QDialogButtonBox.Ok)
        self.apply_button.setText("Aplicar selección")
        buttons.button(QDialogButtonBox.Cancel).setText("Cancelar")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        self.entries.itemChanged.connect(self._update_count)
        self._update_count()
        layout.addWidget(buttons)

    def selected_names(self):
        return tuple(
            item.data(Qt.UserRole)
            for row in range(self.entries.count())
            if (item := self.entries.item(row)).checkState() == Qt.Checked
        )

    def _update_count(self):
        count = len(self.selected_names())
        self.feedback.setText(f"{count} seleccionadas de un máximo de {MAX_SEASONS}.")
        self.apply_button.setEnabled(1 <= count <= MAX_SEASONS)
