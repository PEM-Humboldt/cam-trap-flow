# Copyright (c) 2025-2026 Instituto de Investigación de Recursos Biológicos Alexander von Humboldt (Red OTUS).
# SPDX-License-Identifier: GPL-3.0-or-later

"""Gráficas científicas y estilos visuales de WIsualization."""

import colorsys
import logging
import warnings

import numpy as np
import pandas as pd
from scipy.interpolate import PchipInterpolator
import matplotlib.pyplot as plt
import matplotlib.dates as mdates
from matplotlib.colors import LinearSegmentedColormap, Normalize, to_hex, to_rgb
from matplotlib.patches import Patch
from matplotlib.text import Text
from matplotlib.ticker import FuncFormatter, MaxNLocator

from .number_format import format_number, format_percent
from .sampling_completeness import SampleCoverage, estimate_sample_coverage
from .visualization_catalog import VISUALIZATIONS


# Paleta común de CamTrapFlow.
PRIMARY = "#168AAD"
PRIMARY_DARK = "#0B5563"
ACCENT = "#E68A2E"
GRID = "#DCE5E8"
TEXT = "#24333A"
MUTED = "#60727A"
SURFACE = "#F8FAFB"
SERIES_COLORS = (
    "#168AAD", "#E07A3F", "#6A4C93", "#2A9D8F", "#C44536",
    "#577590", "#8A9A5B", "#B56576", "#4D908E", "#F2A541",
)
LOGGER = logging.getLogger(__name__)


def scientific_name_text(name: str) -> str:
    """Formatea un nombre científico para insertarlo dentro de texto de Matplotlib."""
    escapes = str.maketrans({
        " ": r"\ ", "_": r"\_", "{": r"\{", "}": r"\}",
        "$": r"\$", "%": r"\%", "#": r"\#", "^": r"\text{^}", "\\": r"\backslash ",
    })
    return r"$\mathit{" + str(name).translate(escapes) + "}$"


def _stable_color_map(identifiers) -> dict[str, str]:
    """Asigna colores estables y armónicos a una colección de identificadores."""
    identifiers = sorted({str(value) for value in identifiers if pd.notna(value)})
    colors: dict[str, str] = {}
    golden_ratio = 0.618033988749895
    for index, identifier in enumerate(identifiers):
        hue = (0.53 + index * golden_ratio) % 1.0
        saturation = 0.50 + 0.06 * (index % 3)
        lightness = 0.50 + 0.035 * ((index // 3) % 3)
        rgb = colorsys.hls_to_rgb(hue, lightness, saturation)
        colors[identifier] = to_hex(rgb)
    return colors


def _contrast_text_color(color: str) -> str:
    """Escoge texto oscuro o claro según la luminancia del fondo."""
    red, green, blue = to_rgb(color)
    luminance = 0.2126 * red + 0.7152 * green + 0.0722 * blue
    return "#172A32" if luminance >= 0.54 else "white"

def _show_error_message(ax, message: str):
    """Muestra un error dentro del área de visualización."""
    ax.clear()
    ax.axis("off")
    ax.text(0.5, 0.5, message, ha="center", va="center", 
            transform=ax.transAxes, fontsize=10, 
            bbox=dict(boxstyle="round,pad=0.3", facecolor="lightcoral", alpha=0.7))


def _safe_tight_layout(fig):
    """Ajusta el espaciado de la figura con un respaldo manual."""
    try:
        with warnings.catch_warnings():
            warnings.filterwarnings(
                "ignore",
                message="Tight layout not applied.*",
                category=UserWarning,
            )
            fig.tight_layout(rect=(0, 0.045, 1, 0.985), pad=1.0)
    except Exception:
        fig.subplots_adjust(left=0.1, bottom=0.12, right=0.96, top=0.9)


# Proporción permitida (ancho/alto) para las gráficas exportadas. En pantalla la figura
# toma la forma de la ventana; al exportar se usa un tamaño estándar para que la imagen
# no quede demasiado ancha o alta según el monitor de quien la genera.
EXPORT_WIDTH_INCHES = 11.0
EXPORT_MIN_RATIO = 1.35
EXPORT_MAX_RATIO = 1.9


def save_figure_for_export(fig, filename, *, dpi: int = 300) -> None:
    """Guarda la figura con proporciones estándar y restaura el tamaño de pantalla."""
    original_size = fig.get_size_inches().copy()
    width, height = original_size
    ratio = min(max(width / height, EXPORT_MIN_RATIO), EXPORT_MAX_RATIO)
    try:
        fig.set_size_inches(EXPORT_WIDTH_INCHES, EXPORT_WIDTH_INCHES / ratio, forward=False)
        _safe_tight_layout(fig)
        fig.savefig(filename, dpi=dpi, bbox_inches="tight", facecolor="white", edgecolor="none")
    finally:
        fig.set_size_inches(*original_size, forward=False)
        _safe_tight_layout(fig)


def _prettify(ax, title: str, xlabel: str, ylabel: str, enable_cursor=True):
    """Aplica el estilo visual común a un eje."""
    ax.set_title(title, fontsize=12.5, fontweight="bold", color=TEXT, pad=12, loc="left")
    ax.set_xlabel(xlabel, fontsize=10.5, color=TEXT, labelpad=7)
    ax.set_ylabel(ylabel, fontsize=10.5, color=TEXT, labelpad=7)
    
    ax.grid(True, color=GRID, linewidth=0.8, linestyle="-", alpha=0.85)
    ax.set_axisbelow(True)
    ax.spines["top"].set_visible(False)      # Quitar borde superior
    ax.spines["right"].set_visible(False)    # Quitar borde derecho
    
    ax.tick_params(axis="both", which="major", labelsize=9.5, colors=MUTED)
    ax.set_facecolor(SURFACE)
    ax.figure.set_facecolor("white")


def _style_legend(ax, *, location="best", columns=1):
    """Aplica una leyenda compacta y coherente, si existen series etiquetadas."""
    handles, labels = ax.get_legend_handles_labels()
    if not handles:
        return None
    legend = ax.legend(
        handles,
        labels,
        loc=location,
        ncol=max(1, columns),
        frameon=True,
        fancybox=True,
        framealpha=0.96,
        fontsize=8,
        borderpad=0.6,
        labelspacing=0.5,
    )
    legend.get_frame().set_facecolor("white")
    legend.get_frame().set_edgecolor("#C8D5DA")
    return legend


def _add_context_note(ax, text: str, *, position="right"):
    """Añade una nota breve de alcance sin competir con el título principal."""
    x = 0.99 if position == "right" else 0.01
    align = "right" if position == "right" else "left"
    ax.text(
        x,
        1.015,
        text,
        transform=ax.transAxes,
        ha=align,
        va="bottom",
        fontsize=8,
        color=MUTED,
    )


def _format_date_axis(ax) -> None:
    """Aplica el formato institucional de fecha dd/mm/aaaa."""
    locator = mdates.AutoDateLocator(minticks=3, maxticks=8)
    ax.xaxis.set_major_locator(locator)
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%d/%m/%Y"))
    ax.tick_params(axis="x", labelrotation=18)


def accumulation_confidence_band(
    images: pd.DataFrame,
    date_range: pd.DatetimeIndex,
    *,
    iterations: int = 300,
    seed: int = 2026,
) -> tuple[np.ndarray, np.ndarray] | None:
    """Estima un IC del 95 % centrado mediante bootstrap de deployments."""
    required = {"deployment_id", "scientific_name", "date"}
    if images.empty or not required.issubset(images.columns) or len(date_range) < 2:
        return None
    frame = images.dropna(subset=list(required)).copy()
    frame["deployment_id"] = frame["deployment_id"].astype(str)
    frame["scientific_name"] = frame["scientific_name"].astype(str)
    frame["date"] = pd.to_datetime(frame["date"], errors="coerce").dt.normalize()
    frame = frame.dropna(subset=["date"])
    unit_codes, units = pd.factorize(frame["deployment_id"], sort=True)
    species_codes, species = pd.factorize(frame["scientific_name"], sort=True)
    if len(units) < 2 or len(species) == 0:
        return None

    first_date = date_range[0].normalize()
    day_codes = (frame["date"] - first_date).dt.days.to_numpy(dtype=int)
    valid_days = (day_codes >= 0) & (day_codes < len(date_range))
    first_detection = np.full(
        (len(units), len(species)),
        len(date_range),
        dtype=np.int32,
    )
    np.minimum.at(
        first_detection,
        (unit_codes[valid_days], species_codes[valid_days]),
        day_codes[valid_days],
    )

    rng = np.random.default_rng(seed)
    curves = np.empty((iterations, len(date_range)), dtype=float)
    for iteration in range(iterations):
        sampled_units = rng.integers(0, len(units), size=len(units))
        sampled_first_dates = first_detection[sampled_units].min(axis=0)
        detected_days = sampled_first_dates[sampled_first_dates < len(date_range)]
        daily_first_detections = np.bincount(
            detected_days,
            minlength=len(date_range),
        )
        curves[iteration] = np.cumsum(daily_first_detections)

    observed_first_dates = first_detection.min(axis=0)
    observed_days = observed_first_dates[observed_first_dates < len(date_range)]
    observed = np.cumsum(
        np.bincount(observed_days, minlength=len(date_range))
    ).astype(float)
    standard_error = curves.std(axis=0, ddof=1 if iterations > 1 else 0)
    raw_margin = np.minimum(1.96 * standard_error, observed)

    # La riqueza acumulada y ambos límites deben ser no decrecientes. Limitar
    # cuánto cambia el margen entre días conserva esa propiedad y mantiene la
    # curva observada exactamente en el centro del intervalo.
    margin = np.zeros_like(raw_margin)
    margin[0] = raw_margin[0]
    for index in range(1, len(raw_margin)):
        richness_change = observed[index] - observed[index - 1]
        minimum_margin = max(0.0, margin[index - 1] - richness_change)
        maximum_margin = min(observed[index], margin[index - 1] + richness_change)
        margin[index] = np.clip(raw_margin[index], minimum_margin, maximum_margin)

    lower = observed - margin
    upper = observed + margin
    return lower, upper


def plot_accumulation_curve_mpl(
    images: pd.DataFrame, deployments: pd.DataFrame, ax,
    confidence_interval=False, smooth_curve=True, *, coverage: SampleCoverage | None = None,
):
    """Grafica la riqueza acumulada, su tendencia y el IC bootstrap opcional."""
    try:
        images = images.copy()
        images["timestamp"] = pd.to_datetime(images["timestamp"], errors="coerce")
        valid_timestamps = images["timestamp"].notna()
        valid_names = images["scientific_name"].notna() & (images["scientific_name"] != "")
        if not valid_timestamps.any():
            _show_error_message(ax, "No hay timestamps válidos en los datos de imágenes")
            return
        
        if not valid_names.any():
            _show_error_message(ax, "No hay nombres científicos válidos en los datos")
            return
        
        images = images[valid_timestamps & valid_names]
        images["date"] = images["timestamp"].dt.normalize()

        if images.empty:
            _show_error_message(ax, "No quedan datos válidos después de la limpieza")
            return

        start = images["date"].min()
        end = images["date"].max()
        date_range = pd.date_range(start, end, freq="D")

        by_day = images.groupby("date")["scientific_name"].apply(lambda s: set(s.dropna().astype(str)))
        richness_discrete = []
        seen = set()
        for d in date_range:
            seen |= by_day.get(d, set())
            richness_discrete.append(len(seen))

        days_numeric = np.arange(len(date_range))
        if smooth_curve and len(richness_discrete) > 3:
            try:
                log_days = np.log(days_numeric + 1)
                
                # Ajusta la tendencia por mínimos cuadrados sobre el logaritmo del tiempo.
                valid_mask = np.array(richness_discrete) > 0
                if valid_mask.sum() > 3:
                    coeffs = np.polyfit(log_days[valid_mask], 
                                      np.array(richness_discrete)[valid_mask], 1)
                    a, b = coeffs
                    
                    # Generar curva suavizada con más puntos para suavidad visual
                    days_smooth = np.linspace(0, len(date_range)-1, len(date_range)*3)
                    log_days_smooth = np.log(days_smooth + 1)
                    richness_smooth = a * log_days_smooth + b
                    
                    # Crear fechas correspondientes para la curva suavizada
                    date_smooth = []
                    for i in days_smooth:
                        if i < len(date_range):
                            date_smooth.append(date_range[int(i)])
                        else:
                            # Extrapolación
                            extra_days = int(i) - len(date_range) + 1
                            date_smooth.append(date_range[-1] + pd.Timedelta(days=extra_days))
                    
                    # Asegurar que no hay valores negativos
                    richness_smooth = np.maximum(richness_smooth, 0)
                    
                    # Gráfica de curva suavizada principal
                    ax.plot(date_smooth, richness_smooth, linewidth=2.6,
                           label="Curva suavizada (semilog)", color=PRIMARY, alpha=0.95)
                    observed = np.asarray(richness_discrete)[valid_mask]
                    variance = np.square(observed - observed.mean()).sum()
                    model_info = ""
                    if variance > 0:
                        residuals = observed - (a * log_days[valid_mask] + b)
                        r_squared = 1 - np.square(residuals).sum() / variance
                        model_info = f"(R² = {format_number(r_squared, 3)})"
                    
                else:
                    ax.plot(date_range, richness_discrete, linewidth=2.5,
                           label="Riqueza acumulada", color=PRIMARY, alpha=0.95)
                    model_info = ""
                    
            except Exception as e:
                LOGGER.warning("No fue posible aplicar el suavizado semilogarítmico: %s", e)
                ax.plot(date_range, richness_discrete, linewidth=2.5,
                       label="Riqueza acumulada", color=PRIMARY, alpha=0.95)
                model_info = ""
        else:
            # Curva discreta original (sin suavizado)
            ax.plot(date_range, richness_discrete, linewidth=2.5,
                   label="Riqueza acumulada", color=PRIMARY, alpha=0.9)
            model_info = "(curva discreta)"

        sample = np.linspace(0, len(date_range) - 1, min(21, len(date_range)), dtype=int)
        ax.scatter(
            date_range[sample], np.asarray(richness_discrete)[sample],
            s=28, alpha=0.85, color=ACCENT, edgecolor="white", linewidth=0.6,
            zorder=5, label="Datos observados",
        )

        confidence_upper = None
        if confidence_interval:
            confidence = accumulation_confidence_band(images, date_range)
            if confidence is not None:
                lower, upper = confidence
                confidence_upper = upper
                ax.fill_between(
                    date_range,
                    lower,
                    upper,
                    alpha=0.22,
                    color="#78C7DB",
                    label="Intervalo de confianza del 95 %",
                    zorder=1,
                )
                ax.plot(date_range, lower, linestyle="--", color=MUTED, linewidth=0.9)
                ax.plot(date_range, upper, linestyle="--", color=MUTED, linewidth=0.9)
            else:
                LOGGER.info(
                    "No se calculó el intervalo de confianza: se requieren al menos "
                    "dos eventos de muestreo con registros incluidos."
                )
        title = VISUALIZATIONS["accumulation"][0]
        _prettify(ax, title, "Fecha", "Riqueza de especies (S)")
        context_parts = [
            f"{format_number(len(date_range))} días",
        ]
        if model_info:
            context_parts.append(model_info.strip("()"))
        _add_context_note(ax, " • ".join(context_parts))

        _format_date_axis(ax)
        
        # Ajustar límites Y para mejor visualización
        if len(richness_discrete) > 0:
            max_richness = float(max(richness_discrete))
            if confidence_upper is not None and len(confidence_upper):
                max_richness = max(max_richness, float(np.nanmax(confidence_upper)))
            ax.set_ylim(0, max(1, max_richness * 1.12))
            ax.yaxis.set_major_locator(MaxNLocator(integer=True, nbins=7))
        
        _style_legend(ax, location="lower right")
        
        ax.margins(x=0.01, y=0.02)
        
        final_richness = richness_discrete[-1]
        rate = final_richness / len(date_range)
        coverage = coverage if coverage is not None else estimate_sample_coverage(images, deployments)
        coverage_text = (
            "N/D" if coverage.percent is None
            else format_percent(coverage.percent, 1)
        )
        info_text = (
            f"Riqueza final  {format_number(final_richness)}\n"
            f"Tasa media  {format_number(rate, 2)} especies/día\n"
            f"Cobertura muestral (Chao y Jost)  {coverage_text}"
        )
        ax.text(0.02, 0.98, info_text, transform=ax.transAxes, fontsize=9,
                color=TEXT, verticalalignment="top", bbox=dict(
                    boxstyle="round,pad=0.45", facecolor="white",
                    edgecolor="#C8D5DA", alpha=0.95))
        
    except Exception as e:
        _show_error_message(ax, f"Error al generar curva de acumulación: {str(e)}")


class _OperatingDurationLabel(Text):
    """Dibuja la duración cuando cabe en su franja al tamaño actual."""

    def __init__(self, bar, days, **kwargs):
        self.bar = bar
        super().__init__(
            bar.get_x() + bar.get_width() / 2, bar.get_y() + bar.get_height() / 2,
            f"{days} d", ha="center", va="center", clip_on=True, in_layout=False, **kwargs,
        )

    def draw(self, renderer):
        bar_box = self.bar.get_window_extent(renderer)
        label_box = self.get_window_extent(renderer)
        if label_box.width + 2 <= bar_box.width and label_box.height + 1 <= bar_box.height:
            super().draw(renderer)


def plot_site_dates_mpl(deployments: pd.DataFrame, ax):
    """Grafica la operación de cada cámara dentro de su estación de muestreo."""
    try:
        deployments = deployments.copy()
        deployments["start_date"] = pd.to_datetime(deployments["start_date"], errors="coerce")
        deployments["end_date"] = pd.to_datetime(deployments["end_date"], errors="coerce")
        df = deployments.dropna(subset=["deployment_id", "start_date", "end_date"]).copy()
        if df.empty:
            _show_error_message(ax, "No hay eventos de muestreo con fechas de operación utilizables")
            return

        df["deployment_id"] = df["deployment_id"].astype(str)
        if "placename" in df.columns:
            stations = df["placename"].astype("string").str.strip()
        else:
            stations = pd.Series(pd.NA, index=df.index, dtype="string")
        fallback = "Estación " + df["deployment_id"].astype("string")
        df["sampling_station"] = stations.mask(stations.isna() | stations.eq(""), fallback)
        df = df.sort_values(
            ["sampling_station", "start_date", "end_date", "deployment_id"]
        ).reset_index(drop=True)

        station_order = (
            df.groupby("sampling_station", observed=True)["start_date"]
            .min()
            .sort_values()
            .index.astype(str)
            .tolist()
        )
        station_positions = {station: index for index, station in enumerate(station_order)}
        lane_by_row: dict[int, int] = {}
        lane_count_by_station: dict[str, int] = {}
        for station, group in df.groupby("sampling_station", sort=False, observed=True):
            lane_ends: list[pd.Timestamp] = []
            for row_index, row in group.sort_values("start_date").iterrows():
                lane = next(
                    (
                        index
                        for index, lane_end in enumerate(lane_ends)
                        if row["start_date"] > lane_end
                    ),
                    len(lane_ends),
                )
                if lane == len(lane_ends):
                    lane_ends.append(row["end_date"])
                else:
                    lane_ends[lane] = max(lane_ends[lane], row["end_date"])
                lane_by_row[row_index] = lane
            lane_count_by_station[str(station)] = max(1, len(lane_ends))

        y_values = []
        heights = []
        for row_index, row in df.iterrows():
            station = str(row["sampling_station"])
            lane_count = lane_count_by_station[station]
            offsets = np.linspace(-0.27, 0.27, lane_count) if lane_count > 1 else [0.0]
            y_values.append(station_positions[station] + float(offsets[lane_by_row[row_index]]))
            heights.append(min(0.58, 0.68 / lane_count))
        y_values = np.asarray(y_values, dtype=float)

        starts = mdates.date2num(df["start_date"].dt.to_pydatetime())
        ends = mdates.date2num(df["end_date"].dt.to_pydatetime())
        inclusive_days = np.maximum(ends - starts + 1, 1)
        bar_widths = np.maximum(ends - starts, 0.18)
        station_colors = _stable_color_map(df["sampling_station"])
        colors = [station_colors[station] for station in df["sampling_station"]]
        for position in range(len(station_order)):
            if position % 2 == 0:
                ax.axhspan(position - 0.48, position + 0.48, color="#EEF5F7", zorder=0)
        bars = ax.barh(
            y_values,
            bar_widths,
            left=starts,
            height=heights,
            color=colors,
            edgecolor="white",
            linewidth=0.8,
            alpha=0.95,
            zorder=2,
        )
        label_size = max(5.2, 7.2 - max(0, len(df) - 30) * 0.035)
        for bar, duration, color in zip(bars, inclusive_days, colors):
            ax.add_artist(_OperatingDurationLabel(
                bar, int(duration),
                fontsize=label_size,
                color=_contrast_text_color(color),
                fontweight="bold",
                zorder=4,
            ))

        ax.set_yticks(range(len(station_order)), labels=station_order, fontsize=7.5)
        _prettify(
            ax,
            VISUALIZATIONS["ranges"][0],
            "Fecha",
            "Estación de muestreo",
        )
        total_days = int((df["end_date"].max() - df["start_date"].min()).days) + 1
        _add_context_note(
            ax,
            f"{format_number(df['deployment_id'].nunique())} eventos de muestreo • "
            f"{format_number(total_days)} días",
        )

        _format_date_axis(ax)
        ax.invert_yaxis()
        ax.grid(False, axis="y")
        ax.grid(True, axis="x", color=GRID, linewidth=0.8, alpha=0.9)
        ax.margins(x=0.02, y=0.03)

    except Exception as e:
        _show_error_message(ax, f"Error al generar gráfica de sitios: {str(e)}")


def plot_presence_absence_mpl(images: pd.DataFrame, deployments: pd.DataFrame, name: str, ax,
                              class_col=None, class_filter="Todos", date_start=None, date_end=None):
    """Superpone las detecciones sobre el periodo operativo de cada cámara."""
    try:
        if not name or name.strip() == "":
            _show_error_message(ax, "No se ha especificado una especie válida")
            return

        images = images.copy()
        images = images.loc[images["scientific_name"].eq(name)].copy()

        if images.empty:
            _show_error_message(
                ax, f"No se encontraron registros para {scientific_name_text(name)}"
            )
            return

        images["timestamp"] = pd.to_datetime(images["timestamp"], errors="coerce")
        if images["timestamp"].isna().all():
            _show_error_message(ax, "No hay timestamps válidos para esta especie")
            return
        images["date"] = images["timestamp"].dt.normalize()

        deployment_frame = deployments.copy()
        deployment_frame["start_date"] = pd.to_datetime(
            deployment_frame["start_date"], errors="coerce"
        ).dt.normalize()
        deployment_frame["end_date"] = pd.to_datetime(
            deployment_frame["end_date"], errors="coerce"
        ).dt.normalize()
        deployment_frame = deployment_frame.dropna(
            subset=["deployment_id", "start_date", "end_date"]
        ).copy()
        if deployment_frame.empty:
            _show_error_message(ax, "No hay estaciones de muestreo con periodos válidos")
            return
        deployment_frame["deployment_id"] = deployment_frame["deployment_id"].astype(str)
        if "placename" in deployment_frame.columns:
            stations = deployment_frame["placename"].astype("string").str.strip()
        else:
            stations = pd.Series(pd.NA, index=deployment_frame.index, dtype="string")
        fallback = "Estación " + deployment_frame["deployment_id"].astype("string")
        deployment_frame["sampling_station"] = stations.mask(
            stations.isna() | stations.eq(""), fallback
        )

        dep_start = deployment_frame["start_date"].min()
        dep_end = deployment_frame["end_date"].max()
        img_start = images["date"].min()
        img_end = images["date"].max()

        start = dep_start if pd.notna(dep_start) else img_start
        end = dep_end if pd.notna(dep_end) else img_end
        if isinstance(date_start, pd.Timestamp):
            start = max(start, date_start)
        if isinstance(date_end, pd.Timestamp):
            end = min(end, date_end)

        if pd.isna(start) or pd.isna(end) or start > end:
            _show_error_message(ax, "Sin rango de fechas válido para graficar")
            return

        start = start.normalize()
        end = end.normalize()
        images = images[images["date"].between(start, end)]
        deployment_frame = deployment_frame.loc[
            deployment_frame["start_date"].le(end)
            & deployment_frame["end_date"].ge(start)
        ].copy()
        deployment_frame["visible_start"] = deployment_frame["start_date"].clip(lower=start)
        deployment_frame["visible_end"] = deployment_frame["end_date"].clip(upper=end)
        deployment_frame = deployment_frame.sort_values(
            ["sampling_station", "visible_start", "visible_end", "deployment_id"]
        ).reset_index(drop=True)
        deployment_frame["_deployment_row"] = np.arange(len(deployment_frame))

        station_order = (
            deployment_frame.groupby("sampling_station", observed=True)["visible_start"]
            .min()
            .sort_values()
            .index.astype(str)
            .tolist()
        )

        station_positions = {station: index for index, station in enumerate(station_order)}
        lane_by_row: dict[int, int] = {}
        lane_count_by_station: dict[str, int] = {}
        for station, group in deployment_frame.groupby("sampling_station", sort=False):
            lane_ends: list[pd.Timestamp] = []
            for row_index, row in group.sort_values("visible_start").iterrows():
                lane = next(
                    (
                        index
                        for index, lane_end in enumerate(lane_ends)
                        if row["visible_start"] > lane_end
                    ),
                    len(lane_ends),
                )
                if lane == len(lane_ends):
                    lane_ends.append(row["visible_end"])
                else:
                    lane_ends[lane] = max(lane_ends[lane], row["visible_end"])
                lane_by_row[row_index] = lane
            lane_count_by_station[str(station)] = max(1, len(lane_ends))

        y_values: list[float] = []
        heights: list[float] = []
        for row_index, row in deployment_frame.iterrows():
            station = str(row["sampling_station"])
            lane_count = lane_count_by_station[station]
            offsets = np.linspace(-0.27, 0.27, lane_count) if lane_count > 1 else [0.0]
            y_values.append(
                station_positions[station] + float(offsets[lane_by_row[row_index]])
            )
            heights.append(min(0.58, 0.68 / lane_count))
        deployment_frame["_y"] = y_values
        deployment_frame["_height"] = heights

        station_colors = _stable_color_map(deployment_frame["sampling_station"])
        deployment_frame["_color"] = deployment_frame["sampling_station"].map(
            station_colors
        )
        starts = mdates.date2num(deployment_frame["visible_start"].dt.to_pydatetime())
        ends = mdates.date2num(deployment_frame["visible_end"].dt.to_pydatetime())
        widths = np.maximum(ends - starts + 1, 0.18)

        for position in range(len(station_order)):
            if position % 2 == 0:
                ax.axhspan(position - 0.48, position + 0.48, color="#EEF5F7", zorder=0)
        ax.barh(
            deployment_frame["_y"],
            widths,
            left=starts,
            height=deployment_frame["_height"],
            color=deployment_frame["_color"],
            edgecolor=deployment_frame["_color"],
            linewidth=1.0,
            alpha=0.27,
            zorder=1,
        )

        # Relacionar cada detección con la estación activa en su fecha.
        images["_image_order"] = np.arange(len(images))
        merge_keys = ["deployment_id"]
        if "project_id" in images.columns and "project_id" in deployment_frame.columns:
            merge_keys.insert(0, "project_id")
        link_columns = [
            *merge_keys,
            "_deployment_row",
            "sampling_station",
            "start_date",
            "end_date",
        ]
        linked = images.merge(
            deployment_frame[link_columns],
            on=merge_keys,
            how="inner",
        )
        linked = linked.loc[
            linked["date"].between(linked["start_date"], linked["end_date"])
        ].drop_duplicates(["_image_order", "_deployment_row"])

        detection_days = 0
        row_lookup = deployment_frame.set_index("_deployment_row")
        for deployment_row, group in linked.groupby("_deployment_row", sort=False):
            days = pd.DatetimeIndex(
                pd.to_datetime(group["date"].dropna().unique())
            ).normalize().sort_values()
            if len(days) == 0:
                continue
            detection_days += len(days)
            numeric_days = mdates.date2num(days.to_pydatetime())
            split_points = np.where(np.diff(numeric_days) > 1)[0] + 1
            sequences = np.split(numeric_days, split_points)
            segments = [
                (float(sequence[0]), float(sequence[-1] - sequence[0] + 1))
                for sequence in sequences
            ]
            operation = row_lookup.loc[int(deployment_row)]
            ax.broken_barh(
                segments,
                (
                    float(operation["_y"] - operation["_height"] / 2),
                    float(operation["_height"]),
                ),
                facecolors=operation["_color"],
                edgecolors="white",
                linewidth=0.45,
                alpha=0.98,
                zorder=3,
            )

        titulo = f"{VISUALIZATIONS['presence'][0]} - {name}"
        if class_filter not in ("", "Todos"):
            titulo += f" - {class_filter}"
        _prettify(ax, titulo, "Fecha", "Estación de muestreo")
        # El título de esta gráfica incluye el nombre de la especie y puede ser largo; por eso
        # el resumen va en la columna derecha, al pie (la leyenda queda arriba), y no junto
        # al título. Así no se superponen aunque la gráfica sea baja (pantallas al 150 %).
        ax.text(
            1.01,
            0.0,
            f"{format_number(deployment_frame['deployment_id'].nunique())} eventos de muestreo\n"
            f"{format_number(detection_days)} días con presencia",
            transform=ax.transAxes,
            ha="left",
            va="bottom",
            fontsize=8,
            color=MUTED,
        )

        ax.set_yticks(range(len(station_order)), labels=station_order, fontsize=7.5)
        _format_date_axis(ax)
        ax.invert_yaxis()
        ax.grid(False, axis="y")
        ax.grid(True, axis="x", color=GRID, linewidth=0.8, alpha=0.9)
        ax.margins(x=0.02, y=0.04)

        # La leyenda va a la derecha, fuera del área de datos, para no tapar barras.
        legend = ax.legend(
            handles=[
                Patch(facecolor=PRIMARY, edgecolor=PRIMARY, alpha=0.27,
                      label="Color claro:\nevento de muestreo\nactivo"),
                Patch(facecolor=PRIMARY, edgecolor="white", alpha=0.98,
                      label="Color oscuro:\ndetección de la\nespecie"),
            ],
            loc="upper left",
            bbox_to_anchor=(1.01, 1.0),
            borderaxespad=0.0,
            frameon=True,
            fontsize=8,
        )
        legend.get_frame().set_facecolor("white")
        legend.get_frame().set_edgecolor("#C8D5DA")
        
    except Exception as e:
        _show_error_message(ax, f"Error al generar matriz de presencia/ausencia: {str(e)}")


def _plot_species_percentage_mpl(
    data: pd.DataFrame,
    ax,
    *,
    value_column: str,
    title: str,
    axis_label: str,
    color: str,
    palette: list[str] | None = None,
    light_high_values: bool = False,
    show_station_counts: bool = False,
):
    """Representa una métrica porcentual como ranking o matriz entre eventos."""
    if data.empty or value_column not in data.columns:
        _show_error_message(ax, "No hay valores disponibles para esta métrica")
        return

    frame = data.copy()
    count_note = ""
    frame["count_label"] = ""
    if show_station_counts and {"detected_stations", "eligible_stations"}.issubset(frame.columns):
        frame["count_label"] = frame.apply(
            lambda row: f"{int(row['detected_stations'])} de {int(row['eligible_stations'])}"
            if row["eligible_stations"] > 0 else "",
            axis=1,
        )
        count_note = (
            "\n(n de N): estaciones de muestreo activas en las que se detectó la especie."
        )
    events = list(dict.fromkeys(frame["sampling_event"].astype(str)))
    if len(events) == 1:
        frame = frame.sort_values(
            [value_column, "ranking"], ascending=[True, False], na_position="first"
        )
        values = frame[value_column].astype(float)
        positions = np.arange(len(frame))
        valid = values.notna()

        ax.hlines(positions, 0, 100, color=GRID, linewidth=0.8, zorder=0)
        ax.hlines(
            positions[valid], 0, values.loc[valid],
            color="#C9E5ED", linewidth=5.5, capstyle="round", zorder=2,
        )
        ax.hlines(
            positions[valid], 0, values.loc[valid],
            color=color, linewidth=2.8, capstyle="round", zorder=3,
        )
        ax.scatter(
            values.loc[valid], positions[valid], s=52, color=color,
            edgecolor="white", linewidth=0.9, zorder=4,
        )
        for position, value in zip(positions, values):
            if pd.isna(value):
                label = "N/D" if show_station_counts else "Sin detecciones"
            else:
                count = frame["count_label"].iloc[position]
                label = (
                    f"({count}) · {format_percent(value, 1)}" if count
                    else format_percent(value, 1)
                )
            x = 1 if pd.isna(value) else min(float(value) + 1.5, 103)
            ax.text(x, position, label, va="center", fontsize=7.7, color=TEXT)

        mean_value = float(values.mean()) if valid.any() else np.nan
        if pd.notna(mean_value):
            ax.axvline(mean_value, color="#7A8FA6", linewidth=1, linestyle="--")
        ax.set_yticks(positions)
        ax.set_yticklabels(frame["scientific_name"], fontsize=8, fontstyle="italic")
        ax.set_xlim(0, 130 if count_note else 110)
        ax.set_xticks([0, 25, 50, 75, 100])
        ax.set_xticklabels(["0 %", "25 %", "50 %", "75 %", "100 %"])
        _prettify(ax, title, axis_label + count_note, "")
        ax.grid(False, axis="y")
        ax.grid(True, axis="x", color=GRID, linewidth=0.8)
        mean_text = f" • Promedio {format_percent(mean_value, 1)}" if pd.notna(mean_value) else ""
        _add_context_note(
            ax,
            f"Temporada: {events[0]}{mean_text}",
        )
        return

    species_order = (
        frame.groupby("scientific_name", observed=True)[value_column]
        .mean()
        .sort_values(ascending=False, na_position="last")
        .index.tolist()
    )
    matrix = (
        frame.pivot(index="scientific_name", columns="sampling_event", values=value_column)
        .reindex(index=species_order, columns=events)
    )
    values = matrix.to_numpy(dtype=float)
    counts = None
    if count_note:
        counts = frame.pivot(
            index="scientific_name", columns="sampling_event", values="count_label"
        ).reindex_like(matrix).fillna("").to_numpy()
    masked = np.ma.masked_invalid(values)
    cmap = LinearSegmentedColormap.from_list(
        "camtrapflow_percentage",
        palette
        or ["#F4FBFD", "#B8E3F0", "#55B7D6", "#127C9E", "#084C61"],
    )
    cmap.set_bad("#E3E8EA")
    image = ax.imshow(masked, aspect="auto", interpolation="nearest", vmin=0, vmax=100, cmap=cmap)
    for row in range(values.shape[0]):
        for column in range(values.shape[1]):
            value = values[row, column]
            label = "N/D" if not np.isfinite(value) else format_percent(value)
            if np.isfinite(value) and counts is not None and counts[row, column]:
                label = f"({counts[row, column]}) · {format_percent(value)}"
            use_white = (
                np.isfinite(value)
                and ((light_high_values and value <= 45) or (not light_high_values and value >= 58))
            )
            text_color = "white" if use_white else TEXT
            ax.text(column, row, label, ha="center", va="center", fontsize=7.5,
                    color=text_color, fontweight="bold", linespacing=1.05)
    ax.set_xticks(np.arange(len(events)))
    ax.set_xticklabels(events, fontsize=8, rotation=20, ha="right")
    ax.set_yticks(np.arange(len(species_order)))
    ax.set_yticklabels(species_order, fontsize=8, fontstyle="italic")
    # Se explica N/D solo cuando aparece en la matriz, para no añadir texto innecesario.
    missing_note = (
        "\nN/D: sin datos de la especie en esa temporada."
        if not np.isfinite(values).all() else ""
    )
    _prettify(ax, title, "Temporada" + count_note + missing_note, "")
    ax.grid(False)
    _add_context_note(
        ax,
        f"{len(events)} temporadas",
    )
    colorbar = ax.figure.colorbar(image, ax=ax, fraction=0.035, pad=0.03)
    colorbar.set_ticks([0, 25, 50, 75, 100])
    colorbar.set_ticklabels(["0 %", "25 %", "50 %", "75 %", "100 %"])
    colorbar.ax.tick_params(labelsize=8, colors=MUTED)
    colorbar.outline.set_edgecolor("#C8D5DA")


def plot_occupancy_mpl(data: pd.DataFrame, ax):
    """Grafica ocupación descriptiva por especie y evento."""
    _plot_species_percentage_mpl(
        data,
        ax,
        value_column="occupancy_percent",
        title=VISUALIZATIONS["occupancy"][0],
        axis_label="Ocupación (% de estaciones de muestreo)",
        color=PRIMARY,
        palette=["#F4FBFD", "#B8E3F0", "#55B7D6", "#127C9E", "#084C61"],
        show_station_counts=True,
    )


def plot_diurnality_mpl(data: pd.DataFrame, ax):
    """Grafica la media diaria de registros independientes diurnos por especie."""
    _plot_species_percentage_mpl(
        data,
        ax,
        value_column="diurnality_percent",
        title=VISUALIZATIONS["diurnality"][0],
        axis_label="Diurnalidad (porcentaje diurno promedio por día)",
        color="#F2C14E",
        palette=["#143D59", "#1D70A2", "#4EB3D3", "#A8E6CF", "#FFF4A3"],
        light_high_values=True,
    )


def plot_relative_abundance_mpl(data: pd.DataFrame, ax):
    """Representa el RAI como ranking o tabla comparativa entre eventos."""
    if data.empty or "rai" not in data.columns:
        _show_error_message(ax, "No hay valores disponibles para calcular el RAI")
        return

    frame = data.copy()
    title = VISUALIZATIONS["relative_abundance"][0]
    formula_note = "RAI = (registros de la especie ÷ trampas/noche) × 100."
    frame["rai_label"] = [
        "N/D" if pd.isna(value)
        else f"({format_number(records)} / {format_number(effort)}) · {format_number(value, 2)}"
        for value, records, effort in zip(
            frame["rai"], frame["independent_records"], frame["sampling_effort_camera_nights"]
        )
    ]
    events = list(dict.fromkeys(frame["sampling_event"].astype(str)))
    if len(events) == 1:
        frame = frame.sort_values(["rai", "ranking"], ascending=[True, False])
        values = frame["rai"].astype(float)
        positions = np.arange(len(frame))
        valid = values.notna()
        ax.hlines(positions, 0, values.fillna(0), color="#B9DDE7", linewidth=5.5,
                  capstyle="round", zorder=2)
        ax.hlines(positions, 0, values.fillna(0), color=PRIMARY, linewidth=2.8,
                  capstyle="round", zorder=3)
        ax.scatter(values.loc[valid], positions[valid], s=52, color=PRIMARY,
                   edgecolor="white", linewidth=0.9, zorder=4)
        for position, value, label in zip(positions, values, frame["rai_label"]):
            x = 0 if pd.isna(value) else float(value)
            ax.annotate(label, (x, position), xytext=(6, 0), textcoords="offset points",
                        va="center", fontsize=7.7, color=TEXT)
        ax.set_yticks(positions)
        ax.set_yticklabels(frame["scientific_name"], fontsize=8, fontstyle="italic")
        ax.xaxis.set_major_locator(MaxNLocator(nbins=7, min_n_ticks=4))
        # Marcas del eje con coma decimal (convención es-CO), por ejemplo 0,3 y 1,5.
        ax.xaxis.set_major_formatter(
            FuncFormatter(lambda value, _position: f"{value:g}".replace(".", ","))
        )
        _prettify(
            ax,
            title,
            f"{title}\n{formula_note}",
            "",
        )
        maximum = float(values.max()) if valid.any() else 0.0
        ax.set_xlim(0, maximum * 1.35 if maximum > 0 else 1)
        ax.grid(False, axis="y")
        ax.grid(True, axis="x", color=GRID, linewidth=0.8)
        effort = int(frame["sampling_effort_camera_nights"].max())
        season_label = events[0] if events[0] == "Todo el periodo" else f"Temporada: {events[0]}"
        _add_context_note(
            ax,
            f"{season_label} • Esfuerzo {format_number(effort)} trampas/noche",
        )
        return

    species_order = (
        frame.groupby("scientific_name", observed=True)["rai"]
        .mean()
        .sort_values(ascending=False, na_position="last")
        .index.tolist()
    )
    matrix = (
        frame.pivot(index="scientific_name", columns="sampling_event", values="rai_label")
        .reindex(index=species_order, columns=events)
    )
    ax.axis("off")
    ax.set_title(title, fontsize=12.5, fontweight="bold", color=TEXT, loc="left")
    table = ax.table(
        cellText=matrix.fillna("N/D").to_numpy().tolist(),
        rowLabels=matrix.index.tolist(),
        colLabels=events,
        cellLoc="center",
        rowLoc="left",
        colColours=["#E7F2F5"] * len(events),
        bbox=[0.0, 0.08, 1.0, 0.80],
    )
    table.auto_set_font_size(False)
    table.set_fontsize(8)
    table.scale(1, 1.35)
    for (row, column), cell in table.get_celld().items():
        cell.set_edgecolor("#C8D5DA")
        if row == 0:
            cell.set_text_props(fontweight="bold", color=TEXT)
        elif column == -1:
            cell.set_text_props(fontstyle="italic", color=TEXT)
        else:
            cell.set_facecolor("#FFFFFF" if row % 2 else "#F7FAFB")
    ax.text(
        0.5, 0.01, formula_note,
        transform=ax.transAxes, ha="center", va="bottom", fontsize=8, color=MUTED,
    )
    ax.text(
        0.99,
        0.92,
        f"{len(events)} temporadas",
        transform=ax.transAxes,
        ha="right",
        va="center",
        fontsize=8,
        color=MUTED,
    )


def plot_activity_pattern_mpl(data: pd.DataFrame, ax, *, interval_minutes: int = 30):
    """Grafica conteos horarios independientes y una interpolación visual periódica."""
    if data.empty:
        _show_error_message(ax, "No hay registros para el periodo seleccionado")
        return

    rankings = (
        data[["scientific_name", "ranking", "species_total"]]
        .drop_duplicates()
        .sort_values("ranking")
    )
    x_smooth = np.linspace(0, 24, 289)
    for series_index, item in enumerate(rankings.itertuples(index=False)):
        species_data = (
            data.loc[data["scientific_name"].eq(item.scientific_name)]
            .set_index("hour")["independent_records"]
            .reindex(range(24), fill_value=0)
        )
        counts = species_data.to_numpy(dtype=float)
        x_extended = np.arange(-1, 25)
        y_extended = np.concatenate(([counts[-1]], counts, [counts[0]]))
        smooth = np.clip(PchipInterpolator(x_extended, y_extended)(x_smooth), 0, None)
        color = SERIES_COLORS[series_index % len(SERIES_COLORS)]
        ax.plot(x_smooth, smooth, color=color, linewidth=2, label=item.scientific_name)
        ax.fill_between(x_smooth, smooth, color=color, alpha=0.08)
        ax.plot(
            np.arange(24), counts, "o", color=color, markersize=3.4,
            markeredgecolor="white", markeredgewidth=0.5,
        )

    ax.axvspan(0, 6, color="#1F3A5F", alpha=0.07, zorder=0)
    ax.axvspan(18, 24, color="#1F3A5F", alpha=0.07, zorder=0)
    _prettify(
        ax,
        VISUALIZATIONS["activity_pattern"][0],
        "Hora del día",
        "Registros independientes" if interval_minutes else "Registros",
    )
    ax.set_xlim(0, 24)
    ax.set_xticks(range(0, 25, 3))
    ax.yaxis.set_major_locator(MaxNLocator(integer=True, nbins=7))
    ax.grid(False, axis="y")
    ax.grid(True, axis="x", color=GRID, linewidth=0.8)
    legend = _style_legend(
        ax,
        location="upper center",
        columns=min(5, max(1, len(rankings))),
    )
    if legend is not None:
        legend.set_bbox_to_anchor((0.5, -0.17))
        for label in legend.get_texts():
            label.set_fontstyle("italic")

