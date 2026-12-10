# Contribuir a WI2CamtrapDP

La [guía de desarrollo](docs/DEVELOPMENT.md) reúne los pasos para configurar el entorno, ejecutar las pruebas y compilar el módulo.

- Si cambia el procesamiento, documente cómo afecta las fechas, la taxonomía o el número de registros. Incluya una prueba del caso corregido.
- Antes de actualizar los esquemas o las reglas de conversión, compruebe la compatibilidad con el paquete de referencia del SiB Colombia. Los cambios deliberados en los CSV o en los valores de `datapackage.json` requieren revisión explícita.
- Redacte en español los mensajes de interfaz. Cuando sea posible, indique el archivo, campo o fila que el usuario debe revisar.
- Mantenga los datos institucionales, las credenciales, los entornos virtuales y los ejecutables fuera de Git. Consulte los avisos de licencia antes de incorporar un recurso de terceros.
