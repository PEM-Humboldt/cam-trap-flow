# WI2CamtrapDP

WI2CamtrapDP es el segundo módulo de CamTrapFlow. Convierte la exportación ZIP de un proyecto de Wildlife Insights a Camera Trap Data Package (Camtrap DP 1.0.2) y prepara los archivos para su revisión y eventual publicación en el SiB Colombia.

## Uso en Windows

1. Abra CamTrapFlow y seleccione **Abrir WI2CamtrapDP**.
2. Pulse **Seleccionar archivo ZIP…** y elija la exportación original de un solo proyecto. El selector empieza en Documentos y recuerda la última carpeta elegida mientras el módulo esté abierto. El ZIP debe contener `projects.csv`, `cameras.csv`, `deployments.csv` y un único archivo `images_*.csv`. Las iniciativas con varios archivos de imágenes se procesan por proyecto.
3. Confirme la **Zona horaria base** del proyecto. Se usa como referencia cuando la exportación no aporta una zona horaria de despliegue. Las fechas convertidas se expresan en UTC.
4. Pulse **Iniciar conversión**. Consulte **Seguimiento de la conversión** para ver el resumen del proyecto, las advertencias y el resultado de la validación. Use **Copiar seguimiento** para conservar el registro o copie solo las celdas seleccionadas con `Ctrl+C`.
5. Cuando termine, use **Abrir carpeta de resultados** para revisar el paquete y **Abrir metadatos (datapackage.json)** para consultar el descriptor. **Preparar correo de publicación** abre un borrador que se puede copiar y revisar antes de enviarlo.

### Validación y resultados

- Si faltan archivos, columnas indispensables o metadatos requeridos del proyecto, el módulo detiene la conversión e indica qué revisar.
- En la tabla de imágenes, los problemas detectados por la política de exclusión se contabilizan por filas únicas, respecto al total original. Si afectan hasta el 20 %, inclusive, se excluyen y el registro informa sus causas y filas CSV. Si superan ese límite, la conversión se detiene. La validación final con Frictionless también puede detener la generación del ZIP.
- Si `sensor_orientation` contiene un valor como `Other`, el módulo conserva el despliegue y registra una advertencia **Atención** con el archivo, la fila y el valor recibido. La inclinación opcional (`cameraTilt`) queda vacía.
- La salida queda junto al ZIP de entrada, en una carpeta que incluye el nombre del ZIP y la fecha de conversión. Contiene el ZIP final y la carpeta `output/` con `datapackage.json`, `deployments.csv`, `media.csv` y `observations.csv`. Revise el seguimiento y los metadatos antes de solicitar la publicación.

## Desarrollo y compilación

La [guía de desarrollo](docs/DEVELOPMENT.md) explica cómo ejecutar la aplicación desde el código, correr las pruebas y generar el ejecutable que se incorpora al launcher. Los videos, imágenes y exportaciones institucionales de prueba se gestionan por separado.

## Licencia

CamTrapFlow es una herramienta de uso público y gratuito: cualquier persona puede usarla, estudiarla, modificarla y redistribuirla bajo los términos de la GPL v3. El código propio de CamTrapFlow se distribuye bajo la [GNU GPL v3 o posterior](../LICENSE). Consulte los [avisos de terceros](THIRD_PARTY_NOTICES.txt) para conocer los términos de las dependencias y los esquemas incluidos.

## Cita sugerida

Acevedo, C. C., & Diaz-Pulido, A. (2026). *WI2CamtrapDP: conversión de datos al estándar abierto impulsado por Biodiversity Information Standards (TDWG) para el intercambio y archivo justo (FAIR) de datos de cámaras trampa **Camera Trap Data Package** (Camtrap DP) para proyectos de Wildlife Insights*. [Segundo módulo del aplicativo CamTrapFlow]. En: Acevedo, C. C., & Diaz-Pulido, A. (2026). CamTrapFlow (CTF) Herramienta de trabajo de escritorio, abierto y reproducible, para procesar y analizar datos de biodiversidad obtenidos por fototrampeo (v1.1.0) [Software]. Red OTUS, Instituto de Investigación de Recursos Biológicos Alexander von Humboldt.
