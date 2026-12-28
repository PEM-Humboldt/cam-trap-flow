# Distribución pública de CamTrapFlow para Windows

Este documento define los controles mínimos para publicar `CamTrapFlow.exe` desde un sitio web institucional. No sustituye la revisión jurídica ni las políticas de seguridad del Instituto Humboldt.

## Artefacto de entrega

La versión 1.1.0 se distribuye como un único archivo ejecutable. El launcher contiene los tres módulos y los extrae en una carpeta temporal durante la ejecución. Los ejecutables internos deben compilarse y verificarse antes de construir el launcher.

Orden de preparación:

1. Fijar versiones de Python y dependencias.
2. Ejecutar las pruebas automatizadas y las pruebas con datos reales aprobados.
3. Construir los ejecutables de Img2WI, WI2CamtrapDP y WIsualization.
4. Firmar digitalmente los tres ejecutables internos.
5. Ejecutar `Launcher_CamTrapFlow_CTF/update_suite_manifest.py` con el entorno de la suite. El script comprueba las versiones y registra los tamaños y SHA-256 de los módulos firmados.
6. Construir `CamTrapFlow.exe` incorporando los módulos firmados.
7. Firmar digitalmente `CamTrapFlow.exe`.
8. Calcular el SHA-256 final. La firma modifica el archivo, por lo que el hash siempre se calcula después de firmar.

## Firma de código

La firma Authenticode acredita el editor y protege la integridad del binario. Es parte del proceso de distribución institucional. Las obligaciones de la GPL sobre avisos y acceso a fuentes se verifican por separado. Use el certificado institucional de la entidad responsable de la publicación.

Ejemplo con el SDK de Windows:

```powershell
signtool sign /fd SHA256 /td SHA256 /tr <URL_DEL_SERVICIO_DE_SELLADO_DE_TIEMPO> /a .\CamTrapFlow.exe
signtool verify /pa /all /v .\CamTrapFlow.exe
```

El sellado de tiempo permite verificar la firma aun después del vencimiento del certificado. La URL debe ser la indicada por la autoridad certificadora elegida por el Instituto.

## Hash de integridad

El SHA-256 permite comprobar que la descarga no cambió, pero no identifica por sí solo al editor. Debe publicarse en la misma página institucional, preferiblemente como texto y como archivo descargable.

```powershell
$hash = (Get-FileHash .\CamTrapFlow.exe -Algorithm SHA256).Hash
Set-Content .\CamTrapFlow.exe.sha256.txt "$hash *CamTrapFlow.exe" -Encoding ascii
```

## Licencias

El código propio de la edición 1.1.0 se distribuye bajo GNU GPL v3 o posterior (`GPL-3.0-or-later`). El ejecutable de Windows se distribuye conforme a GNU GPL v3. Los encabezados de la distribución fuente de PyQt5 5.15.11 conceden específicamente la versión 3.0. La publicación corresponde al Instituto como titular de los derechos. Se conservan el copyright del Instituto y el aviso MIT de las ediciones que se entregaron con esa licencia.

La descarga institucional será gratuita. La GPL permite el uso comercial y la redistribución. Las fotografías de la página y el manual pueden tener sus propios términos cuando sus titulares los autoricen. Identifique esas licencias junto a los materiales respectivos.

Cada publicación acompaña el ejecutable con la documentación de licencias de sus componentes:

- **PyQt5 y Qt:** los tres módulos usan PyQt5. El entorno de revisión contiene PyQt5 5.15.11 (GPL v3), Qt 5.15.2 (licencias LGPL/GPL y avisos aplicables a sus componentes) y PyQt5-sip 12.20.1 (BSD-2-Clause). La carpeta de publicación incluye las fuentes, instrucciones y avisos correspondientes a los archivos incluidos en el binario, y el código y los scripts de empaquetado permiten reconstruirlo con una versión modificada y compatible de Qt. El launcher usa Tkinter.
- **FFmpeg:** el binario incorporado al ejecutable se publica con su código fuente correspondiente. Consulte [la receta de compilación](#ffmpeg-para-la-distribución).
- **Dependencias restantes:** `THIRD_PARTY_NOTICES.txt` registra las licencias y las versiones incorporadas en la versión 1.1.0.
- **Camtrap DP:** se conservan el texto de licencia MIT y la atribución que acompañan a los esquemas 1.0.2 incluidos en WI2CamtrapDP. [Avisos de WI2CamtrapDP](../Modulo2_WI2CamtrapDP/THIRD_PARTY_NOTICES.txt).

Obtenga PyQt5 5.15.11 de su distribución fuente y Qt 5.15.2 del archivo oficial. Contraste las revisiones, parches y opciones de compilación con el proveedor del runtime de Windows. Para reconstruir con cambios de Qt, instale las bibliotecas y complementos ABI compatibles en un entorno de construcción de pruebas y ejecute las especificaciones de PyInstaller del repositorio. Compruebe que los ejecutables incorporan esas bibliotecas y arrancan. [Fuentes de PyQt5 5.15.11](https://pypi.org/project/PyQt5/5.15.11/#files) · [Archivo de Qt 5.15.2](https://download.qt.io/archive/qt/5.15/5.15.2/single/) · [Obligaciones LGPL de Qt](https://www.qt.io/licensing/open-source-lgpl-obligations).

La guía de usuario se publica bajo la licencia Creative Commons Atribución 4.0 Internacional (CC BY 4.0), salvo el nombre y el logotipo del Instituto. Ni la GPL ni la licencia de la guía conceden derechos sobre el nombre o el logotipo del Instituto como marca.

La carpeta de entrega incluye una copia de `qt-everywhere-src-5.15.2.tar.xz` y el inventario `requirements-release-win64.txt` del entorno utilizado. Instale las dependencias de ese inventario para reconstruir la versión de Windows. Para probar una compilación modificada de Qt, sustituya las DLL y complementos del entorno de construcción en `Lib/site-packages/PyQt5/Qt5` antes de generar los tres módulos. Actualice el manifiesto y vuelva a generar el launcher para que incorpore los módulos reconstruidos.

La sección 6(d) de la GPL v3 describe el acceso al código fuente cuando el ejecutable se ofrece por descarga. Mantenga las fuentes correspondientes disponibles de forma equivalente, junto al ejecutable y sin costo adicional, durante toda su distribución. [Texto de la GPL v3](https://www.gnu.org/licenses/gpl-3.0.html) · [Preguntas frecuentes de la FSF](https://www.gnu.org/licenses/gpl-faq.html#SourceAndBinaryOnDifferentSites).

### FFmpeg para la distribución

La revisión de Img2WI 1.1.0 incorpora una compilación propia de FFmpeg 8.1.4 para Windows x64. El SHA-256 del binario incluido es:

```text
1E0A79F379DFB8041E62FF4D869610F8187D35C60B7F29D3B51A0A35E1439C37
```

Para reconstruirlo, descargue el archivo fuente y su firma de [FFmpeg](https://ffmpeg.org/download.html) y verifique la firma con la huella de la clave de versiones publicada por el proyecto. En Linux o WSL, con GCC para Linux, MinGW-w64, Make y XZ, ejecute desde la raíz del repositorio:

```bash
bash Modulo1_Img2WI/build_ffmpeg_windows.sh /ruta/ffmpeg-8.1.4.tar.xz /ruta/nueva/ffmpeg-8.1.4-win64
```

La configuración activa GPL v3 o posterior y desactiva la detección automática de dependencias externas. Conserve el archivo fuente oficial, la firma, el script, `BUILD_INFO_FFMPEG.txt`, el registro de configuración y los textos de licencia de la propia fuente. Revise `ffmpeg.exe -version` y `ffmpeg.exe -L`. Pruebe la extracción y las fechas EXIF con las muestras AVI, MOV y MP4. Al compilar Img2WI, pase la ruta del binario validado mediante `build.ps1 -FFmpegPath <ruta-a-ffmpeg.exe>`. Compruebe que el SHA-256 de FFmpeg de `dist/BUILD_INFO.txt` coincide con el de la compilación validada.

En la prueba del 5 de diciembre de 2026, FFmpeg 8.1.4 generó 285 imágenes a intervalos de un segundo a partir de siete videos AVI, MOV y MP4. Coincidieron los nombres y las marcas EXIF, incluidos los subsegundos, con el binario utilizado en las pruebas iniciales.

Img2WI fija el formato de píxel `yuvj420p` antes del codificador JPEG de FFmpeg. Algunos AVI Motion JPEG declaran `yuvj422p`, pero sus fotogramas llegan en `yuvj420p`; sin este ajuste, FFmpeg 8.1 puede generar imágenes con franjas verdes o magenta. El ajuste no cambia el resultado en MP4 y MOV. En la prueba final del 10 de diciembre de 2026 los AVI produjeron imágenes con color normal y las marcas EXIF esperadas.

## Página de descarga

La página institucional presenta:

- nombre y versión del software;
- fecha de publicación y notas de cambios;
- compatibilidad con Windows de 64 bits y requisitos de espacio;
- tamaño del archivo y SHA-256;
- nombre del editor y estado de la firma digital;
- enlace a las fuentes correspondientes de esa versión en Google Drive;
- licencia del proyecto y avisos de terceros;
- manual de usuario, canal de soporte y procedimiento para reportar errores;
- declaración de que el procesamiento es local y de si existe o no telemetría.

### Carpeta institucional de Google Drive

Use una carpeta por versión, administrada por el Instituto. En Drive, habilite **Cualquier persona con el enlace** con rol **Lector** y permita las descargas. Desde la página institucional enlace el ejecutable, el manual y la carpeta de fuentes y licencias. Compruebe en una sesión sin iniciar que los tres enlaces permiten descargar los archivos. Registre el enlace y el SHA-256 en la ficha de la versión. [Configuración de acceso de Google Drive](https://support.google.com/drive/answer/7166529).

| Archivo | Contenido |
| --- | --- |
| `CamTrapFlow.exe` | Único ejecutable disponible al público. Incluye los tres módulos. |
| `CamTrapFlow.exe.sha256.txt` | Huella del ejecutable distribuido. |
| `CamTrapFlow-1.1.0-Manual.pdf` | Manual revisado para esta versión. |
| `CamTrapFlow-1.1.0-Fuentes.zip` | Código del commit exacto, con los recursos, archivos de configuración, dependencias fijadas, especificaciones de PyInstaller, manifiesto e instrucciones de compilación. |
| `Fuentes-de-terceros/` | Fuentes correspondientes, parches, configuración y scripts aplicables a las versiones exactas de FFmpeg, PyQt5, Qt y demás componentes que los requieran. |
| `LICENSE.txt`, `COPYRIGHT.txt`, `LICENSE-MIT-HISTORICA.txt`, `THIRD_PARTY_NOTICES.txt`, `Licencias-de-terceros/` | Licencias y avisos, incluidos los de los esquemas Camtrap DP. |
| `LEEME.txt` | Guía de descarga y ubicación de las fuentes y licencias de esta versión. |

Construya desde un commit limpio y consigne su identificador en el paquete fuente y en el registro de compilación. La etiqueta Git puede conservarse de forma interna. Publique una copia de las fuentes correspondientes en Drive aunque el repositorio de trabajo permanezca privado. Preserve los archivos de cada versión que siga distribuyendo. La licencia permite que los destinatarios redistribuyan sus copias desde otros lugares.

Para preparar el ZIP del código propio desde la raíz del repositorio:

```powershell
$revision = git rev-parse HEAD
git archive --format=zip --prefix=CamTrapFlow-1.1.0/ --output=CamTrapFlow-1.1.0-Fuentes.zip $revision
```

Compruebe qué archivos locales quedaron excluidos del ZIP y añada los insumos de compilación redistribuibles que se gestionen fuera de Git, como el registro de dependencias fijadas, la procedencia de FFmpeg y los archivos necesarios para reconstruir el paquete. Las fuentes de terceros se pueden conservar en archivos separados, identificados en el LEEME de esa misma versión.

Texto para la página institucional, una vez aprobada la publicación:

> CamTrapFlow es una herramienta de escritorio gratuita para preparar imágenes, estandarizar datos y analizar proyectos de fototrampeo. El ejecutable para Windows de 64 bits se distribuye bajo GNU GPL versión 3. En la carpeta oficial de descarga puede consultar el manual, el código fuente, las licencias y la huella SHA-256 de esta versión.

## Control del release

Para cada publicación se conservan:

- etiqueta Git inmutable, por ejemplo `v1.1.0`;
- ejecutable firmado y su hash;
- registro de pruebas y datos de referencia;
- inventario de dependencias o SBOM en formato SPDX o CycloneDX;
- resultado de análisis antivirus y de vulnerabilidades;
- versión del compilador, Python, PyInstaller y sistema operativo de construcción;
- notas de cambios y responsables de aprobación.

Cada binario se prueba en un equipo limpio, sin Python instalado, con escalado de pantalla de 100 %, 125 % y 150 %, y con una cuenta sin permisos administrativos.
