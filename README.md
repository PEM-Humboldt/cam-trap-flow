# CamTrapFlow (CTF)

**An open, reproducible desktop workflow to mobilize camera-trap biodiversity data from Wildlife Insights to GBIF**

![License](https://img.shields.io/badge/license-GPL--3.0--or--later-blue.svg)
![Version](https://img.shields.io/badge/version-1.1.0-blue.svg)
![Camtrap DP](https://img.shields.io/badge/Camtrap%20DP-1.0.2-success.svg)
![Platform](https://img.shields.io/badge/platform-Windows%2010%2F11-lightgrey.svg)

**English** | [Español](#camtrapflow-ctf-1)

*Version 1.1.0*

---

## Overview

CamTrapFlow (CTF) is an open, reproducible, offline desktop suite that covers the complete camera-trap data lifecycle: from generating images out of video, to scientific standardization and validation, to ecological analysis and visualization, managed through a single graphical launcher.

It was developed for the **Alexander von Humboldt Biological Resources Research Institute** within **Red OTUS**, a Colombian network that promotes biodiversity recognition by connecting practitioners, institutions, and monitoring programs that use camera traps to support conservation action across the country.

Camera-trap monitoring is one of the most widespread methods for biodiversity assessment, yet a persistent bottleneck separates field observation from global biodiversity knowledge: turning raw records into standardized, publication-ready datasets is time-consuming and error-prone. CamTrapFlow addresses this by automating and accelerating standardization, reducing the errors of manual handling, and ensuring that it is always the original data producer who decides when and how their dataset reaches GBIF.

The suite runs locally on Windows as a portable application, requiring **no installation and no administrator privileges**, making it usable in field stations, protected-area offices, and academic institutions where technical resources and connectivity are limited.

### Key features

- Automated conversion of camera-trap videos into standardized, timestamped images.
- Conversion to **Camtrap Data Package (Camtrap DP) 1.0.2** for review and publication.
- Automated **Frictionless** validation and time-zone standardization.
- Ecological analysis and scientific visualization.
- Unified graphical launcher for centralized operation.
- Interoperability with **Wildlife Insights**, **GBIF**, and **SiB Colombia**.

---

## Modules

| Module | Name | Description | Docs |
| --- | --- | --- | --- |
| Module 1 | **Img2WI** | Converts camera-trap videos into organized, timestamped image sequences ready for upload and AI-assisted identification in Wildlife Insights. | [README](Modulo1_Img2WI/README.md) |
| Module 2 | **WI2CamtrapDP** | Converts a Wildlife Insights project into Camtrap DP 1.0.2 tables and metadata and validates the package with Frictionless. | [README](Modulo2_WI2CamtrapDP/README.md) |
| Module 3 | **WIsualization** | Statistical analysis and visualization: species-accumulation curves, activity patterns, deployment timelines, and presence/absence matrices. | [README](Modulo3_WIsualization/README.md) |
| Launcher | **CamTrapFlow Launcher** | Centralized graphical interface to run the three modules from a single entry point. | [README](Launcher_CamTrapFlow_CTF/README.md) |

---

## Workflow

1. **Img2WI** — convert camera-trap videos into individual, standardized images.
2. **Upload to Wildlife Insights** for AI-assisted taxonomic identification, then export the project as a ZIP.
3. **WI2CamtrapDP** — convert the Wildlife Insights export into a validated Camtrap DP package, ready for GBIF / SiB Colombia; a built-in email template helps request publication from the national node.
4. **WIsualization** — explore and communicate results (accumulation curves, activity, timelines, presence/absence).
5. **CamTrapFlow Launcher** — run the entire workflow from one graphical application.

Together, these modules take a monitoring team from raw camera-trap records to a validated, globally interoperable dataset without requiring a single line of code.

---

## Requirements

**End users**
- Windows 10/11 (64-bit)
- 4 GB RAM minimum (8 GB recommended)
- ~4 GB free disk space
- No Python required (portable executable)

**Developers**
- Python 3.13 (64-bit) for the shared development environment.
- Install the shared dependencies with `setup_dev_environment.ps1`.

---

## Getting started

**Run the packaged application (recommended)**
1. Obtain `CamTrapFlow.exe` and its SHA-256 file from the approved channel for the build you are testing.
2. Save it to a local folder and verify its SHA-256. The launcher contains all three modules.
3. Open `CamTrapFlow.exe` and select a module.

**Run from source**
1. Clone this repository.
2. Run `setup_dev_environment.ps1` from the repository root.
3. Open `CamTrapFlow-desarrollo.code-workspace` in VS Code or follow the module readmes. See the [Img2WI requirements for FFmpeg](Modulo1_Img2WI/README.md).

No cost or account is required to review or operate CamTrapFlow.

---

## Documentation
- The CamTrapFlow 1.1.0 user manual (ES) is distributed with the executable in the institutional download folder.
- Previous version: [CamTrapFlow User Manual v1.0 (PDF)](https://github.com/PEM-Humboldt/cam-trap-flow/releases/download/v1.0/CamTrapFlow_User_Manual_v1.0_ES.pdf)
- [Windows build and distribution guide](docs/DISTRIBUCION_WINDOWS.md)
- Module documentation: see the table above.

Related standards and platforms: [Camtrap DP](https://camtrap-dp.tdwg.org/) · [Wildlife Insights](https://www.wildlifeinsights.org/) · [GBIF](https://www.gbif.org/) · [SiB Colombia](https://biodiversidad.co/)

---

## Open source and licensing

CamTrapFlow is a free, publicly available tool: anyone may use, study, modify and redistribute it under the terms of the GPL v3. CamTrapFlow 1.1.0 source code is licensed under **GNU GPL v3 or later**. The Windows executable is distributed under GNU GPL v3 with PyQt5. See [`COPYRIGHT`](COPYRIGHT) and [`LICENSE`](LICENSE). Notices from previous editions are preserved in [`LICENSE-MIT-HISTORICA.txt`](LICENSE-MIT-HISTORICA.txt). Bundled components retain their own terms. See [`THIRD_PARTY_NOTICES.txt`](THIRD_PARTY_NOTICES.txt).

---

## How to cite

Acevedo, C. C., & Diaz-Pulido, A. (2026). *CamTrapFlow (CTF) Open and reproducible desktop tool for processing and analysing camera-trap biodiversity data* (v1.1.0) [Software]. Red OTUS, Alexander von Humboldt Biological Resources Research Institute.

See also [`CITATION.cff`](CITATION.cff).

---

## Authors

**Cristian C. Acevedo** — Lead developer.
Bioengineer (Universidad de Antioquia), Data Scientist.
ORCID: [0000-0002-7864-0775](https://orcid.org/0000-0002-7864-0775)

**Angélica Diaz-Pulido** — Co-author and scientific coordinator.
Associate Researcher, Center for Socioecological Studies and Global Change, Knowledge Management Directorate, Alexander von Humboldt Biological Resources Research Institute.
ORCID: [0000-0003-4166-4084](https://orcid.org/0000-0003-4166-4084)

**Institution:** Alexander von Humboldt Biological Resources Research Institute — Red OTUS, Colombia.

---

## Data policy

This repository does not version sensitive data, real field datasets, intermediate outputs of production projects, or large result files. Each module's README indicates where input data should be located, which folders are used for local outputs, and what must not be committed to Git.

---

<br>

# CamTrapFlow (CTF)

**Flujo de trabajo de escritorio, abierto y reproducible, para movilizar datos de biodiversidad de fototrampeo desde Wildlife Insights hacia GBIF**

[English](#camtrapflow-ctf) | **Español**

*Versión 1.1.0*

---

## Descripción

CamTrapFlow (CTF) es una suite de escritorio abierta, reproducible y de uso local que cubre el ciclo completo de los datos de fototrampeo: desde la generación de imágenes a partir de video, hasta la estandarización y validación científica, el análisis ecológico y la visualización, todo gestionado mediante un único lanzador gráfico.

Fue desarrollada para el **Instituto de Investigación de Recursos Biológicos Alexander von Humboldt** en el marco de la **Red OTUS**, una red colombiana que promueve el reconocimiento de la biodiversidad conectando a investigadores, instituciones y programas de monitoreo que usan cámaras trampa para apoyar la acción de conservación en todo el país.

El fototrampeo es uno de los métodos más extendidos para evaluar la biodiversidad, pero persiste un cuello de botella entre la observación en campo y el conocimiento global: convertir los registros crudos en conjuntos de datos estandarizados y listos para publicación consume mucho tiempo y es propenso a errores. CamTrapFlow lo resuelve automatizando y acelerando la estandarización, reduciendo los errores del manejo manual y garantizando que sea siempre el productor original de los datos quien decide cuándo y cómo su conjunto de datos llega a GBIF.

La suite se ejecuta localmente en Windows como una aplicación portable, **sin instalación ni privilegios de administrador**, lo que la hace utilizable en estaciones de campo, oficinas de áreas protegidas e instituciones académicas donde los recursos técnicos y la conectividad son limitados.

### Características principales

- Conversión automatizada de videos de cámaras trampa en imágenes estandarizadas y con marca temporal.
- Conversión a **Camtrap Data Package (Camtrap DP) 1.0.2** para revisión y publicación.
- Validación automática con **Frictionless** y estandarización de zona horaria.
- Análisis ecológico y visualización científica.
- Lanzador gráfico unificado para operación centralizada.
- Interoperabilidad con **Wildlife Insights**, **GBIF** y **SiB Colombia**.

---

## Módulos

| Módulo | Nombre | Descripción | Docs |
| --- | --- | --- | --- |
| Módulo 1 | **Img2WI** | Convierte videos de cámaras trampa en secuencias de imágenes organizadas y con marca temporal, listas para cargar e identificar con apoyo de IA en Wildlife Insights. | [README](Modulo1_Img2WI/README.md) |
| Módulo 2 | **WI2CamtrapDP** | Convierte un proyecto de Wildlife Insights a Camtrap DP 1.0.2 y valida las tablas y los metadatos con Frictionless. | [README](Modulo2_WI2CamtrapDP/README.md) |
| Módulo 3 | **WIsualization** | Análisis estadístico y visualización: curvas de acumulación de especies, patrones de actividad, líneas de tiempo de despliegues y matrices de presencia/ausencia. | [README](Modulo3_WIsualization/README.md) |
| Launcher | **CamTrapFlow Launcher** | Interfaz gráfica centralizada para ejecutar los tres módulos desde un único punto de acceso. | [README](Launcher_CamTrapFlow_CTF/README.md) |

---

## Flujo de trabajo

1. **Img2WI** — convierte los videos de cámaras trampa en imágenes individuales y estandarizadas.
2. **Carga en Wildlife Insights** para identificación taxonómica asistida por IA; luego se exporta el proyecto como ZIP.
3. **WI2CamtrapDP** — convierte la exportación de Wildlife Insights en un paquete Camtrap DP validado, listo para GBIF / SiB Colombia; una plantilla de correo integrada facilita solicitar la publicación al nodo nacional.
4. **WIsualization** — explora y comunica resultados (curvas de acumulación, actividad, líneas de tiempo, presencia/ausencia).
5. **CamTrapFlow Launcher** — ejecuta todo el flujo desde una sola aplicación gráfica.

En conjunto, estos módulos llevan a un equipo de monitoreo desde los registros crudos de cámaras trampa hasta un conjunto de datos validado e interoperable a nivel global, sin requerir una sola línea de código.

---

## Requisitos

**Usuarios finales**
- Windows 10/11 (64 bits)
- 4 GB de RAM mínimo (8 GB recomendado)
- ~4 GB de espacio libre en disco
- No requiere Python (ejecutable portable)

**Desarrolladores**
- Python 3.13 de 64 bits para el entorno común de desarrollo.
- Instale las dependencias compartidas con `setup_dev_environment.ps1`.

---

## Inicio rápido

**Ejecutar la aplicación empaquetada (recomendado)**
1. Obtenga `CamTrapFlow.exe` y su archivo de SHA-256 por el canal autorizado para la versión que va a probar.
2. Guarde el ejecutable en una carpeta local y verifique su SHA-256. El launcher contiene los tres módulos.
3. Abra `CamTrapFlow.exe` y seleccione un módulo.

**Ejecutar desde el código fuente**
1. Clone este repositorio.
2. Ejecute `setup_dev_environment.ps1` desde la raíz del repositorio.
3. Abra `CamTrapFlow-desarrollo.code-workspace` en VS Code o siga el README de cada módulo. Consulte los [requisitos de FFmpeg para Img2WI](Modulo1_Img2WI/README.md).

La tarea **CamTrapFlow: ejecutar pruebas** de VS Code ejecuta las verificaciones de los tres módulos con el entorno común. El README del launcher describe las comprobaciones que requieren ejecutables compilados. Versione el código, los recursos, los esquemas, los avisos, las recetas de compilación y las pruebas reproducibles. Guarde los insumos institucionales y los binarios fuera del historial de Git.

No se requiere costo ni cuenta para revisar u operar CamTrapFlow.

---

## Documentación
- El manual de usuario de CamTrapFlow 1.1.0 se distribuye junto al ejecutable en la carpeta institucional de descarga.
- Versión anterior: [Manual de usuario CamTrapFlow v1.0 (PDF)](https://github.com/PEM-Humboldt/cam-trap-flow/releases/download/v1.0/CamTrapFlow_User_Manual_v1.0_ES.pdf)
- [Guía de compilación y distribución para Windows](docs/DISTRIBUCION_WINDOWS.md)
- Los README de la tabla describen las entradas, salidas y pruebas de cada módulo. Mantenga los datos reales fuera del repositorio.

Estándares y plataformas relacionados: [Camtrap DP](https://camtrap-dp.tdwg.org/) · [Wildlife Insights](https://www.wildlifeinsights.org/) · [GBIF](https://www.gbif.org/) · [SiB Colombia](https://biodiversidad.co/)

---

## Código abierto y licenciamiento

CamTrapFlow es una herramienta de uso público y gratuito: cualquier persona puede usarla, estudiarla, modificarla y redistribuirla bajo los términos de la GPL v3. El código propio de CamTrapFlow 1.1.0 se distribuye bajo **GNU GPL v3 o posterior**. El ejecutable de Windows se distribuye bajo GNU GPL v3 con PyQt5. Consulte [`COPYRIGHT`](COPYRIGHT) y [`LICENSE`](LICENSE). Los avisos de ediciones anteriores se conservan en [`LICENSE-MIT-HISTORICA.txt`](LICENSE-MIT-HISTORICA.txt). Los componentes de terceros conservan sus respectivas licencias. Consulte [`THIRD_PARTY_NOTICES.txt`](THIRD_PARTY_NOTICES.txt).

---

## Cómo citar

Acevedo, C. C., & Diaz-Pulido, A. (2026). *CamTrapFlow (CTF) Herramienta de trabajo de escritorio, abierto y reproducible, para procesar y analizar datos de biodiversidad obtenidos por fototrampeo* (v1.1.0) [Software]. Red OTUS, Instituto de Investigación de Recursos Biológicos Alexander von Humboldt.

Ver también [`CITATION.cff`](CITATION.cff).

---

## Autoría

**Cristian C. Acevedo** — Desarrollador principal.
Bioingeniero (Universidad de Antioquia), Data Scientist.
ORCID: [0000-0002-7864-0775](https://orcid.org/0000-0002-7864-0775)

**Angélica Diaz-Pulido** — Coautora y coordinadora científica.
Investigadora Adjunta, Centro de Estudios Socioecológicos y Cambio Global, Dirección de Conocimiento, Instituto de Investigación de Recursos Biológicos Alexander von Humboldt.
ORCID: [0000-0003-4166-4084](https://orcid.org/0000-0003-4166-4084)

**Institución:** Instituto de Investigación de Recursos Biológicos Alexander von Humboldt — Red OTUS, Colombia.

---

## Política de datos

Este repositorio no versiona datos sensibles, conjuntos de datos reales de campo, salidas intermedias de proyectos productivos ni archivos de resultados pesados. El README de cada módulo indica dónde ubicar los datos de entrada, qué carpetas se usan para salidas locales y qué no debe subirse a Git.

---

*Instituto de Investigación de Recursos Biológicos Alexander von Humboldt — comprometidos con la conservación y el conocimiento de la biodiversidad colombiana.*
