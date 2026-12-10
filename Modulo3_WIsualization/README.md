# WIsualization - Module 3 of CamTrapFlow

**Statistical analysis and scientific visualization of camera-trap data**

![License](https://img.shields.io/badge/license-GPL--3.0--or--later-blue.svg)
![Python](https://img.shields.io/badge/python-3.12%2B-blue.svg)
![Part of](https://img.shields.io/badge/part%20of-CamTrapFlow%20v1.1.0-success.svg)

**English** | [Español](#wisualization---módulo-3-de-camtrapflow)

*Part of [CamTrapFlow (CTF) 1.1.0](../README.md) · 5 December 2026*

---

## Overview

WIsualization is the analysis and visualization stage of CamTrapFlow. It provides a graphical interface (PyQt5) to explore Wildlife Insights data and produce scientific figures with matplotlib, supporting quality control and interpretation before publication.

It reads the original Wildlife Insights export ZIP (project or initiative); it does not process Camtrap DP packages.

Initiative exports are consolidated during loading. The interface then requires the
user to select one project at a time; charts never mix records from every project in
the initiative. The quality engine quarantines invalid timestamps or taxa (including
`No CV Result`), missing deployments, invalid deployment periods, captures outside
their deployment period and true duplicate observations. The remaining data stay
available and the interface reports the included and excluded totals by reason.

### Visualizations

- Species accumulation, with observed richness and incidence-based sample coverage.
- Sampling-station operating periods and daily presence, with a consistent color
  per station. Each figure shows up to 15 stations.
- Observed occupancy: sampling stations with detections divided by active stations.
- Hourly activity patterns based on independent records.
- Mean daily diurnality, using 06:00-17:59 as the daytime period.
- Relative abundance index (RAI), expressed as records per 100 camera-trap nights.
  Effort is the sum of the differences between the end and start dates of each
  deployment in the analysis period.

Figures can be exported as PNG, PDF, SVG or JPG. Save dialogs suggest Downloads,
with Documents as a fallback, and allow a different location.

The species-accumulation summary reports coverage for the full filtered period. It
counts a species once per operating day of each deployment and includes operating
days with zero detections in the effort. The CSV includes the coverage percentage,
number of sampling units, total incidences, and the number of species detected in
exactly one or two units. References: [Chao & Jost (2012)](https://doi.org/10.1890/11-1952.1)
and [Chao et al. (2014)](https://doi.org/10.1890/13-0133.1).

Every visualization starts with the complete available period. The user can then
choose an exclusive year or inclusive date range. Taxonomic charts use a searchable
species dialog that can show all species, mammals or birds. Every analytical table
uses the same Excel-friendly CSV convention: UTF-8 with BOM, semicolon delimiter,
comma decimal mark, ISO dates and no index column. The CSV button exports all data
available for the visualization in the active project, regardless of the filters or
display limits applied to the chart. CSV remains the primary format
because it is open, compact and directly reusable in spreadsheet and scientific tools.

The methodological description sits below the chart selector. Suggested export
names identify the chart, project ID and project name, followed by the relevant
filters.

Occupancy, diurnality and RAI compare up to five seasons. When the project has no
season assignments, the application uses its entire operating period. The limits
come from the first start date and last end date of the validated deployments,
including days without detections. Use the project summary or the chart filters to
create, edit or restore seasons. Changes are kept in memory for the current session.
New or resized seasons must have unique names and non-overlapping dates.

The three seasonal metrics and activity patterns let users choose all records or
apply a 30-minute, 1-hour or 24-hour independence interval.

The interface opens maximized and follows a three-step workflow. A persistent status
card reports loading, warnings, errors and successful actions without relying on
modal messages for routine feedback. Its responsive and scroll-safe layout supports
Windows display scaling, including 150%. Data quality and operational indicators are
presented in a summary dialog. It exports the indicators and one row per
exclusion. The species ranking can also be downloaded as CSV with 30-minute
independent-record counts.

Large deployment timelines and daily-presence matrices are rendered with vectorized
operations. Bootstrap confidence intervals use a local fixed seed, making repeated
runs reproducible without changing the application's global random state.

---

## Requirements

**End users**
- Windows 10/11 (64-bit). No Python required (portable executable).

**Developers**
- Python 3.12+
- Dependencies: PyQt5 (≥5.15), pandas (≥2.0), matplotlib (≥3.8), scipy (≥1.11). See [`requirements.txt`](requirements.txt).

---

## Getting started

**Run the packaged application (recommended)**
1. Download the CamTrapFlow release package: see the [main README](../README.md).
2. Launch the visualization module (directly, or through the CamTrapFlow Launcher).

**Run from source**
```bash
# from the Modulo3_WIsualization/ folder
python -m venv .venv
.venv\Scripts\activate
python -m pip install --upgrade pip
python -m pip install --editable .
python run_gui.py                # or: python -m humboldt_viz
```

> Note: the internal Python package is named `humboldt_viz`; the product name is **WIsualization**.

**Visual Studio Code**
1. Open the repository's `CamTrapFlow-desarrollo.code-workspace` in Visual Studio Code.
2. Install the recommended Microsoft Python and Python Debugger extensions if prompted.
3. Press `F5` and select **Módulo 3: WIsualization**.

The workspace selects `.venv` automatically. Because the project is installed in
editable mode, changes under `src/` are used the next time the interface starts;
reinstallation is only required after changing project dependencies or metadata.

---

## Usage

1. Load the original Wildlife Insights export ZIP.
2. If the ZIP is an initiative, select one of its projects.
3. Review the included and excluded record counts.
4. Review the automatic data summary or download the species ranking.
5. Choose an analysis. Its default chart is generated automatically.
6. Apply the temporal, taxonomic and independence filters relevant to the analysis.
7. Export either the figure or its analytical CSV.

---

## Project structure

```
Modulo3_WIsualization/
├── src/humboldt_viz/
│   ├── __main__.py             # Entry point (python -m humboldt_viz)
│   ├── ui_main.py              # PyQt5 main interface
│   ├── season_dialogs.py       # Editar y seleccionar temporadas / Season controls
│   ├── dialogs.py              # Data summary and species-selection dialogs
│   ├── core/
│   │   ├── archive_loader.py   # Validated project/initiative loading
│   │   ├── io_detect.py        # File detection and reading
│   │   ├── quality.py          # Traceable data-quality rules
│   │   ├── ecological_metrics.py # Configurable independent-event metrics
│   │   ├── project_summary.py # Operational indicators and species ranking
│   │   ├── seasons.py          # Temporadas, fechas y eventos / Season definitions
│   │   ├── sampling_completeness.py # Cobertura de Chao y Jost / Sample coverage
│   │   ├── visualization_data.py # Common filters and exportable chart tables
│   │   └── plots_mpl.py        # matplotlib plots
│   └── resources/icons/        # Application and institutional icons
├── tests/                      # Functional checks with synthetic data
├── run_gui.py                  # Development launch script
├── WIsualization.spec          # Reproducible PyInstaller configuration
├── pyproject.toml
├── requirements.txt
├── requirements-build.txt
├── THIRD_PARTY_NOTICES.txt
├── LICENSE
└── README.md
```

## Build the executable

```bash
python -m pip install -r requirements-build.txt
python -m PyInstaller WIsualization.spec --clean --noconfirm
# output: dist/WIsualization.exe (GUI, no console)
```

The `WIsualization.spec` file bundles resources and the matplotlib/scipy
dependencies. Distribute the executable together with `LICENSE.txt` and
`THIRD_PARTY_NOTICES.txt`, which are copied into `dist/` for the validated build.

## Verification

From the module folder, run these checks with the shared environment.

```powershell
..\.venv\Scripts\python.exe tests/check_visualizations.py
..\.venv\Scripts\python.exe tests/check_filters_and_dialogs.py
```

The checks use synthetic data to verify plots, seasons, station filters,
dialogs and exclusion details.

## Third-party components

See the module-level [`THIRD_PARTY_NOTICES.txt`](THIRD_PARTY_NOTICES.txt) and
the repository-level [`THIRD_PARTY_NOTICES.txt`](../THIRD_PARTY_NOTICES.txt).

## License

CamTrapFlow is a free, publicly available tool: anyone may use, study, modify and redistribute it under the terms of the GPL v3. CamTrapFlow's own code is licensed under GNU GPL v3 or later. See [`LICENSE`](LICENSE).
The portable executable bundles the GPL distribution of PyQt5 and is therefore
distributed under GPL v3. See [`THIRD_PARTY_NOTICES.txt`](THIRD_PARTY_NOTICES.txt).

## How to cite

Acevedo, C. C., & Diaz-Pulido, A. (2026). *WIsualization: análisis y visualización de datos para proyectos de fototrampeo exportados de Wildlife Insights*. [Tercer módulo del aplicativo CamTrapFlow]. En: Acevedo, C. C., & Diaz-Pulido, A. (2026). CamTrapFlow (CTF) Herramienta de trabajo de escritorio, abierto y reproducible, para procesar y analizar datos de biodiversidad obtenidos por fototrampeo (v1.1.0) [Software]. Red OTUS, Instituto de Investigación de Recursos Biológicos Alexander von Humboldt.

## Authors

**Cristian C. Acevedo** - Lead developer. Bioengineer (Universidad de Antioquia), Data Scientist. ORCID: [0000-0002-7864-0775](https://orcid.org/0000-0002-7864-0775)
**Angélica Diaz-Pulido** - Co-author and scientific coordinator. Associate Researcher, Center for Socioecological Studies and Global Change, Knowledge Management Directorate, Alexander von Humboldt Biological Resources Research Institute. ORCID: [0000-0003-4166-4084](https://orcid.org/0000-0003-4166-4084)

---

<br>

# WIsualization - Módulo 3 de CamTrapFlow

**Análisis estadístico y visualización científica de datos de cámaras trampa**

[English](#wisualization---module-3-of-camtrapflow) | **Español**

*Parte de [CamTrapFlow (CTF) 1.1.0](../README.md) · 5 de diciembre de 2026*

---

## Descripción

WIsualization es la etapa de análisis y visualización de CamTrapFlow. Ofrece una interfaz gráfica (PyQt5) para explorar datos de Wildlife Insights y producir figuras científicas con matplotlib, apoyando el control de calidad y la interpretación antes de publicar.

Lee el archivo ZIP original exportado desde Wildlife Insights (proyecto o iniciativa); no procesa paquetes Camtrap DP.

Las exportaciones de iniciativa se consolidan durante la carga. Después, la interfaz
exige seleccionar un proyecto a la vez; ninguna gráfica mezcla los registros de todos
los proyectos de la iniciativa. El motor de calidad pone en cuarentena timestamps o
taxones inválidos (incluido `No CV Result`), deployments ausentes, periodos operativos
inválidos, capturas fuera de esos periodos y observaciones realmente duplicadas. Los
demás datos siguen disponibles y la interfaz informa los totales incluidos y excluidos
por motivo.

### Visualizaciones

- Curva de acumulación de especies, con riqueza observada y cobertura muestral por incidencias.
- Periodo operativo por estación, con un color consistente por estación
  y filtros para seleccionar las estaciones que se desean comparar.
- Presencia diaria por estación, superpuesta sobre el periodo operativo de cada cámara y con
  el color de su estación de muestreo.
- Ocupación observada por especie, calculada sobre las estaciones activas.
- Patrón de actividad por hora.
- Diurnalidad por especie, calculada como el promedio de los porcentajes diarios de
  registros entre las 06:00 y las 17:59.
- Índice de abundancia relativa (RAI): registros fotográficos independientes por cada
  100 trampas/noche. El esfuerzo suma la diferencia entre las fechas de fin e inicio
  de cada evento de muestreo dentro del periodo analizado. Un evento que inicia y
  termina el mismo día aporta cero noches.

Las figuras se pueden exportar como PNG, PDF, SVG o JPG. Los cuadros de guardado
proponen Descargas y permiten elegir otra ubicación. Si Descargas no está
disponible, proponen Documentos.
Periodo operativo y presencia diaria muestran hasta 15 estaciones. Si no selecciona
ninguna, se usan las primeras estaciones activas del periodo en orden alfabético.

El recuadro de la curva de acumulación presenta la cobertura del periodo filtrado.
Cada día operativo de un evento de muestreo es una unidad de esfuerzo. Una especie
cuenta una vez por unidad y los días operativos sin detecciones también cuentan
para el esfuerzo. El estimador usa el total de incidencias y las especies detectadas
en exactamente una o dos unidades. Estos valores y el porcentaje estimado se
incluyen en el CSV como indicadores del periodo completo. Si hay menos de dos
unidades o menos de dos incidencias, se muestra «N/D».
[Chao y Jost (2012)](https://doi.org/10.1890/11-1952.1) y
[Chao et al. (2014)](https://doi.org/10.1890/13-0133.1).

Cada visualización inicia con todo el periodo disponible. Después, el usuario puede
elegir de forma excluyente un año o un rango de fechas inclusivo. Los análisis
taxonómicos disponen de una ventana de búsqueda que permite mostrar todas las
especies, solo mamíferos o solo aves. Todas las tablas analíticas usan la misma
convención CSV compatible con Excel en español: UTF-8 con BOM, separador de punto y
coma, coma decimal, fechas ISO y sin columna de índice. Se conserva CSV como formato
principal porque es abierto, liviano y reutilizable tanto en hojas de cálculo como en
herramientas científicas. El botón «Exportar datos (CSV)…» descarga todos los datos
disponibles para la visualización en el proyecto activo, sin importar los filtros o
los límites de visualización aplicados a la gráfica.

La explicación metodológica se presenta entre el selector de visualización y los
botones de generación. Los nombres sugeridos de las exportaciones identifican la
gráfica, el ID y el nombre del proyecto, seguidos de los filtros pertinentes.

Ocupación, diurnalidad y RAI permiten comparar hasta cinco temporadas. Si el proyecto
carece de temporadas, la aplicación usa todo el periodo operativo. Sus límites son
la primera fecha de inicio y la última fecha de cierre de los eventos validados,
incluidos los días sin detecciones. El resumen y los filtros de la gráfica permiten
crear, editar o restaurar temporadas. Los ajustes se conservan en memoria durante la
sesión. Los rangos nuevos o modificados deben tener nombres únicos y fechas que
no se superpongan. Al editar una temporada de origen se conserva su asignación de
eventos y se recorta su operación al rango elegido.

Las tres métricas por temporada y el patrón de actividad permiten usar todos los
registros o aplicar un intervalo de independencia de 30 minutos, 1 hora o 24 horas.
La ocupación agrupa los eventos por el nombre de la estación y utiliza su
identificador cuando la exportación carece de ese nombre.

La interfaz se abre maximizada y organiza el trabajo en tres pasos. Una tarjeta de
estado persistente comunica la carga, las advertencias, los errores y las acciones
completadas sin depender de ventanas modales para la retroalimentación cotidiana. El
diseño responsivo y desplazable admite el escalado de pantalla de Windows, incluido
150 %. El resumen permite descargar los indicadores y el detalle con una fila por
exclusión. El resumen de especies se exporta en CSV e incluye los registros
independientes calculados con un intervalo de 30 minutos.

Las líneas temporales de muchos deployments y las matrices de presencia se generan
con operaciones vectorizadas. Los intervalos bootstrap emplean una semilla local
fija, por lo que son reproducibles y no alteran el estado aleatorio global de la
aplicación.

---

## Requisitos

**Usuarios finales**
- Windows 10/11 (64 bits). No requiere Python (ejecutable portable).

**Desarrolladores**
- Python 3.12+
- Dependencias: PyQt5 (≥5.15), pandas (≥2.0), matplotlib (≥3.8), scipy (≥1.11). Ver [`requirements.txt`](requirements.txt).

---

## Inicio rápido

**Ejecutar la aplicación empaquetada (recomendado)**
1. Descarga el paquete de la versión de CamTrapFlow: ver el [README principal](../README.md).
2. Ejecuta el módulo de visualización (directamente o desde el CamTrapFlow Launcher).

**Ejecutar desde el código fuente**
```bash
# desde la carpeta Modulo3_WIsualization/
python -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install --editable .
python run_gui.py                # o: python -m humboldt_viz
```

> Nota: el paquete interno de Python se llama `humboldt_viz`; el nombre del producto es **WIsualization**.

**Visual Studio Code**
1. Abra `CamTrapFlow-desarrollo.code-workspace` desde la raíz del repositorio en VS Code.
2. Instale las extensiones recomendadas **Python** y **Python Debugger** de Microsoft si VS Code lo solicita.
3. Presione `F5` y seleccione **Módulo 3: WIsualization**.

El espacio de trabajo selecciona automáticamente el intérprete de `.venv`. Como el
proyecto se instala en modo editable, los cambios realizados dentro de `src/` se
aplican al volver a iniciar la interfaz; solo debe reinstalarse el paquete cuando se
modifiquen sus dependencias o metadatos.

---

## Uso

1. Carga el ZIP original exportado desde Wildlife Insights.
2. Si el ZIP es una iniciativa, selecciona uno de sus proyectos.
3. Revisa la cantidad de registros incluidos y excluidos.
4. Revisa el resumen automático o descarga el ranking de especies.
5. Elige un análisis. La gráfica inicial se genera automáticamente.
6. Aplica los filtros temporales, taxonómicos y de independencia correspondientes.
7. Exporta la figura o, en CSV, todos los datos disponibles para esa visualización en el proyecto (sin filtros ni límites de pantalla).

---

## Estructura del proyecto

```
Modulo3_WIsualization/
├── src/humboldt_viz/
│   ├── __main__.py             # Punto de entrada (python -m humboldt_viz)
│   ├── ui_main.py              # Interfaz principal PyQt5
│   ├── season_dialogs.py       # Editar y seleccionar temporadas / Season controls
│   ├── dialogs.py              # Diálogos de resumen y selección de especies
│   ├── core/
│   │   ├── archive_loader.py   # Carga validada de proyectos e iniciativas
│   │   ├── io_detect.py        # Detección y lectura de archivos
│   │   ├── quality.py          # Reglas trazables de calidad de datos
│   │   ├── ecological_metrics.py # Métricas con independencia configurable
│   │   ├── project_summary.py # Indicadores y ranking de especies
│   │   ├── seasons.py          # Temporadas, fechas y eventos / Season definitions
│   │   ├── sampling_completeness.py # Cobertura de Chao y Jost / Sample coverage
│   │   ├── visualization_data.py # Filtros comunes y tablas exportables
│   │   └── plots_mpl.py        # Gráficos matplotlib
│   └── resources/icons/        # Iconos de la aplicación e institucionales
├── tests/                      # Pruebas funcionales con datos sintéticos
├── run_gui.py                  # Script de ejecución para desarrollo
├── WIsualization.spec          # Configuración reproducible de PyInstaller
├── pyproject.toml
├── requirements.txt
├── requirements-build.txt
├── THIRD_PARTY_NOTICES.txt
├── LICENSE
└── README.md
```

## Compilar el ejecutable

```bash
python -m pip install -r requirements-build.txt
python -m PyInstaller WIsualization.spec --clean --noconfirm
# salida: dist/WIsualization.exe (GUI, sin consola)
```

El archivo `WIsualization.spec` incluye los recursos y las dependencias de
matplotlib/scipy. El ejecutable debe distribuirse junto con `LICENSE.txt` y
`THIRD_PARTY_NOTICES.txt`, copiados en `dist/` para la compilación validada.

## Verificación

Desde la carpeta del módulo, ejecute estas pruebas con el entorno integrado.

```powershell
..\.venv\Scripts\python.exe tests/check_visualizations.py
..\.venv\Scripts\python.exe tests/check_filters_and_dialogs.py
```

Las pruebas usan datos sintéticos para comprobar las gráficas, temporadas,
filtros por estación, diálogos y detalles de exclusión.

## Componentes de terceros

Ver los avisos del [`THIRD_PARTY_NOTICES.txt`](THIRD_PARTY_NOTICES.txt) del módulo
y del [`THIRD_PARTY_NOTICES.txt`](../THIRD_PARTY_NOTICES.txt) del repositorio.

## Licencia

CamTrapFlow es una herramienta de uso público y gratuito: cualquier persona puede usarla, estudiarla, modificarla y redistribuirla bajo los términos de la GPL v3. El código propio de CamTrapFlow se distribuye bajo GNU GPL v3 o posterior. Consulte [`LICENSE`](LICENSE).
El ejecutable portable incorpora la distribución GPL de PyQt5 y, por ello, se
distribuye bajo GPL v3. Consulte [`THIRD_PARTY_NOTICES.txt`](THIRD_PARTY_NOTICES.txt).

## Cómo citar

Acevedo, C. C., & Diaz-Pulido, A. (2026). *WIsualization: análisis y visualización de datos para proyectos de fototrampeo exportados de Wildlife Insights*. [Tercer módulo del aplicativo CamTrapFlow]. En: Acevedo, C. C., & Diaz-Pulido, A. (2026). CamTrapFlow (CTF) Herramienta de trabajo de escritorio, abierto y reproducible, para procesar y analizar datos de biodiversidad obtenidos por fototrampeo (v1.1.0) [Software]. Red OTUS, Instituto de Investigación de Recursos Biológicos Alexander von Humboldt.

## Autoría

**Cristian C. Acevedo** - Desarrollador principal. Bioingeniero (Universidad de Antioquia), Data Scientist. ORCID: [0000-0002-7864-0775](https://orcid.org/0000-0002-7864-0775)
**Angélica Diaz-Pulido** - Coautora y coordinadora científica. Investigadora Adjunta, Centro de Estudios Socioecológicos y Cambio Global, Dirección de Conocimiento, Instituto de Investigación de Recursos Biológicos Alexander von Humboldt. ORCID: [0000-0003-4166-4084](https://orcid.org/0000-0003-4166-4084)

---

*Módulo 3 de la suite CamTrapFlow (CTF) - Instituto de Investigación de Recursos Biológicos Alexander von Humboldt.*
