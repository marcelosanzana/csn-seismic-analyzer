# CSN Seismic Signal Processor

![Python](https://img.shields.io/badge/Python-3.9%2B-3776AB?style=flat&logo=python&logoColor=white)
![SciPy](https://img.shields.io/badge/SciPy-Signal%20Processing-8CAAE6?style=flat&logo=scipy&logoColor=white)
![License](https://img.shields.io/badge/License-MIT-green.svg?style=flat)

Herramienta en Python para la descarga automática, preprocesamiento y análisis sísmico-ingenieril de acelerogramas registrados por el **Centro Sismológico Nacional (CSN)** de la Universidad de Chile ([EVTDB](https://evtdb.csn.uchile.cl/)).

---

## Características principales

A partir del `EVENT_ID` de un sismo en la base de datos del CSN, `sismo_csn.py` descarga los registros de todas las estaciones disponibles y genera un panel integrado de **7 gráficos por componente**:

| # | Gráfico | Descripción técnica |
| :-: | :--- | :--- |
| **1** | **Acelerograma + Onda P (STA/LTA)** | Detección robusta de la llegada de onda P con filtrado interno (`1–15 Hz`), piso de energía (*water-level*) proporcional al PGA y disparo sostenido, proyectando la referencia desde la componente vertical (`*Z`) hacia las horizontales. |
| **2** | **Acelerograma + PGA** | Identificación de la aceleración máxima del suelo en $\text{m/s}^2$ y $g$. |
| **3** | **Sismograma de Velocidad + PGV** | Integración trapezoidal con filtro pasa altos para remoción de deriva. |
| **4** | **Desplazamiento + PGD** | Doble integración con corrección de línea base expresada en $\text{cm}$. |
| **5** | **Energía Acumulada ($I_A$ y CAV)** | Curvas simultáneas en doble eje Y de la **Intensidad de Arias ($I_A$)** y la **Velocidad Absoluta Acumulada (CAV)**. |
| **6** | **Espectro de Respuesta Elástico** | Aceleración espectral absoluta $S_a(T)$ en $g$ para un oscilador de 1 grado de libertad ($\zeta = 5\%$). |
| **7** | **Espectro de Amplitudes de Fourier (FAS)** | Contenido frecuencial en escala log-log con marcadores de **Periodo Predominante ($T_p$)** y **Periodo Medio ($T_m$)** según Rathje et al. (1998). |

---

## Ejemplo de salida

![Ejemplo de análisis sísmico](examples/analisis_A07F_HNE.png)

---

## Metodología de procesamiento

* **Preprocesamiento sin efectos de borde:** remoción de media y tendencia lineal (*detrend*), suavizado de extremos con ventana **Tukey**, *zero-padding* simétrico y filtro pasa banda **Butterworth orden 4** (`0.1 – 25 Hz`, fase cero mediante `scipy.signal.sosfiltfilt`).
* **Integración numérica:** integración por regla del trapecio seguida de un filtro pasa altos Butterworth de orden 2 (`0.1 Hz`) para eliminar derivas de línea base en velocidad y desplazamiento.
* **Espectro de Respuesta ($S_a$):** resolución de la función de transferencia de aceleración absoluta mediante transformada bilineal (`scipy.signal.bilinear`), equivalente al esquema de aceleración promedio de Newmark-$\beta$.
* **Periodo Medio ($T_m$):** ponderación cuadrática de las amplitudes de Fourier en la banda de `0.25 – 20 Hz` (Rathje, Abrahamson & Bray, 1998).

---

## Estructura del repositorio

```text
csn-seismic-analyzer/
├── README.md
├── requirements.txt
├── .gitignore
├── LICENSE
├── sismo_csn.py
└── examples/
    ├── analisis_A07F_HNE.png
    └── ...
```

---

## Requisitos e instalación

Requiere **Python 3.9** o superior.

```bash
git clone https://github.com/marcelosanzana/csn-seismic-analyzer.git
cd csn-seismic-analyzer
pip install -r requirements.txt
```

---

## Uso

1. Abre `sismo_csn.py` y reemplaza la variable `EVENT_ID` por el identificador del evento obtenido desde la URL de `evtdb.csn.uchile.cl/event/<EVENT_ID>`.
2. Ajusta opcionalmente los parámetros de filtrado, STA/LTA o rango espectral en la sección `PARÁMETROS GENERALES`.
3. Ejecuta el script (en Spyder los gráficos se despliegan directamente en el panel **Plots**):

```bash
python sismo_csn.py
```

---

## Referencias

* Centro Sismológico Nacional (CSN), Universidad de Chile — Base de datos de eventos sísmicos ([EVTDB](https://evtdb.csn.uchile.cl/)).
* Rathje, E. M., Abrahamson, N. A., & Bray, J. D. (1998). *Simplified frequency content estimates of earthquake ground motions*. Journal of Geotechnical and Geoenvironmental Engineering, 124(2), 150–159.

---

## Autor

**Marcelo Ignacio Sanzana Gómez** — Ingeniero Civil Geólogo.
