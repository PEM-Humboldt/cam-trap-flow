# CamTrapFlow

CamTrapFlow integra Img2WI, WI2CamtrapDP y WIsualization en una única aplicación de escritorio para Windows.

## Flujo de trabajo

1. **Img2WI:** extrae imágenes de videos de cámaras trampa para preparar proyectos en Wildlife Insights.
2. **WI2CamtrapDP:** convierte un proyecto exportado de Wildlife Insights a Camera Trap Data Package.
3. **WIsualization:** resume la calidad de los datos y genera análisis, visualizaciones y tablas descargables.

## Distribución

La suite se entrega en un único ejecutable, `CamTrapFlow.exe`. Al abrirlo, el launcher extrae temporalmente los tres módulos incluidos, comprueba el tamaño y la versión de los módulos y permite iniciar cada herramienta por separado.

No es necesario instalar Python ni copiar carpetas adicionales. Use el archivo descargado desde el enlace oficial del Instituto.

## Verificación de integridad

Cada versión publicada debe acompañarse de un archivo `.sha256.txt`. En PowerShell puede verificarse así:

```powershell
Get-FileHash .\CamTrapFlow.exe -Algorithm SHA256
```

El valor obtenido debe coincidir exactamente con el publicado por el Instituto Humboldt.

## Desarrollo y pruebas

El launcher usa Tkinter y PyInstaller. Genere los tres ejecutables en las carpetas `dist/` de sus módulos. Desde `Launcher_CamTrapFlow_CTF`, ejecute estos comandos con el entorno integrado de CamTrapFlow.

```powershell
..\.venv\Scripts\python.exe update_suite_manifest.py
..\.venv\Scripts\python.exe -m PyInstaller CamTrapFlow.spec --noconfirm
..\.venv\Scripts\python.exe tests/check_module_launch.py
..\.venv\Scripts\python.exe tests/check_gui_layout.py
..\.venv\Scripts\python.exe tests/check_module_windows.py --run
..\.venv\Scripts\python.exe tests/check_single_executable.py --run
```

`Lanzador.py` construye la interfaz. `launcher_runtime.py` localiza y verifica los binarios y observa su inicio. `CamTrapFlow.spec` verifica los SHA-256 de los módulos al compilar e integra los ejecutables, recursos y avisos de licencia. Si vuelve a compilar un módulo, actualice `suite_manifest.json` con el script antes de regenerar el launcher.

## Licencia y componentes

CamTrapFlow es una herramienta de uso público y gratuito: cualquier persona puede usarla, estudiarla, modificarla y redistribuirla bajo los términos de la GPL v3. El código propio de CamTrapFlow se distribuye bajo [GNU GPL v3 o posterior](../LICENSE). El ejecutable se distribuye bajo GNU GPL v3 por el uso de PyQt5. El botón **Licencia de CamTrapFlow** muestra los derechos de redistribución y el texto de la licencia. Los avisos y las fuentes correspondientes se ofrecen en la carpeta institucional de Google Drive de cada versión.

## Cita sugerida

Acevedo, C. C., & Diaz-Pulido, A. (2026). CamTrapFlow (CTF) Herramienta de trabajo de escritorio, abierto y reproducible, para procesar y analizar datos de biodiversidad obtenidos por fototrampeo (v1.1.0) [Software]. Red OTUS, Instituto de Investigación de Recursos Biológicos Alexander von Humboldt.
