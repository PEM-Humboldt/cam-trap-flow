# Copyright (c) 2025-2026 Instituto de Investigación de Recursos Biológicos Alexander von Humboldt (Red OTUS).
# SPDX-License-Identifier: GPL-3.0-or-later

"""Verificación de renderizado, contenido y estados de la GUI del launcher."""

from __future__ import annotations

import sys
import tkinter as tk
from tkinter import ttk
from pathlib import Path


LAUNCHER_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(LAUNCHER_ROOT))

import Lanzador  # noqa: E402


def descendants(widget: tk.Misc):
    for child in widget.winfo_children():
        yield child
        yield from descendants(child)


def main() -> None:
    original_mainloop = tk.Tk.mainloop
    captured: dict[str, object] = {}

    def inspect_and_close(root: tk.Tk, *_args, **_kwargs) -> None:
        root.update()
        widgets = list(descendants(root))
        texts = [
            str(widget.cget("text"))
            for widget in widgets
            if "text" in widget.keys()
        ]
        buttons = [widget for widget in widgets if isinstance(widget, tk.Button)]
        module_buttons = [
            button for button in buttons
            if str(button.cget("text")).startswith("Abrir ")
        ]

        assert root.title() == "CamTrapFlow"
        assert root.winfo_width() >= 1000
        assert root.winfo_height() >= 640
        assert root.winfo_reqheight() <= root.winfo_height()
        assert any(isinstance(widget, ttk.Scrollbar) for widget in widgets)
        assert len(module_buttons) == 3
        assert all(str(button.cget("state")) == "normal" for button in module_buttons)
        assert "Licencias y código fuente" not in texts
        assert all(
            expected in texts
            for expected in ("Img2WI", "WI2CamtrapDP", "WIsualization")
        )
        assert "v1.1.0" in texts
        assert texts.count("v1.1.0") == 3
        assert "3 de 3 disponibles" in texts
        if sys.platform == "win32":
            import ctypes
            from ctypes import wintypes

            user32 = ctypes.windll.user32
            user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
            user32.GetAncestor.restype = wintypes.HWND
            user32.SendMessageW.argtypes = [
                wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM
            ]
            user32.SendMessageW.restype = wintypes.LPARAM
            hwnd = user32.GetAncestor(root.winfo_id(), 2)
            icons = tuple(user32.SendMessageW(hwnd, 0x007F, size, 0) for size in (0, 1, 2))
            assert any(icons), (hwnd, root.wm_frame())
            loading = Lanzador.LoadingDialog(root)
            root.update()
            assert tuple(user32.SendMessageW(hwnd, 0x007F, size, 0) for size in (0, 1, 2)) == icons
            loading.destroy()

        citation = next(text for text in texts if text.startswith("Cita sugerida:"))
        assert "Herramienta de trabajo de escritorio, abierto y reproducible" in citation
        copy_button = next(button for button in buttons if button.cget("text") == "Copiar cita")
        copy_button.invoke()
        assert "CamTrapFlow (CTF)" in root.clipboard_get()

        license_button = next(
            widget for widget in widgets if isinstance(widget, ttk.Button)
            and widget.cget("text") == "Licencia de CamTrapFlow"
        )
        license_button.invoke()
        root.update_idletasks()
        dialog = next(widget for widget in root.winfo_children() if isinstance(widget, tk.Toplevel))
        license_text = next(widget for widget in descendants(dialog) if isinstance(widget, tk.Text))
        notice = license_text.get("1.0", "end")
        assert "Instituto de Investigación de Recursos Biológicos" in notice
        assert "sin garantía" in notice
        assert "GNU GPL versión 3 o posterior" in notice
        assert "GNU GENERAL PUBLIC LICENSE" in notice
        dialog.destroy()

        captured["size"] = (root.winfo_width(), root.winfo_height())
        captured["required_height"] = root.winfo_reqheight()
        captured["widgets"] = len(widgets)
        root.destroy()

    tk.Tk.mainloop = inspect_and_close
    try:
        Lanzador.main()
    finally:
        tk.Tk.mainloop = original_mainloop

    assert captured
    print(
        "Verificación de la interfaz: interfaz adaptable, tres módulos "
        f"disponibles y pie visible; tamaño {captured['size']}, "
        f"alto requerido {captured['required_height']} px, "
        f"{captured['widgets']} componentes."
    )


if __name__ == "__main__":
    main()
