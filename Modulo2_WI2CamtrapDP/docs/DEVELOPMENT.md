# Desarrollo y mantenimiento de WI2CamtrapDP

## Entorno de trabajo

Los comandos se ejecutan desde `Modulo2_WI2CamtrapDP`. El entorno de referencia usa Windows de 64 bits y Python 3.13. Si ya usa el entorno integrado de CamTrapFlow, reemplace el intérprete de los ejemplos por `..\.venv\Scripts\python.exe`.

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe app.py
```

## Componentes

- `app.py` carga `ui/camtrapdp.ui`, ejecuta la conversión en segundo plano y presenta el seguimiento, los resultados y el borrador de correo.
- `camtrapdp/processor.py` lee el ZIP, valida metadatos, aplica las reglas de exclusión, normaliza las tablas y construye el paquete. La interfaz solicita validación con Frictionless antes de empaquetar.
- `camtrapdp/validator.py` valida las coberturas y pasa el descriptor a Frictionless con la carpeta base de los CSV. Así, caracteres válidos en nombres de carpetas, como `#`, conservan su significado de ruta local. Los esquemas de Camtrap DP 1.0.2 están en `camtrapdp/schemas/`.

## Pruebas

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -p "test_*.py"
```

Para incluir la prueba del ZIP real con identificaciones incompletas, defina `$env:WI2CAMTRAPDP_NO_CV_ZIP` con la ruta de esa exportación antes de ejecutar la suite.

La suite usa datos sintéticos y permite añadir una exportación real mediante la variable indicada arriba. Para comparar una compilación con la referencia institucional, use los insumos de validación conservados fuera del repositorio.

## Compilación

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-build.txt
.\.venv\Scripts\python.exe -m PyInstaller WI2CamtrapDP.spec --clean --noconfirm
```

PyInstaller genera `dist/WI2CamtrapDP.exe`. El launcher incorpora este binario y lo verifica con su manifiesto. Antes de publicar, compruebe en Windows la selección del ZIP, una conversión válida, la cancelación y la apertura de los resultados. Consulte la [guía de distribución](../../docs/DISTRIBUCION_WINDOWS.md) para cerrar el paquete único.

Para consultar los campos de origen, use el diccionario de datos de Wildlife Insights. Revise los [avisos de terceros](../THIRD_PARTY_NOTICES.txt) antes de publicar.
