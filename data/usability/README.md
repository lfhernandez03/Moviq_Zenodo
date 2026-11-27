# Cuestionario de usabilidad (respuestas anonimizadas)

`respuestas_anonimizadas.csv` contiene las 38 respuestas del cuestionario de usabilidad de MOVIQ, recogidas con Google Forms entre el 2026-05-12 y el 2026-06-02. Es la fuente de la Tabla 7 del artículo; las preguntas completas están en el Anexo B1.

**Anonimización** (a partir del export del formulario, que no se publica):

- **Correo:** el export no tenía columna de correo electrónico; la única columna de identificación indirecta era la marca temporal.
- **Marca temporal:** reducida a la fecha (`Fecha`, AAAA-MM-DD).
- **Respuestas abiertas:** las 22 respuestas de la pregunta 13 se conservan tal cual. Se revisaron una por una y ninguna contiene nombres, correos ni datos identificables.
- **Orden y valores:** ni el orden de las filas ni los valores de las respuestas se han modificado.

**Columnas:**

| Columna | Contenido |
|---|---|
| `Fecha` | Fecha de la respuesta |
| `1.` | Frecuencia de uso de plataformas de *streaming* (categórica) |
| `2.` – `11.` | Escalas de 1 a 5. Los extremos y el punto medio llevan etiqueta (por ejemplo, `5 — Totalmente de acuerdo`, `3 — Neutro`); los demás valores aparecen solo como número (`4`) |
| `12.` | Intención de volver a usar el sistema (categórica) |
| `13.` | Pregunta abierta (vacía en 16 respuestas) |

**Pregunta 5:** el valor 5 aparece con dos etiquetas, `5 — Siempre / casi siempre` y `5 — Siempre`, porque la etiqueta del formulario se editó durante la recogida. Las dos corresponden al valor 5 de la escala.

**Licencia:** CC BY 4.0 (ver `LICENSES/CC-BY-4.0.txt`).
