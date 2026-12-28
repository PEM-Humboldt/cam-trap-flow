#!/usr/bin/env python3
# Copyright (c) 2025-2026 Instituto de Investigación de Recursos Biológicos Alexander von Humboldt (Red OTUS).
# SPDX-License-Identifier: GPL-3.0-or-later

"""Launcher unificado de la suite de escritorio CamTrapFlow."""

import tkinter as tk
from tkinter import ttk, messagebox
import ctypes
import os
import subprocess
import sys
import logging
import json
from pathlib import Path

from launcher_runtime import (
    LaunchRegistry,
    LaunchState,
    RuntimeConfigurationError,
    find_manifest,
    focus_window,
    inspect_module,
    load_module_specs,
    resolve_module_path,
)

def setup_logging():
    """Configura el registro persistente del launcher."""
    data_root = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "CamTrapFlow" / "logs"
    data_root.mkdir(parents=True, exist_ok=True)
    log_file = data_root / "launcher.log"
    
    logging.basicConfig(
        level=logging.INFO,
        format='%(asctime)s - %(levelname)s - %(message)s',
        handlers=[
            logging.FileHandler(log_file, encoding='utf-8'),
            logging.StreamHandler(sys.stdout)
        ]
    )
    
    logging.info("=== Iniciando CamTrapFlow Launcher ===")
    logging.info(f"Python version: {sys.version}")
    logging.info(f"Working directory: {Path.cwd()}")
    logging.info(f"Frozen: {getattr(sys, 'frozen', False)}")


def enable_windows_dpi_awareness() -> None:
    """Activa el escalado por monitor antes de crear la ventana de Tk."""
    if sys.platform != "win32":
        return
    try:
        ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
    except (AttributeError, OSError):
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(2)
        except (AttributeError, OSError):
            pass

def resource_path(*parts: str) -> Path:
    """Resuelve un recurso en desarrollo o dentro de un ejecutable PyInstaller."""
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).parent))
    return base.joinpath(*parts)

def set_windows_window_icon(window: tk.Tk, path: Path) -> None:
    """Asigna el icono al marco nativo del launcher."""
    from ctypes import wintypes

    user32 = ctypes.windll.user32
    user32.LoadImageW.argtypes = [
        wintypes.HINSTANCE, wintypes.LPCWSTR, wintypes.UINT,
        ctypes.c_int, ctypes.c_int, wintypes.UINT,
    ]
    user32.LoadImageW.restype = wintypes.HANDLE
    user32.SendMessageW.argtypes = [
        wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM,
    ]
    user32.SendMessageW.restype = wintypes.LPARAM
    window.update_idletasks()
    hwnd = int(window.wm_frame(), 0)
    image_icon, load_from_file, wm_seticon = 1, 0x0010, 0x0080
    for icon_kind, size in ((0, 16), (1, 32)):
        icon = user32.LoadImageW(None, str(path), image_icon, size, size, load_from_file)
        if icon:
            user32.SendMessageW(hwnd, wm_seticon, icon_kind, icon)

def show_license(parent: tk.Tk) -> None:
    """Muestra el aviso y el texto de licencia de la aplicación."""
    if getattr(sys, "frozen", False):
        license_path = resource_path("legal", "LICENSE.txt")
    else:
        license_path = Path(__file__).resolve().parents[1] / "LICENSE"
    try:
        license_text = license_path.read_text(encoding="utf-8")
    except OSError:
        messagebox.showerror(
            "Licencia de CamTrapFlow",
            "Consulte el archivo LICENSE en la carpeta de descarga de CamTrapFlow.",
            parent=parent,
        )
        return

    dialog = tk.Toplevel(parent)
    dialog.title("Acerca de CamTrapFlow y su licencia")
    dialog.transient(parent)
    dialog.geometry(f"{min(760, parent.winfo_width())}x{min(560, parent.winfo_height())}")
    dialog.bind("<Escape>", lambda _event: dialog.destroy())
    content = ttk.Frame(dialog, padding=14)
    content.pack(fill="both", expand=True)
    ttk.Button(content, text="Cerrar", command=dialog.destroy).pack(
        side="bottom", anchor="e", pady=(10, 0)
    )
    text = tk.Text(content, wrap="word", font=("Segoe UI", 10), padx=10, pady=8)
    scrollbar = ttk.Scrollbar(content, orient="vertical", command=text.yview)
    scrollbar.pack(side="right", fill="y")
    text.configure(yscrollcommand=scrollbar.set)
    text.pack(side="left", expand=True, fill="both")
    text.insert(
        "1.0",
        "CamTrapFlow\n"
        "Copyright © 2025–2026 Instituto de Investigación de Recursos Biológicos "
        "Alexander von Humboldt (Red OTUS).\n\n"
        "CamTrapFlow se entrega sin garantía. Puede redistribuir este ejecutable "
        "bajo la GNU GPL versión 3 y modificar el código propio de CamTrapFlow bajo "
        "la GNU GPL versión 3 o posterior. Consulte el texto de la licencia "
        "a continuación. El código fuente y los avisos de terceros se ofrecen "
        "en la carpeta oficial de descarga de esta versión.\n\n"
        f"{license_text}",
    )
    text.configure(state="disabled")
    text.focus_set()


def setup_ttk_styles():
    """Configura los estilos TTK y devuelve la paleta de la interfaz."""
    style = ttk.Style()
    
    # Seleccionar tema: Vista (Windows) > Clam (multiplataforma) > Default
    try:
        style.theme_use('vista')
    except:
        try:
            style.theme_use('clam')
        except:
            style.theme_use('default')
    
    # Paleta compartida por las interfaces de CamTrapFlow.
    colors = {
        'primary': '#17657A',
        'primary_light': '#23839A',
        'primary_dark': '#123B55',
        'button_bg': '#17657A',
        
        # Fondos
        'background': '#F4F7F8',
        'surface': '#FFFFFF',
        
        # Textos
        'text_primary': '#173449',
        'text_secondary': '#557080',
        
        # Bordes y estados
        'border': '#CFDDE2',
        'success': '#14804A',
        'warning': '#A76500',
        'error': '#B42318'
    }
    
    # Estilos para tarjetas de módulos
    style.configure("ModuleCard.TLabelframe",
                   background=colors['surface'],
                   borderwidth=2,
                   relief="ridge",
                   padding=15)
    
    style.configure("ModuleCard.TLabelframe.Label",
                   background=colors['surface'],
                   foreground=colors['primary'],
                   font=("Segoe UI", 11, "bold"))
    
    style.configure("Card.TFrame",
                   background=colors['surface'])
    
    style.configure("ModuleDesc.TLabel",
                   background=colors['surface'],
                   foreground=colors['text_secondary'],
                   font=("Segoe UI", 10))
    
    # Estilo principal de los botones
    style.configure("Professional.TButton",
                   font=("Segoe UI", 10, "bold"),
                   padding=(15, 8),
                   relief="raised",
                   borderwidth=2,
                   focuscolor='none',
                   anchor='center',
                   width=15,
                   background=colors['primary'],
                   foreground='white')
    
    style.map("Professional.TButton",
             background=[('active', colors['primary_light']),
                        ('pressed', colors['primary_dark']),
                        ('disabled', colors['border']),
                        ('!disabled', colors['primary'])],
             foreground=[('active', 'white'),
                        ('pressed', 'white'),
                        ('disabled', colors['text_secondary']),
                        ('!disabled', 'white')],
             relief=[('pressed', 'sunken'),
                    ('!pressed', 'raised')],
             bordercolor=[('active', colors['primary_dark']),
                         ('!active', colors['primary_dark'])])
    
    # Estilo alternativo con mayor contraste
    style.configure("HighContrast.TButton",
                   font=("Segoe UI", 10, "bold"),
                   padding=(15, 8),
                   relief="solid",
                   borderwidth=2,
                   focuscolor='none',
                   anchor='center',
                   width=15,
                   background=colors['button_bg'],
                   foreground='white')
    
    style.map("HighContrast.TButton",
             background=[('active', colors['primary_light']),
                        ('pressed', colors['primary_dark']),
                        ('disabled', colors['border']),
                        ('!disabled', colors['button_bg'])],
             foreground=[('active', 'white'),
                        ('pressed', 'white'),
                        ('disabled', colors['text_secondary']),
                        ('!disabled', 'white')],
             relief=[('pressed', 'sunken'),
                    ('!pressed', 'solid')],
             bordercolor=[('active', colors['primary_light']),
                         ('!active', colors['button_bg'])])
    
    style.configure("Main.TFrame",
                   background=colors['background'])
    
    style.configure("Header.TLabel",
                   background=colors['background'],
                   foreground=colors['primary'],
                   font=("Segoe UI", 20, "bold"))
    
    style.configure("SubHeader.TLabel",
                   background=colors['background'],
                   foreground=colors['text_secondary'],
                   font=("Segoe UI", 11))
    
    style.configure("Version.TLabel",
                   background=colors['background'],
                   foreground=colors['primary_light'],
                   font=("Segoe UI", 10, "italic"))
    
    style.configure("SectionHeader.TLabel",
                   background=colors['background'],
                   foreground=colors['primary'],
                   font=("Segoe UI", 12, "bold"))  # Reducido de 16 a 14
    
    style.configure("Note.TLabel",
                   background=colors['background'],
                   foreground=colors['text_secondary'],
                   font=("Segoe UI", 9))  # Fuente más pequeña para la nota
    
    return colors

def exe_path(exe_name: str) -> Path:
    """
    Localiza un ejecutable declarado en el manifiesto de la suite.
    
    Returns:
        Path: Ruta al ejecutable (existe o último candidato para error)
    """
    manifest_path = find_manifest()
    for spec in load_module_specs(manifest_path):
        if spec.target.casefold() == exe_name.casefold():
            return resolve_module_path(spec, manifest_path)
    raise RuntimeConfigurationError(
        f"El ejecutable {exe_name} no está declarado en suite_manifest.json."
    )

def validate_resources() -> tuple[bool, list[str]]:
    """
    Valida existencia de recursos necesarios (iconos, imágenes).
    
    Returns:
        tuple: (todos_existen, lista_faltantes)
    """
    required_assets = [
        "assets/icon.ico",
        "assets/logo_humboldt.png"
    ]
    
    missing = []
    for asset in required_assets:
        asset_path = resource_path(asset)
        if not asset_path.exists():
            missing.append(asset)
            logging.warning(f"Recurso faltante: {asset_path}")
        else:
            logging.debug(f"Recurso encontrado: {asset_path}")
    
    if missing:
        logging.error(f"Recursos faltantes: {missing}")
        return False, missing
    
    logging.info("Todos los recursos validados correctamente")
    return True, []

def load_config() -> dict:
    """
    Carga configuración desde config.json o retorna valores por defecto.
    
    Returns:
        dict: Configuración con duraciones de carga y dimensiones de ventana
    """
    config_file = resource_path("config.json")
    default_config = {
        "launch": {
            "readiness_timeout_ms": 60000,
            "poll_interval_ms": 200
        },
        "window": {
            "default_width": 1200,
            "default_height": 720,
            "min_width": 1000,
            "min_height": 640
        }
    }
    
    if config_file.exists():
        try:
            with open(config_file, 'r', encoding='utf-8') as f:
                config = json.load(f)
                logging.info(f"Configuración cargada desde: {config_file}")
                merged = {**default_config, **config}
                for section in ("launch", "window", "logging"):
                    merged[section] = {
                        **default_config.get(section, {}),
                        **config.get(section, {}),
                    }
                return merged
        except (json.JSONDecodeError, IOError) as e:
            logging.error(f"Error al cargar configuración: {e}")
            logging.info("Usando configuración por defecto")
    else:
        logging.info("Archivo de configuración no encontrado, usando valores por defecto")
    
    return default_config

# Contenido de la aplicación

# Metadatos
APP_TITLE = "CamTrapFlow"
VERSION = "1.1.0"
DATE = "2026"

APP_DESC = (
    "Suite de escritorio para preparar, estandarizar y explorar datos de cámaras "
    "trampa mediante un flujo reproducible orientado a Wildlife Insights y Camtrap DP."
)

NOTE_TEXT = (
    "Seleccione el módulo que corresponda a su etapa de trabajo. Cada herramienta "
    "se abre de manera independiente y CamTrapFlow confirma cuándo su ventana está lista."
)

# Configuración de módulos - cada entrada define una herramienta
MODULES = [
    {
        "number": "01",
        "title": "Img2WI",
        "flow": "Videos de cámaras trampa  →  imágenes para Wildlife Insights",
        "desc":  "Extrae imágenes de lotes de videos con intervalos configurables y conserva la información temporal requerida para la carga.",
        "exe":   "Img2WI.exe",
        "btn":   "Abrir Img2WI",
        "stage": "PREPARAR",
        "accent": "#E68A2E",
        "loading_info": {
            "label": "01",
            "desc": "Herramienta de extracción de imágenes desde videos",
            "name": "Img2WI"
        }
    },
    {
        "number": "02",
        "title": "WI2CamtrapDP",
        "flow": "Proyecto de Wildlife Insights  →  Camtrap Data Package",
        "desc":  "Convierte la exportación de un único proyecto, valida sus datos y genera un paquete estandarizado listo para revisión y publicación.",
        "exe":   "WI2CamtrapDP.exe",
        "btn":   "Abrir WI2CamtrapDP",
        "stage": "ESTANDARIZAR",
        "accent": "#2A9D8F",
        "loading_info": {
            "label": "02",
            "desc": "Convertidor a formato Camtrap Data Package",
            "name": "WI2CamtrapDP"
        }
    },
    {
        "number": "03",
        "title": "WIsualization",
        "flow": "Proyecto o iniciativa de Wildlife Insights  →  análisis visual",
        "desc":  "Resume la calidad de los datos y genera visualizaciones interactivas, filtros temporales y descargas específicas para cada gráfica.",
        "exe":   "WIsualization.exe",
        "btn":   "Abrir WIsualization",
        "stage": "ANALIZAR",
        "accent": "#6A4C93",
        "loading_info": {
            "label": "03",
            "desc": "Generador de visualizaciones y análisis",
            "name": "WIsualization"
        }
    },
]

CITATION = (
    "Acevedo, C. C., & Diaz-Pulido, A. (2026). CamTrapFlow (CTF) Herramienta de "
    "trabajo de escritorio, abierto y reproducible, para procesar y analizar datos "
    "de biodiversidad obtenidos por fototrampeo (v1.1.0) [Software]. Red OTUS, "
    "Instituto de Investigación de Recursos Biológicos Alexander von Humboldt."
)

# Componentes de interfaz

def scaled_photo(path: Path, target_h: int) -> tk.PhotoImage | None:
    """Carga un PNG y lo reduce por factores enteros cuando supera la altura objetivo."""
    if not path.exists():
        logging.warning(f"Imagen no encontrada: {path}")
        return None
    try:
        img = tk.PhotoImage(file=str(path))
        h = img.height()
        if h > target_h:
            factor = max(1, round(h / target_h))
            img = img.subsample(factor, factor)
            logging.debug(f"Imagen escalada: {path} (factor: {factor})")
        else:
            logging.debug(f"Imagen cargada sin escalar: {path}")
        return img
    except tk.TclError as e:
        logging.error(f"Error al cargar imagen {path}: {e}")
        return None
    except Exception as e:
        logging.error(f"Error inesperado al cargar imagen {path}: {e}")
        return None

def create_rich_text_label(parent, text, style_name, wraplength=None, justify="left"):
    """Crea una etiqueta de texto plano a partir de texto con negritas en Markdown."""
    import re
    
    clean_text = re.sub(r'\*\*([^*]+)\*\*', r'\1', text)
    
    label = ttk.Label(parent,
                     text=clean_text,
                     style=style_name,
                     wraplength=wraplength if wraplength else 800,
                     justify=justify)
    
    return label

def create_styled_button(parent, text, command, colors):
    """Crea un botón con la paleta del launcher y realce al pasar el puntero."""
    btn = tk.Button(parent,
                   text=text,
                   font=("Segoe UI", 10, "bold"),
                   bg=colors['button_bg'],
                   fg='white',
                   activebackground=colors['primary_light'],
                   activeforeground='white',
                   disabledforeground='#6C757D',
                   relief="flat",
                   borderwidth=0,
                   width=18,
                   height=1,
                   cursor="hand2",
                   command=command)
    
    def on_enter(e):
        if btn['state'] != 'disabled':
            btn.configure(bg=colors['primary_light'], relief="flat")
    
    def on_leave(e):
        if btn['state'] != 'disabled':
            btn.configure(bg=colors['button_bg'], relief="flat")
    
    def on_press(e):
        if btn['state'] != 'disabled':
            btn.configure(relief="flat")
    
    def on_release(e):
        if btn['state'] != 'disabled':
            btn.configure(relief="flat")
    
    btn.bind("<Enter>", on_enter)
    btn.bind("<Leave>", on_leave)
    btn.bind("<Button-1>", on_press)
    btn.bind("<ButtonRelease-1>", on_release)
    
    return btn

def make_simple_card(parent, module_data, colors, on_click, inspection):
    """
    Crea una tarjeta compacta con flujo, versión y disponibilidad verificadas.
    
    Args:
        parent: Widget padre
        module_data: Dict con info del módulo (title, desc, btn)
        colors: Paleta de colores
        on_click: Función al hacer clic en botón
    
    Returns:
        tuple: (card_frame, desc_label, button, available)
    """
    available = bool(inspection and inspection.available)
    card = tk.Frame(
        parent,
        bg=colors["surface"],
        highlightbackground=colors["border"],
        highlightcolor=colors["border"],
        highlightthickness=1,
        bd=0,
    )

    tk.Frame(card, width=5, bg=module_data.get("accent", colors["primary"])).pack(
        side="left", fill="y"
    )

    badge = tk.Label(
        card,
        text=module_data["number"],
        width=3,
        height=2,
        bg=module_data.get("accent", colors["primary"]),
        fg="white",
        font=("Segoe UI", 13, "bold"),
    )
    badge.pack(side="left", padx=(14, 12), pady=14)

    content = tk.Frame(card, bg=colors["surface"])
    content.pack(side="left", fill="both", expand=True, pady=10)

    title_row = tk.Frame(content, bg=colors["surface"])
    title_row.pack(fill="x")
    tk.Label(
        title_row,
        text=module_data["title"],
        bg=colors["surface"],
        fg=colors["primary_dark"],
        font=("Segoe UI", 12, "bold"),
    ).pack(side="left")

    version = inspection.observed_version if inspection else "—"
    tk.Label(
        title_row,
        text=f"v{version}",
        bg="#E7F2F5" if available else "#F1F3F4",
        fg=colors["primary"] if available else colors["text_secondary"],
        font=("Segoe UI", 8, "bold"),
        padx=7,
        pady=2,
    ).pack(side="left", padx=(9, 0))
    tk.Label(
        title_row,
        text=module_data.get("stage", "MÓDULO"),
        bg="#F2F6F7",
        fg=colors["text_secondary"],
        font=("Segoe UI", 7, "bold"),
        padx=7,
        pady=2,
    ).pack(side="left", padx=(6, 0))

    tk.Label(
        content,
        text=module_data["flow"],
        bg=colors["surface"],
        fg=colors["primary"],
        font=("Segoe UI", 8, "bold"),
        anchor="w",
    ).pack(fill="x", pady=(2, 1))

    desc_label = tk.Label(
        content,
        text=module_data["desc"],
        bg=colors["surface"],
        fg=colors["text_secondary"],
        font=("Segoe UI", 9),
        anchor="w",
        justify="left",
        wraplength=720,
    )
    desc_label.pack(fill="x")

    status_text = (
        f"●  Disponible · versión {version} verificada"
        if available
        else f"●  No disponible · {inspection.error if inspection else 'sin información'}"
    )
    tk.Label(
        content,
        text=status_text,
        bg=colors["surface"],
        fg=colors["success"] if available else colors["error"],
        font=("Segoe UI", 8),
        anchor="w",
    ).pack(fill="x", pady=(3, 0))

    actions = tk.Frame(card, bg=colors["surface"])
    actions.pack(side="right", padx=(12, 14), pady=12)
    btn = create_styled_button(actions, module_data["btn"], on_click, colors)
    btn.configure(state="normal" if available else "disabled")
    btn.pack(anchor="e")

    return card, desc_label, btn, available

# Diálogo de carga

class LoadingDialog(tk.Toplevel):
    """Muestra el estado de apertura de un módulo en un diálogo modal."""
    
    def __init__(self, parent, message="Abriendo módulo…", module_info=None):
        super().__init__(parent)
        self.title("Cargando CamTrapFlow")
        self.message = message
        self.module_info = module_info or {}
        
        # Heredar iconos del padre
        try:
            ico = resource_path("assets", "icon.ico")
            if ico.exists():
                self.iconbitmap(str(ico))
        except tk.TclError as e:
            logging.warning(f"Error al establecer iconos del diálogo: {e}")
        except Exception as e:
            logging.error(f"Error inesperado con iconos del diálogo: {e}")

        self.resizable(False, False)
        self.configure(bg="#f8f9fa")
        self.transient(parent)
        self.grab_set()

        main_frame = tk.Frame(self, bg="#f8f9fa", padx=28, pady=22)
        main_frame.pack(fill="both", expand=True)

        # Identificador del módulo, independiente de fuentes con emojis.
        if self.module_info.get("label"):
            icon_label = tk.Label(
                main_frame, 
                text=self.module_info["label"],
                font=("Segoe UI", 14, "bold"),
                bg="#17657A",
                fg="white",
                padx=12,
                pady=7,
            )
            icon_label.pack(pady=(0, 12))

        # Mensaje principal
        self.main_label = tk.Label(
            main_frame, 
            text=message, 
            font=("Segoe UI", 12, "bold"),
            bg="#f8f9fa",
            fg="#2c3e50",
            wraplength=390,
            justify="center",
        )
        self.main_label.pack(pady=(0, 8))

        # Descripción del módulo
        if self.module_info.get("desc"):
            desc_label = tk.Label(
                main_frame,
                text=self.module_info["desc"],
                font=("Segoe UI", 9),
                bg="#f8f9fa",
                fg="#7f8c8d",
                wraplength=390,
                justify="center"
            )
            desc_label.pack(pady=(0, 16))

        self.pb = ttk.Progressbar(
            main_frame, 
            mode="indeterminate", 
            length=320
        )
        self.pb.pack(pady=(0, 12), padx=20, fill="x")
        
        # Mensaje de estado
        self.status_label = tk.Label(
            main_frame,
            text="Iniciando módulo, por favor espere...",
            font=("Segoe UI", 8),
            bg="#f8f9fa",
            fg="#607780",
            wraplength=390,
            justify="center",
        )
        self.status_label.pack()

        # Centrar sobre la ventana principal
        self.update_idletasks()
        requested_w = max(460, main_frame.winfo_reqwidth() + 24)
        requested_h = max(270, main_frame.winfo_reqheight() + 24)
        w, h = requested_w, requested_h
        x = parent.winfo_rootx() + (parent.winfo_width() - w) // 2
        y = parent.winfo_rooty() + (parent.winfo_height() - h) // 2
        self.geometry(f"{w}x{h}+{x}+{y}")
        
        self.pb.start(8)
        
    def update_message(self, new_message: str):
        """Actualiza mensaje principal del diálogo."""
        try:
            if hasattr(self, 'main_label'):
                try:
                    if self.main_label.winfo_exists():
                        self.main_label.configure(text=new_message)
                        logging.debug(f"Mensaje del diálogo actualizado: {new_message}")
                        self.update_idletasks()
                except tk.TclError:
                    logging.debug("Intento de actualizar mensaje en ventana cerrada")
        except Exception as e:
            logging.warning(f"Error al actualizar mensaje del diálogo: {e}")

    def update_status_message(self, new_message: str):
        """Presenta una observación real del proceso en curso."""
        try:
            if self.status_label.winfo_exists():
                self.status_label.configure(text=new_message)
                self.update_idletasks()
        except tk.TclError:
            logging.debug("Intento de actualizar el estado en una ventana cerrada")

    def close(self):
        """Cierra el diálogo y libera recursos."""
        try:
            self.pb.stop()
        except tk.TclError as e:
            logging.warning(f"Error al detener progress bar: {e}")
        except Exception as e:
            logging.error(f"Error inesperado al cerrar diálogo: {e}")
        
        try:
            self.grab_release()
            self.destroy()
        except tk.TclError as e:
            logging.warning(f"Error al cerrar ventana de diálogo: {e}")

# Lanzamiento de módulos

# Variables globales para gestión de estado
module_buttons: list[tuple[tk.Button, bool]] = []
module_text_labels: list[ttk.Label] = []
root: tk.Tk | None = None
desc_label: ttk.Label | None = None
cite_label: ttk.Label | None = None
launch_registry = LaunchRegistry()

def set_module_buttons_enabled(enabled: bool):
    """Habilita o deshabilita todos los botones de módulos."""
    state = "normal" if enabled else "disabled"
    action = "habilitando" if enabled else "deshabilitando"
    logging.debug(f"Botones de módulos: {action}")
    
    for button, available in module_buttons:
        try:
            button.configure(state=state if available else "disabled")
        except tk.TclError as e:
            logging.warning(f"Error al cambiar estado del botón: {e}")
        except Exception as e:
            logging.error(f"Error inesperado al cambiar estado del botón: {e}")

def lanzar(exe_name: str, human_name: str = "módulo", module_info: dict = None):
    """
    Lanza ejecutable de módulo con diálogo de carga.
    
    Args:
        exe_name: Nombre del ejecutable (ej: "Img2WI.exe")
        human_name: Nombre amigable para mensajes
        module_info: Dict con información del módulo (icon, desc, name)
    
    El diálogo se cierra cuando se detecta una ventana visible del proceso. También
    informa cierres prematuros y tiempos de espera agotados sin bloquear Tkinter.
    """
    config = load_config()
    launch_config = config.get("launch", {})
    timeout_seconds = max(
        5.0, float(launch_config.get("readiness_timeout_ms", 60000)) / 1000.0
    )
    poll_interval = max(100, int(launch_config.get("poll_interval_ms", 200)))
    logging.info(f"Iniciando lanzamiento de: {exe_name}")

    try:
        manifest_path = find_manifest()
        spec = next(
            item
            for item in load_module_specs(manifest_path)
            if item.target.casefold() == exe_name.casefold()
        )
    except (RuntimeConfigurationError, StopIteration) as error:
        logging.error("Configuración de suite no válida: %s", error)
        messagebox.showerror(
            "Configuración incompleta",
            f"No fue posible identificar {exe_name} en la instalación.\n\n{error}",
        )
        return

    inspection = inspect_module(spec, manifest_path)
    if not inspection.available:
        logging.error("Módulo no disponible: %s (%s)", inspection.path, inspection.error)
        messagebox.showerror(
            "Módulo no disponible",
            f"{spec.name} no está listo para ejecutarse.\n\n"
            f"{inspection.error}\n\nRuta revisada:\n{inspection.path}",
        )
        return

    active_monitor = launch_registry.active(spec.module_id)
    if active_monitor is not None:
        focus_window(active_monitor.window_handle)
        messagebox.showinfo(
            "Módulo ya abierto",
            f"{spec.name} ya se encuentra en ejecución. No se abrirá una segunda instancia.",
        )
        return

    module_name = module_info.get("name", human_name) if module_info else human_name
    loading_message = f"Abriendo {module_name}..."
    dlg = LoadingDialog(root, loading_message, module_info)
    set_module_buttons_enabled(False)
    logging.info(f"Mostrando diálogo de carga: {loading_message}")

    def _finish_dialog() -> None:
        try:
            dlg.close()
        finally:
            set_module_buttons_enabled(True)

    try:
        monitor = launch_registry.start(spec.module_id, inspection.path, timeout_seconds)
    except (OSError, subprocess.SubprocessError) as error:
        logging.exception("No fue posible iniciar %s", spec.name)
        _finish_dialog()
        messagebox.showerror(
            "No fue posible abrir el módulo",
            f"{spec.name} no pudo iniciarse.\n\nDetalle técnico: {error}",
        )
        return

    logging.info(
        "Proceso iniciado: módulo=%s versión=%s PID=%s ruta=%s",
        spec.name,
        inspection.observed_version,
        monitor.process.pid,
        inspection.path,
    )
    dlg.update_status_message(
        "Proceso iniciado. Esperando la ventana principal…"
    )

    def _poll_launch() -> None:
        try:
            update = monitor.poll()
        except Exception as error:
            logging.exception("Falló la supervisión del proceso %s", spec.name)
            _finish_dialog()
            messagebox.showerror(
                "No fue posible verificar el inicio",
                f"{spec.name} se inició, pero no fue posible comprobar su estado.\n\n{error}",
            )
            return

        if update.state is LaunchState.READY:
            logging.info(
                "Ventana lista: módulo=%s PID=%s tiempo=%.2fs HWND=%s",
                spec.name,
                update.pid,
                update.elapsed_seconds,
                update.window_handle,
            )
            dlg.update_message(f"{module_name} está listo")
            dlg.update_status_message(
                f"Ventana detectada en {update.elapsed_seconds:.1f} segundos."
            )
            root.after(350, _finish_dialog)
            return

        if update.state is LaunchState.EARLY_EXIT:
            logging.error(
                "Cierre prematuro: módulo=%s PID=%s código=%s tiempo=%.2fs",
                spec.name,
                update.pid,
                update.exit_code,
                update.elapsed_seconds,
            )
            _finish_dialog()
            messagebox.showerror(
                "El módulo se cerró durante el inicio",
                f"{spec.name} terminó antes de mostrar su ventana principal.\n\n"
                f"Código de salida: {update.exit_code}.\n"
                "Revise launcher.log para consultar el diagnóstico.",
            )
            return

        if update.state is LaunchState.TIMEOUT:
            logging.warning(
                "Tiempo de espera agotado: módulo=%s PID=%s tiempo=%.2fs",
                spec.name,
                update.pid,
                update.elapsed_seconds,
            )
            _finish_dialog()
            messagebox.showwarning(
                "El inicio está tardando más de lo esperado",
                f"{spec.name} continúa ejecutándose, pero CamTrapFlow no pudo confirmar "
                f"su ventana después de {update.elapsed_seconds:.0f} segundos.\n\n"
                "Espere unos instantes y revise la barra de tareas antes de intentarlo de nuevo.",
            )
            return

        dlg.update_status_message(
            "Iniciando el módulo. "
            f"Tiempo transcurrido: {update.elapsed_seconds:.1f} s."
        )
        root.after(poll_interval, _poll_launch)

    root.after(poll_interval, _poll_launch)

# Ventana principal

def main():
    """Construye la interfaz, verifica los módulos e inicia Tk."""
    if sys.platform == "win32":
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(
            "InstitutoHumboldt.CamTrapFlow.Launcher"
        )
    enable_windows_dpi_awareness()
    setup_logging()
    
    resources_ok, missing = validate_resources()
    if not resources_ok:
        logging.warning(f"Algunos recursos no están disponibles: {missing}")
    
    config = load_config()
    window_config = config.get("window", {})
    
    # Inicialización de estado global
    global root, module_buttons, module_text_labels
    module_buttons = []
    module_text_labels = []
    
    root = tk.Tk()
    root.title(APP_TITLE)
    
    colors = setup_ttk_styles()
    root.configure(bg=colors['background'])

    # Icono de la ventana
    try:
        ico = resource_path("assets", "icon.ico")
        if ico.exists():
            root.iconbitmap(default=str(ico))
            logging.debug("Icono .ico establecido")
    except Exception as e:
        logging.warning(f"Error al establecer icono: {e}")

    try:
        manifest_path = find_manifest()
        inspections = {
            item.spec.target: item
            for item in (
                inspect_module(spec, manifest_path)
                for spec in load_module_specs(manifest_path)
            )
        }
    except RuntimeConfigurationError as error:
        logging.error("No fue posible verificar los módulos: %s", error)
        inspections = {}

    # El lienzo permite conservar la composición cuando Windows aumenta la escala.
    canvas = tk.Canvas(root, bg=colors["background"], highlightthickness=0)
    vertical_scroll = ttk.Scrollbar(root, orient="vertical", command=canvas.yview)
    canvas.configure(yscrollcommand=vertical_scroll.set)
    canvas.pack(side="left", fill="both", expand=True)
    vertical_scroll.pack(side="right", fill="y")
    main_frame = tk.Frame(canvas, bg=colors["background"], padx=12, pady=10)
    content_window = canvas.create_window((0, 0), window=main_frame, anchor="nw")

    def update_scroll_region(_event=None) -> None:
        canvas.configure(scrollregion=canvas.bbox("all"))

    def resize_content(event) -> None:
        main_frame.update_idletasks()
        content_height = max(event.height, main_frame.winfo_reqheight())
        canvas.itemconfigure(
            content_window,
            width=event.width,
            height=content_height,
        )
        wrap = max(360, event.width - 430)
        for label in module_text_labels:
            label.configure(wraplength=wrap)
        update_scroll_region()

    main_frame.bind("<Configure>", update_scroll_region)
    canvas.bind("<Configure>", resize_content)
    canvas.bind_all(
        "<MouseWheel>",
        lambda event: canvas.yview_scroll(int(-event.delta / 120), "units"),
    )

    header_frame = tk.Frame(
        main_frame,
        bg=colors["surface"],
        highlightbackground=colors["border"],
        highlightthickness=1,
    )
    header_frame.pack(fill="x", pady=(0, 7))

    brand_mark = tk.Label(
        header_frame,
        text="CTF",
        bg=colors["primary"],
        fg="white",
        font=("Segoe UI", 13, "bold"),
        padx=12,
        pady=9,
    )
    brand_mark.pack(side="left", padx=(14, 12), pady=10)

    brand_text = tk.Frame(header_frame, bg=colors["surface"])
    brand_text.pack(side="left", fill="x", expand=True, pady=8)
    tk.Label(
        brand_text,
        text="CamTrapFlow",
        bg=colors["surface"],
        fg=colors["primary_dark"],
        font=("Segoe UI", 18, "bold"),
        anchor="w",
    ).pack(fill="x")
    tk.Label(
        brand_text,
        text=APP_DESC,
        bg=colors["surface"],
        fg=colors["text_secondary"],
        font=("Segoe UI", 9),
        anchor="w",
    ).pack(fill="x")

    tk.Label(
        header_frame,
        text=f"v{VERSION}  ·  {DATE}",
        bg=colors["primary"],
        fg="white",
        font=("Segoe UI", 9, "bold"),
        padx=11,
        pady=7,
    ).pack(side="right", padx=14)

    flow_frame = tk.Frame(main_frame, bg="#E7F2F5", height=34)
    flow_frame.pack(fill="x", pady=(0, 7))
    flow_frame.pack_propagate(False)
    tk.Label(
        flow_frame,
        text=(
            "1  Prepare imágenes     ›     2  Estandarice datos     ›     "
            "3  Explore y descargue resultados"
        ),
        bg="#E7F2F5",
        fg=colors["primary_dark"],
        font=("Segoe UI", 9),
    ).pack(expand=True)

    info_frame = tk.Frame(
        main_frame,
        bg="#F8FBFC",
        highlightbackground=colors["border"],
        highlightthickness=1,
    )
    info_frame.pack(fill="x", pady=(0, 7))
    info_frame.grid_columnconfigure(1, weight=1)
    tk.Frame(info_frame, width=4, bg=colors["primary_light"]).grid(
        row=0, column=0, sticky="ns"
    )
    tk.Label(
        info_frame,
        text="Elija la herramienta que corresponda a su etapa de trabajo",
        bg="#F8FBFC",
        fg=colors["primary_dark"],
        font=("Segoe UI", 10, "bold"),
        anchor="w",
    ).grid(row=0, column=1, sticky="ew", padx=12, pady=(7, 0))
    tk.Label(
        info_frame,
        text=NOTE_TEXT,
        bg="#F8FBFC",
        fg=colors["text_secondary"],
        font=("Segoe UI", 8),
        anchor="w",
    ).grid(row=1, column=1, sticky="ew", padx=12, pady=(0, 7))

    modules_frame = tk.Frame(main_frame, bg=colors["background"])
    modules_frame.pack(fill="both", expand=True)
    heading_row = tk.Frame(modules_frame, bg=colors["background"])
    heading_row.pack(fill="x", pady=(0, 3))
    tk.Label(
        heading_row,
        text="Módulos de la suite",
        bg=colors["background"],
        fg=colors["primary_dark"],
        font=("Segoe UI", 10, "bold"),
    ).pack(side="left", padx=2)
    available_count = sum(item.available for item in inspections.values())
    tk.Label(
        heading_row,
        text=f"{available_count} de {len(MODULES)} disponibles",
        bg=colors["background"],
        fg=colors["success"] if available_count == len(MODULES) else colors["error"],
        font=("Segoe UI", 8, "bold"),
    ).pack(side="right", padx=2)

    for module_data in MODULES:
        inspection = inspections.get(module_data["exe"])
        card, text_label, button, available = make_simple_card(
            modules_frame,
            module_data,
            colors,
            on_click=lambda e=module_data["exe"], t=module_data["title"], info=module_data.get("loading_info", {}): lanzar(e, t, info),
            inspection=inspection,
        )
        card.pack(fill="x", pady=3)
        module_buttons.append((button, available))
        module_text_labels.append(text_label)

    footer_frame = tk.Frame(main_frame, bg=colors["background"])
    footer_frame.pack(fill="x", pady=(5, 0))
    ttk.Separator(footer_frame, orient="horizontal").pack(fill="x", pady=(0, 4))

    footer_content = tk.Frame(footer_frame, bg=colors["background"])
    footer_content.pack(fill="x")
    footer_content.grid_columnconfigure(1, weight=1)
    # Variante recortada y remuestreada con Lanczos para evitar el pixelado que
    # produce ``PhotoImage.subsample`` sobre el logotipo institucional.
    footer_logo = scaled_photo(
        resource_path("assets", "logo_humboldt_footer.png"), 96
    )
    if footer_logo:
        logo_label = tk.Label(footer_content, image=footer_logo, bg=colors["background"])
        logo_label.image = footer_logo
        logo_label.grid(row=0, column=0, sticky="nw", padx=(2, 10), pady=2)
    citation_label = tk.Label(
        footer_content,
        text=f"Cita sugerida: {CITATION}",
        bg=colors["background"],
        fg=colors["text_secondary"],
        font=("Segoe UI", 10),
        justify="left",
        anchor="w",
        width=1,
        wraplength=700,
    )
    citation_label.grid(row=0, column=1, sticky="nsew", pady=2)

    def copy_citation():
        root.clipboard_clear()
        root.clipboard_append(CITATION)
        root.update_idletasks()
        copy_citation_button.configure(text="Cita copiada")
        root.after(1800, lambda: copy_citation_button.configure(text="Copiar cita"))

    footer_actions = tk.Frame(footer_content, bg=colors["background"])
    footer_actions.grid(row=0, column=2, sticky="ne", padx=(12, 2))

    copy_citation_button = tk.Button(
        footer_actions,
        text="Copiar cita",
        command=copy_citation,
        font=("Segoe UI", 8),
        bg=colors["background"],
        fg=colors["primary"],
        activebackground=colors["surface"],
        activeforeground=colors["primary_dark"],
        relief="solid",
        borderwidth=1,
        padx=10,
        pady=4,
        cursor="hand2",
    )
    copy_citation_button.pack(fill="x")
    ttk.Button(
        footer_actions,
        text="Licencia de CamTrapFlow",
        command=lambda: show_license(root),
    ).pack(fill="x", pady=(4, 0))

    def resize_footer(event=None) -> None:
        """Reserva el ancho de las acciones y ajusta la cita sin recortarlas."""
        footer_content.update_idletasks()
        available = (
            footer_content.winfo_width()
            - footer_actions.winfo_reqwidth()
            - (footer_logo.width() if footer_logo else 0)
            - 48
        )
        citation_label.configure(wraplength=max(260, available))

    footer_content.bind("<Configure>", resize_footer)
    root.after_idle(resize_footer)

    # Configuración de ventana
    w = window_config.get("default_width", 980)
    h = window_config.get("default_height", 720)
    min_w = window_config.get("min_width", 860)
    min_h = window_config.get("min_height", 640)
    
    root.update_idletasks()
    sw, sh = root.winfo_screenwidth(), root.winfo_screenheight()
    w = min(w, max(900, sw - 40))
    h = min(h, max(620, sh - 80))
    min_w = min(min_w, w)
    min_h = min(min_h, h)
    root.geometry(f"{w}x{h}")
    root.minsize(min_w, min_h)

    # Centrar dentro del área útil sin cortar el pie.
    x = int((sw - w) / 2)
    y = max(10, int((sh - h) / 2.3))
    root.geometry(f"+{x}+{y}")
    if sys.platform == "win32":
        root.state("zoomed")
        if ico.is_file():
            set_windows_window_icon(root, ico)
    
    logging.info(f"Ventana configurada: {w}x{h} en posición ({x}, {y})")
    logging.info("Iniciando bucle principal de la aplicación")
    
    root.mainloop()
    
    logging.info("Aplicación cerrada")


if __name__ == "__main__":
    main()
