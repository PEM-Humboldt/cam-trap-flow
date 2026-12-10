# Img2WI

Img2WI es el primer módulo de CamTrapFlow. Extrae imágenes JPEG de videos de cámaras trampa y registra su fecha de captura para preparar proyectos de Wildlife Insights.

## Uso en Windows

1. Abra CamTrapFlow y seleccione **Abrir Img2WI**.
2. Pulse **Seleccionar carpeta del proyecto…**. El selector empieza en Documentos y recuerda la última carpeta elegida mientras el módulo esté abierto. El módulo busca videos en la carpeta y sus subcarpetas.
3. Elija el **Intervalo entre imágenes**. Puede extraer una imagen cada 0,5; 1; 2; 3; 4 o 5 segundos. El valor recomendado es 1 segundo.
4. Pulse **Iniciar extracción** y revise el registro del proceso. Al finalizar, seleccione **Abrir carpeta de resultados**.

La salida se guarda junto a la carpeta de origen con el nombre `Img2WI_<proyecto>_<hora>_<fecha>`. Cada imagen incluye el nombre base del video, un consecutivo y la extensión de origen, por ejemplo, `cam01_000001_MP4.jpg`. Al cancelar, Img2WI intenta retirar la salida parcial y avisa si quedaron archivos. Revise el registro y las imágenes antes de cargarlas en Wildlife Insights.

### Formatos y fechas

- Se validaron MP4, MOV y AVI con videos de cámaras trampa. También se reconocen MKV, WMV, ASF, M4V y 3GP. Para estos formatos, la extracción depende de los códecs disponibles en FFmpeg y conviene comprobar las fechas con una muestra antes de procesar un lote.
- Si el video contiene una fecha de creación, Img2WI conserva la hora indicada en ese campo como hora local de cámara, sin convertirla de zona horaria. Cuando falta, estima el inicio a partir de la fecha de modificación del archivo menos la duración del video en segundos enteros. Si tampoco puede leer la duración, resta 29 segundos y registra una advertencia para revisión manual.
- La fecha de cada imagen se guarda en EXIF, incluidos los subsegundos. El cálculo usa los tiempos relativos que reporta FFmpeg. Si no se pueden asociar con las imágenes generadas, Img2WI aproxima el tiempo según el intervalo elegido y lo informa en el registro.

## Desarrollo, pruebas y compilación

Los siguientes comandos se ejecutan desde `Modulo1_Img2WI`. La compilación interna se verificó en Windows con Python 3.13 de 64 bits.

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m app.main
.\.venv\Scripts\python.exe -m unittest discover -s tests -p "test_*.py"
```

Para extraer imágenes desde el código, coloque `ffmpeg.exe` en `app/bin/` o use una instalación disponible en `PATH`. PyInstaller incorpora `app/bin/ffmpeg.exe` de forma predeterminada. Use `-FFmpegPath` para indicar el binario validado de distribución. La [guía de distribución](../docs/DISTRIBUCION_WINDOWS.md#ffmpeg-para-la-distribución) describe su compilación y validación.

```powershell
.\build.ps1
```

Si ya usa el entorno integrado de CamTrapFlow, ejecute `.\build.ps1 -PythonPath '..\.venv\Scripts\python.exe'`. El script actualiza `dist/Img2WI.exe`, su SHA-256 y `BUILD_INFO.txt` con la identificación de FFmpeg. Ese ejecutable se incorpora al launcher.

### Organización y validación

- `app/main.py` inicia Qt. `app/ui.py` gestiona la ventana y el procesamiento en segundo plano.
- `app/processor.py` coordina FFmpeg, determina las fechas de captura y escribe y verifica los metadatos EXIF.
- `tests/` cubre las reglas de procesamiento y los estados de la interfaz con datos de prueba reproducibles.
- Para verificar una compilación con videos de referencia, ejecute `python tests/validate_packaged_output.py "<carpeta_de_resultados>" <total_esperado>`. El script verifica el conteo y las fechas EXIF de salida.

## Licencia

CamTrapFlow es una herramienta de uso público y gratuito: cualquier persona puede usarla, estudiarla, modificarla y redistribuirla bajo los términos de la GPL v3. El código propio de CamTrapFlow se distribuye bajo la [GNU GPL v3 o posterior](../LICENSE). Consulte los [avisos de terceros](THIRD_PARTY_NOTICES.txt) para conocer los términos de PyQt5, FFmpeg y los demás componentes incorporados.

## Cita sugerida

Acevedo, C. C., & Diaz-Pulido, A. (2026). *Img2WI: extracción de imágenes desde videos de cámaras trampa para creación de proyectos de fototrampeo en Wildlife Insights*. [Primer módulo del aplicativo CamTrapFlow]. En: Acevedo, C. C., & Diaz-Pulido, A. (2026). CamTrapFlow (CTF) Herramienta de trabajo de escritorio, abierto y reproducible, para procesar y analizar datos de biodiversidad obtenidos por fototrampeo (v1.1.0) [Software]. Red OTUS, Instituto de Investigación de Recursos Biológicos Alexander von Humboldt.
