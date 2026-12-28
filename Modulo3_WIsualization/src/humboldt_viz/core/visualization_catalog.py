# Copyright (c) 2025-2026 Instituto de Investigación de Recursos Biológicos Alexander von Humboldt (Red OTUS).
# SPDX-License-Identifier: GPL-3.0-or-later

"""Títulos y descripciones de las visualizaciones de WIsualization."""

VISUALIZATIONS = {
    "accumulation": (
        "Curva de acumulación de especies",
        "Representa el número acumulado de especies registradas a lo largo de los días de "
        "muestreo. Los puntos naranjas muestran los valores observados. La línea azul "
        "representa la tendencia cuando se activa el suavizado y la banda opcional indica "
        "la incertidumbre de la curva. Una curva que tiende a estabilizarse indica que se "
        "incorporan progresivamente menos especies nuevas, aunque no garantiza que el inventario "
        "esté completo. Se complementa con la cobertura muestral de Chao y Jost, que estima "
        "qué proporción de las detecciones esperadas corresponde a especies ya registradas."
        "\n\nReferencia: Jiménez-Valverde & Hortal (2003); Ugland et al. (2003); "
        "Chao & Jost (2012); Chao et al. (2014).",
    ),
    "ranges": (
        "Periodo operativo por estación",
        "Muestra el periodo de funcionamiento de cada estación de fototrampeo, indicando "
        "las fechas de inicio y finalización, los intervalos de inactividad y reactivación, "
        "y el número de días efectivos de muestreo. Permite visualizar la continuidad y "
        "duración del esfuerzo de muestreo, así como identificar diferencias en el tiempo "
        "de operación entre estaciones."
        "\n\nReferencia: Meek et al. (2014); Niedballa et al. (2016).",
    ),
    "presence": (
        "Presencia diaria por estación",
        "Muestra los días en que la especie seleccionada fue detectada en cada estación "
        "de fototrampeo. Las barras claras representan los días en que el evento de muestreo "
        "estuvo activo y las marcas oscuras indican los días en que se registraron detecciones. "
        "Permite identificar patrones temporales de detección y relacionarlos con el esfuerzo "
        "de muestreo de cada estación. La ausencia de registros durante un día no significa "
        "necesariamente que la especie estuviera ausente, sino que no fue detectada durante ese periodo."
        "\n\nReferencia: MacKenzie et al. (2006).",
    ),
    "occupancy": (
        "Ocupación observada por especie",
        "Representa el porcentaje de estaciones de fototrampeo en las que se registró cada "
        "especie, con respecto al total de estaciones muestreadas. Este indicador ofrece una "
        "aproximación a la ocupación espacial observada, pero puede subestimar la ocupación "
        "real debido a que la probabilidad de detección no es del 100 %: una especie puede "
        "estar presente en una estación sin ser registrada durante el muestreo."
        "\n\nReferencia: MacKenzie et al. (2002); Tobler et al. (2008).",
    ),
    "activity_pattern": (
        "Patrón de actividad por hora",
        "Representa la distribución de los registros de cada especie a lo largo de las 24 "
        "horas del día. La línea muestra la frecuencia de registros por hora y el área "
        "sombreada identifica el periodo nocturno (6:00 p. m. a 6:00 a. m.). Permite "
        "identificar los horarios con mayor número de observaciones y comparar los patrones "
        "temporales entre especies. Estos patrones reflejan la actividad registrada y pueden "
        "estar influenciados por diferencias en la probabilidad de detección."
        "\n\nReferencia: Ridout & Linkie (2009); Frey et al. (2017).",
    ),
    "diurnality": (
        "Diurnalidad por especie",
        "Representa el promedio de los porcentajes diarios de registros de cada especie "
        "durante el periodo diurno (6:00 a. m. a 6:00 p. m.). Para cada día con detecciones "
        "se divide el número de registros diurnos entre el total de registros de ese día. "
        "Los valores cercanos al 100 % indican una mayor proporción de registros durante el "
        "día, mientras que los cercanos al 0 % indican una mayor proporción de registros "
        "durante la noche. Permite comparar la distribución diurna y nocturna de las "
        "observaciones entre especies."
        "\n\nReferencia: Gómez et al. (2005); Frey et al. (2017).",
    ),
    "relative_abundance": (
        "Índice de abundancia relativa (RAI)",
        "Representa el número de registros de cada especie por cada 100 trampas-noche de "
        "esfuerzo de muestreo. Los valores más altos indican una mayor frecuencia de "
        "detección en relación con el esfuerzo realizado, pero no necesariamente una "
        "mayor abundancia de individuos, ya que también pueden estar influenciados por "
        "el comportamiento y la probabilidad de detección de cada especie."
        "\n\nReferencia: O’Brien et al. (2003); Mandujano & Pérez-Solano (2019).",
    ),
}
