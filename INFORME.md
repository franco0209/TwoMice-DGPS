# TwoMice-DGPS: informe de resultados

Comunicaciones Satelitales. Antenas Mighty Mouse (GPS L1) con dos receptores RTL-SDR Blog V4. Arequipa, Perú.
Medición de campo: 1 de diciembre de 2026. Análisis: 7 de diciembre de 2026.

## Resumen

Se quiso saber cuánto mejora la precisión de posición al usar dos antenas en lugar de una. Con los datos capturados:

- El diferencial clásico (restar el error de la referencia al móvil) sin portadora, en posición o en pseudorango, **empeoró** la dispersión entre 61 y 102 % en los tres procesamientos.
- La causa medida es que los errores de las dos cadenas receptoras son prácticamente **independientes** (correlación entre -0.21 y +0.05): restar suma ruido.
- **Promediar** las dos antenas (fusión de pseudorangos) mejoró entre 22 y 39 % el CEP95 (en uno de los tres procesamientos el intervalo incluye el cero).
- El **suavizado con fase de portadora** fue la mejora más grande y estable (44 a 70 %) y se logra con una sola antena.
- Con portadora, una sola antena pasa de 15-26 m a **8.0-8.6 m** de CEP95. Añadir la segunda antena (5.7 a 9.8 m) no dio una ganancia consistente **encima** del suavizado.

Todas las cifras son de **precisión** (dispersión), no de exactitud: no hubo una posición verdadera independiente.

## 1. Objetivo

1. Caracterizar la antena Mighty Mouse en la banda GPS L1 (1575.42 MHz).
2. Medir cuánto mejora la precisión de posicionamiento con dos receptores frente a uno.

## 2. Equipo y método

- Dos antenas activas Mighty Mouse, alimentadas por el bias-tee de dos RTL-SDR Blog V4.
- Grabación simultánea de la señal cruda (IQ de 8 bits, 2.048 MS/s, ganancia 49.6 dB) durante 419 s desde un techo, con las antenas quietas.
- Procesamiento posterior con GNSS-SDR 0.0.20 (GPS L1 C/A): se resta la componente continua, se escala a 16 bits y se obtienen posiciones (NMEA) y observaciones (RINEX: código, fase, Doppler, C/N0).
- Dos dongles en tiempo real no fueron viables en el portátil usado, por eso se graba y se procesa después.

El flujo está integrado en la aplicación (módulo Adquisición):

![Figura 1. Módulo de adquisición: grabar y procesar las dos antenas](docs/informe/app_captura.png)

### 2.1 Procesamientos analizados

La **misma grabación** se procesó tres veces. Sirven para ver si una conclusión depende de los ajustes, pero **no son mediciones independientes**.

| Procesamiento | Lazos PLL / DLL | Satélites (PRN) | Épocas comparadas |
|---|---|---|---|
| A | 40 / 4 Hz | 4, 6, 7, 9, 30 | 84 |
| B | 20 / 1.5 Hz | 4, 6, 7, 9, 30 | 154 |
| C (flujo automático de la aplicación) | 20 / 1.5 Hz | 1, 4, 6, 7, 9, 30 | 207 |

Se comparan solo las épocas en que ambos receptores tienen al menos 4 satélites comunes con seguimiento de portadora continuo. Todos los métodos usan el mismo programa de solución (altura fija, correcciones ionosférica y troposférica) y las mismas épocas.

### 2.2 Métodos

- **Móvil solo / referencia sola:** posición de una antena usando solo el código.
- **Diferencial en posición:** móvil - (referencia - posición conocida de la referencia).
- **Diferencial en pseudorango:** el error de cada satélite visto por la referencia se resta al pseudorango del móvil.
- **Diferencial con portadora:** lo anterior con pseudorangos suavizados; una variante promedia además la corrección durante 60 s.
- **Fusión:** una sola posición con las medidas de las dos antenas (ponderadas por C/N0) y un reloj por receptor.
- **Portadora (filtro de Hatch, 100 s):** la fase, mucho menos ruidosa que el código, suaviza el pseudorango. Se resta la deriva del oscilador del dongle (unos 60 m/s, común a todos los satélites) y se reinicia ante saltos de ciclo.

La "posición conocida" de la referencia es la **mediana de sus propias lecturas**.

### 2.3 Estadística

CEP50 y CEP95 son los radios que contienen el 50 % y 95 % de las lecturas alrededor de la mediana de cada método. La mejora es la reducción del CEP95 respecto al móvil solo. Los intervalos de 95 % salen de un bootstrap por bloques (al menos 20 s, 1000 repeticiones), porque lecturas seguidas están correlacionadas.

## 3. Antena

![Figura 2. Módulo Antena con la medición del VNA](docs/informe/app_antena.png)

La aplicación marca las bandas como "adaptadas" con el criterio S11 menor que -10 dB aplicado a lo que mide el VNA; vea la advertencia siguiente.

Vista desde el puerto del VNA, en L1 se midió **S11 = -25.4 dB** y **VSWR = 1.12**, y S11 está por debajo de -10 dB en un rango muy ancho.

**Este valor no caracteriza a la antena sola.** La transformada al dominio del tiempo muestra dos reflexiones de tamaño similar: una en el propio puerto (0 ns, -20 dB) y otra a 50 ns de ida y vuelta (-21 dB), que corresponde a unos 5 m de cable (suponiendo factor de velocidad 0.7) no compensados en la calibración. La pérdida del cable actúa dos veces sobre la reflexión del extremo, así que la adaptación real de la antena es peor que la que sugiere la medición, en una cantidad que no se conoce.

Tampoco están documentadas las demás condiciones (calibración, si el amplificador estaba alimentado, qué unidad se midió). S11 no mide ganancia ni ruido.

## 4. Señal recibida

La antena 0 (referencia) recibió unos **3 dB menos** que la antena 1 (37.4 frente a 40.3 dB-Hz). No se sabe si la causa es la antena, el cable, el dongle o su ubicación: la prueba de intercambiar antenas quedó pendiente. Esos valores son promedios sobre las épocas usadas.

## 5. Por qué el diferencial no funcionó

Un diferencial elimina el error que **comparten** los dos receptores. Si cada uno tiene su propio ruido, al restar:

`var(móvil corregido) = var(móvil) + var(ref) - 2·cov(móvil, ref)`

Con covarianza cercana a cero, la varianza de la referencia **se suma**. Eso es lo observado: la correlación Este es -0.11, -0.11 y -0.21 en A, B y C.

![Figura 3. Procesamiento C: el diferencial en posición agranda la nube (19.1 a 31.5 m)](docs/informe/app_nube_diferencial.png)

![Figura 4. Mapa del diferencial de la aplicación, procesamiento C: la nube corregida (azul) es mayor que la original (naranja); CEP95 de 12.4 a 16.6 m, con solo 30 épocas de idénticos satélites](docs/informe/app_diferencial.png)

El diferencial de la aplicación (posiciones NMEA de GNSS-SDR, procesamiento B, 80 épocas con idénticos satélites) da el mismo resultado: CEP95 de 12.4 m a 20.5 m.

Esto **no significa que el DGPS no sirva**. Significa que con antenas juntas, receptores de bajo costo, 7 minutos y sin posición conocida independiente, no hay un error común que se pueda medir y quitar. Los errores atmosféricos o de órbita cambian lentamente y aparecen sobre todo como un sesgo fijo, que una métrica de dispersión no ve.

## 6. Lo que sí mejoró

Las figuras 5 a 7 son el mapa de la aplicación para el procesamiento C. La escala es la misma en las tres y cada círculo contiene el 95 % de las lecturas. Las nubes se centran en su propia mediana: el mapa muestra cuánto se dispersan, no dónde está la posición verdadera.

![Figura 5. Un receptor, solo código: CEP95 de 19.1 m](docs/informe/app_mapa1.png)

![Figura 6. Fusión de las dos antenas: 12.7 m](docs/informe/app_mapa2.png)

![Figura 7. Fusión con portadora: 5.7 m](docs/informe/app_mapa3.png)

![Figura 8. CEP95 de todos los métodos, procesamiento C](docs/informe/app_barras.png)

![Figura 9. Un receptor frente a fusión con portadora](docs/informe/app_nube.png)

El procesamiento C es el más favorable para la fusión con portadora; la tabla siguiente muestra los tres.

| CEP95 (m) | A | B | C |
|---|---|---|---|
| Móvil solo | 26.1 | 15.2 | 19.1 |
| Referencia sola | 34.3 | 22.4 | 19.0 |
| Diferencial en posición | 44.4 | 30.6 | 31.5 |
| Diferencial en pseudorango | 42.1 | 28.5 | 31.2 |
| Diferencial + portadora | 9.6 | 4.9 | 13.4 |
| Diferencial + portadora + promedio 60 s | 12.2 | 4.4 | 18.5 |
| Fusión | 15.9 | 11.8 | 12.7 |
| Móvil + portadora | 8.0 | 8.6 | 8.5 |
| Fusión + portadora | 9.8 | 7.6 | 5.7 |

### 6.1 Fusión de dos antenas

Mejora el CEP95 en 39 % (A), 22 % (B) y 33 % (C). En A el intervalo incluye el cero (-3 a +60 %); en B y C es positivo. Para dos ruidos independientes e iguales la teoría predice cerca de 29 % (factor 1/√2): lo medido es compatible.

### 6.2 Portadora

Con una sola antena, el CEP95 baja 70 %, 44 % y 56 %, con intervalos positivos en los tres casos. Con ventana de 40 s en lugar de 100 s el resultado es parecido (6.9, 7.9 y 8.0 m). Con bloques de bootstrap más largos (un tercio de la serie, 28 a 69 s) los intervalos siguen siendo positivos: 46 a 81 %, 35 a 87 % y 34 a 87 %.

### 6.3 ¿Aporta la segunda antena encima de la portadora?

| Frente a móvil + portadora | A | B | C |
|---|---|---|---|
| Fusión + portadora | -23 % [-69, +15] | +11 % [+7, +37] | +33 % [-43, +35] |
| Diferencial + portadora | -21 % [-70, +20] | +43 % [-84, +51] | -57 % [-305, -15] |
| Diferencial + portadora + promedio | -53 % [-103, +24] | +49 % [-15, +58] | -117 % [-441, -43] |

Positivo es mejor. Los intervalos son muy asimétricos, señal de que la muestra es pequeña para estas series. **No hay un resultado consistente.** El diferencial con portadora parece excelente en B (4.4 m) y es claramente peor en C. Presentar solo B habría sido engañoso.

## 7. Implementación en la aplicación

- **Adquisición → Grabar y procesar:** graba las dos antenas (bias-tee, dos `rtl_sdr`), limita la duración según el disco libre, busca los satélites comunes y procesa. También procesa grabaciones guardadas.
- **Comparación:** mapa con el diferencial y, debajo, la comparación de todos los métodos, con mapa de la fusión.
- **API:** `/api/offline/{info,record,process,status,cancel}` y `/api/analysis/sessions/{id}/fusion`.
- **Código:** `backend/app/services/offline.py` y `fusion.py`.

El procesamiento se probó de principio a fin con la grabación real (procesamiento C). La **grabación en vivo** del nuevo flujo solo se probó con procesos simulados: no había dongles conectados.

## 8. Limitaciones

- Una sola grabación de 419 s, en un lugar y a una hora; A, B y C no son réplicas.
- Pocas épocas útiles (84 a 207), concentradas en pocos tramos.
- Solo precisión. La exactitud puede ser bastante peor que estas cifras.
- Las lecturas suavizadas forman trazos muy correlacionados (figuras 7 y 9): su CEP95 depende de pocos tramos y los intervalos pueden ser optimistas.
- Altura fija tomada de la propia referencia.
- Antena 0 más débil por causa no identificada.

## 9. Conclusiones

1. La medición disponible muestra buena adaptación vista desde el VNA (S11 -25.4 dB en L1), pero incluye unos 5 m de cable sin compensar y **no permite afirmar** cuál es la adaptación de la antena.
2. Con este montaje, **restar posiciones o pseudorangos sin portadora entre dos receptores de bajo costo empeora la precisión**, porque su ruido es independiente.
3. La mayor ganancia y la más estable vino de **usar mejor la señal** (fase de portadora): 8.0 a 8.6 m con una sola antena, frente a 15 a 26 m solo con código.
4. Promediar las dos antenas ayuda cuando se usa solo el código (22 a 39 %). Encima de la portadora su aporte es incierto.
5. Recomendación práctica: aplicar siempre el suavizado por portadora; tratar la fusión como un complemento opcional, no como una mejora demostrada.

## 10. Trabajo futuro

- Repetir con varias grabaciones independientes, más largas y en horas distintas.
- Medir la posición verdadera del punto para evaluar exactitud; es la condición para demostrar el beneficio real de un diferencial.
- Separar las antenas una distancia conocida y comprobar la línea base.
- Intercambiar antenas y dongles para explicar la diferencia de 3 dB.
- Repetir la medición con VNA calibrando en el extremo del cable (o compensando su longitud), con bias-tee, en ambas unidades y anotando las condiciones.

## Reproducir

Con el backend y el frontend en marcha, `python docs/informe/capturas.py` toma las capturas (requiere Playwright). `backend/.venv/bin/python docs/informe/cifras.py` regenera las cifras (`docs/informe/resultados.json`) y `backend/.venv/bin/python docs/informe/a_pdf.py` genera `INFORME.pdf`. Los datos crudos y las sesiones no se versionan por su tamaño. La grabación cruda y los procesamientos A y B se borraron después del análisis (7 de diciembre de 2026): sus cifras quedan en `docs/informe/resultados.json`, pero ya no se pueden recalcular.
