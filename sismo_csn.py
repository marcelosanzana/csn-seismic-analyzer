# -*- coding: utf-8 -*-
"""
Procesamiento completo de registros sísmicos del EVTDB (CSN, Universidad de Chile)
==================================================================================
Versión para Spyder: muestra los gráficos directamente en el panel Plots / Consola
sin guardar imágenes automáticamente en disco.
"""

import io
import os
import re
import tarfile
import zipfile
from urllib.parse import urljoin, urlparse

import matplotlib.gridspec as gridspec
import matplotlib.pyplot as plt
import numpy as np
import requests
from scipy import signal

# ----------------------------------------------------------------------------
# PARÁMETROS GENERALES
# ----------------------------------------------------------------------------
EVENT_ID        = "030cd73d4cf743e322b7bc88f10aa4cb"
BASE_URL        = "https://evtdb.csn.uchile.cl"
OUTDIR          = f"registros_{EVENT_ID}"  # Carpeta local solo para los .txt
FORZAR_DESCARGA = False  # False = reutiliza los .txt ya descargados
G_ACCEL         = 9.80665

# Filtro pasa banda Butterworth orden 4: 0.1 Hz - 25 Hz + control de bordes
ORDEN     = 4
F_BAJO    = 0.1   # Hz (corte inferior)
F_ALTO    = 25.0  # Hz (corte superior)
TAPER_SEG = 3.0   # Segundos de suavizado (Tukey) en inicio y fin
PAD_SEG   = 20.0  # Segundos de relleno con ceros a cada lado antes de filtrar

# Parámetros de detección robusta de onda P por STA/LTA
STA_SEG             = 0.5    # Ventana corta [s]
LTA_SEG             = 10.0   # Ventana larga [s]
STA_LTA_UMBRAL      = 3.5    # Umbral de disparo (ratio STA/LTA)
FRAC_PISO_STA_LTA   = 0.005  # Piso de energía (0.5% del PGA) contra ruido bajo
DURACION_MIN_TRIG_S = 0.2    # Tiempo mínimo sostenido sobre el umbral [s]
USAR_REF_P_VERTICAL = True   # True = proyecta la onda P de la componente Z a E y N

# Parámetros para Espectro de Respuesta Elástico (Sa) y FAS
ZETA      = 0.05  # Amortiguamiento crítico (5% estándar normativo)
T_MIN     = 0.02  # Periodo mínimo [s]
T_MAX     = 4.0   # Periodo máximo [s]
N_PERIODS = 200   # Cantidad de periodos en escala logarítmica
F_MIN_TM  = 0.25  # Banda inferior para Tm según Rathje et al. (1998) [Hz]
F_MAX_TM  = 20.0  # Banda superior para Tm según Rathje et al. (1998) [Hz]


# ----------------------------------------------------------------------------
# UTILIDADES
# ----------------------------------------------------------------------------
def limpiar_nombre(texto):
    """Deja solo caracteres seguros."""
    limpio = re.sub(r"[^A-Za-z0-9_-]+", "_", str(texto).strip()).strip("_")
    return limpio or "registro"


# ----------------------------------------------------------------------------
# 1. DESCARGA DE REGISTROS DESDE EVTDB
# ----------------------------------------------------------------------------
def descargar_evento(event_id, outdir, forzar=FORZAR_DESCARGA):
    """Accede vía /station/<sta> -> /write/<event_id>/<sta> con respaldo a .tar.gz/.zip/.txt."""
    os.makedirs(outdir, exist_ok=True)
    existentes = [f for f in os.listdir(outdir) if f.lower().endswith(".txt")]
    if existentes and not forzar:
        print(f"Se encontraron {len(existentes)} archivos .txt en '{outdir}/'. Omitiendo descarga.")
        return

    sesion = requests.Session()
    sesion.headers.update({"User-Agent": "Mozilla/5.0"})

    url_evento = f"{BASE_URL}/event/{event_id}"
    resp = sesion.get(url_evento, timeout=60)
    resp.raise_for_status()
    pagina = resp.text

    estaciones = sorted(set(re.findall(r'href="/station/([a-zA-Z0-9]+)"', pagina)))
    print(f"Evento {event_id}: {len(estaciones)} estaciones encontradas por /station/.")

    n_regs = 0
    for sta in estaciones:
        url = f"{BASE_URL}/write/{event_id}/{sta}"
        r = sesion.get(url, timeout=120)
        if r.status_code != 200:
            print(f"  [{sta}] error HTTP {r.status_code}, se omite.")
            continue
        try:
            with zipfile.ZipFile(io.BytesIO(r.content)) as zf:
                for nombre in zf.namelist():
                    if nombre.lower().endswith(".txt"):
                        destino = os.path.join(outdir, f"{sta}_{os.path.basename(nombre)}")
                        with open(destino, "wb") as f:
                            f.write(zf.read(nombre))
                        n_regs += 1
        except zipfile.BadZipFile:
            print(f"  [{sta}] respuesta no es ZIP, se omite.")

    if n_regs == 0:
        print("Buscando enlaces alternativos (.tar.gz / .zip / .txt) en la página del evento...")
        hrefs = re.findall(r'href=["\']([^"\']+)["\']', pagina, flags=re.IGNORECASE)
        urls_abs = [urljoin(url_evento, h.strip()) for h in hrefs]

        links_tar = sorted(set(u for u in urls_abs if urlparse(u).path.lower().endswith((".tar.gz", ".tgz"))))
        links_zip = sorted(set(u for u in urls_abs if urlparse(u).path.lower().endswith(".zip")))
        links_txt = sorted(set(u for u in urls_abs if urlparse(u).path.lower().endswith(".txt")))

        for u in links_tar:
            r = sesion.get(u, timeout=120)
            r.raise_for_status()
            with tarfile.open(fileobj=io.BytesIO(r.content), mode="r:*") as tf:
                for m in tf.getmembers():
                    if m.isfile() and m.name.lower().endswith(".txt"):
                        f_obj = tf.extractfile(m)
                        if f_obj is not None:
                            destino = os.path.join(outdir, os.path.basename(m.name))
                            with open(destino, "wb") as f:
                                f.write(f_obj.read())
                            n_regs += 1

        if n_regs == 0:
            for u in links_zip:
                r = sesion.get(u, timeout=120)
                if r.status_code == 200:
                    with zipfile.ZipFile(io.BytesIO(r.content)) as zf:
                        for nombre in zf.namelist():
                            if nombre.lower().endswith(".txt"):
                                destino = os.path.join(outdir, os.path.basename(nombre))
                                with open(destino, "wb") as f:
                                    f.write(zf.read(nombre))
                                n_regs += 1

        if n_regs == 0:
            for u in links_txt:
                r = sesion.get(u, timeout=30)
                if r.status_code == 200:
                    destino = os.path.join(outdir, os.path.basename(urlparse(u).path))
                    with open(destino, "wb") as f:
                        f.write(r.content)
                    n_regs += 1

    print(f"Descarga completa: {n_regs} archivos txt en '{outdir}/'.")


# ----------------------------------------------------------------------------
# 2. LECTURA DEL FORMATO TXT DEL EVTDB
# ----------------------------------------------------------------------------
def leer_txt_evtdb(ruta):
    """Lee encabezado (#) y datos de aceleración de un archivo .txt del CSN."""
    with open(ruta, "r", encoding="utf-8", errors="ignore") as f:
        lineas = f.readlines()

    header = [ln.strip() for ln in lineas if ln.lstrip().startswith("#")]
    texto_h = "\n".join(header)

    def buscar_regex(patron, default=None):
        m = re.search(patron, texto_h, re.IGNORECASE)
        return m.group(1).strip() if m else default

    def campo(i, j, default=""):
        try:
            return lineas[i].split()[j]
        except (IndexError, ValueError):
            return default

    inicio   = buscar_regex(r"Tiempo de Origen:\s*(\S+)", campo(0, 4))
    fs_str   = buscar_regex(r"Tasa de muestreo:\s*([0-9.]+)", campo(1, 4, "nan"))
    fs       = float(fs_str)
    estacion = buscar_regex(r"Estaci[oó]n:\s*(\S+)", campo(3, 2, os.path.basename(ruta)))
    canal    = buscar_regex(r"Componente:\s*(\S+)", campo(3, 4, "?"))
    lat      = float(buscar_regex(r"Latitud:\s*([-+]?[0-9]*\.?[0-9]+)", campo(4, 2, "nan")))
    lon      = float(buscar_regex(r"Longitud:\s*([-+]?[0-9]*\.?[0-9]+)", campo(4, 4, "nan")))

    datos_str = [ln.strip() for ln in lineas if ln.strip() and not ln.lstrip().startswith("#")]
    datos = np.fromstring(" ".join(datos_str), sep=" ")

    return dict(data=datos, fs=fs, station=estacion, channel=canal,
                lat=lat, lon=lon, starttime=inicio)


# ----------------------------------------------------------------------------
# 3. FILTRO PASA BANDA E INTEGRACIÓN SIN DERIVA
# ----------------------------------------------------------------------------
def aplicar_taper_y_filtrar_sos(x, fs, sos, taper_seg=TAPER_SEG, pad_seg=PAD_SEG):
    """Elimina offset/tendencia, aplica Tukey + zero-padding y filtra en fase cero."""
    n = len(x)
    x_corr = signal.detrend(x - np.mean(x), type="linear")

    alpha = min(0.10, (2.0 * taper_seg * fs) / max(n, 1))
    ventana = signal.windows.tukey(n, alpha=alpha)
    x_taper = x_corr * ventana

    n_pad = int(round(pad_seg * fs))
    x_pad = np.pad(x_taper, (n_pad, n_pad), mode="constant", constant_values=0.0)

    xf_pad = signal.sosfiltfilt(sos, x_pad, padtype=None)
    return xf_pad[n_pad:n_pad + n]


def filtro_pasabanda(x, fs, orden=ORDEN, f_bajo=F_BAJO, f_alto=F_ALTO,
                     taper_seg=TAPER_SEG, pad_seg=PAD_SEG):
    nyq = 0.5 * fs
    f_alto_eff = min(f_alto, 0.98 * nyq)
    sos = signal.butter(orden, [f_bajo, f_alto_eff], btype="bandpass", fs=fs, output="sos")
    return aplicar_taper_y_filtrar_sos(x, fs, sos, taper_seg=taper_seg, pad_seg=pad_seg)


def integrar_con_pasa_altos(x, fs, f_bajo=F_BAJO):
    """Integra mediante regla del trapecio y aplica pasa altos para eliminar deriva."""
    dt = 1.0 / fs
    y = np.concatenate(([0.0], np.cumsum(0.5 * (x[:-1] + x[1:]) * dt)))
    sos_hp = signal.butter(2, f_bajo, btype="highpass", fs=fs, output="sos")
    return aplicar_taper_y_filtrar_sos(y, fs, sos_hp)


# ----------------------------------------------------------------------------
# 4. DETECCIÓN ROBUSTA DE ONDA P MEDIANTE STA/LTA
# ----------------------------------------------------------------------------
def detectar_onda_p_stalta(x, fs, sta_seg=STA_SEG, lta_seg=LTA_SEG,
                           umbral=STA_LTA_UMBRAL, margen_borde_s=TAPER_SEG,
                           frac_piso=FRAC_PISO_STA_LTA,
                           duracion_min_s=DURACION_MIN_TRIG_S):
    """STA/LTA robusto con filtro 1-15 Hz, piso de energía y disparo sostenido."""
    n = len(x)
    n_sta = max(1, int(round(sta_seg * fs)))
    n_lta = max(n_sta + 1, int(round(lta_seg * fs)))
    ratio = np.zeros(n)

    if n <= n_lta + 1:
        return None, ratio

    f_hi = min(15.0, 0.95 * 0.5 * fs)
    sos_p = signal.butter(4, [1.0, f_hi], btype="bandpass", fs=fs, output="sos")
    x_p = signal.sosfiltfilt(sos_p, x)

    pga = float(np.max(np.abs(x_p)))
    if pga <= 0:
        return None, ratio

    cf = x_p ** 2
    cs = np.concatenate(([0.0], np.cumsum(cf)))
    piso_energia = (frac_piso * pga) ** 2

    idx_ini = max(n_lta, int(round(margen_borde_s * fs)))
    if idx_ini >= n:
        return None, ratio

    sta_vals = (cs[idx_ini + 1:] - cs[idx_ini + 1 - n_sta : n + 1 - n_sta]) / n_sta
    lta_vals = (cs[idx_ini + 1:] - cs[idx_ini + 1 - n_lta : n + 1 - n_lta]) / n_lta
    ratio[idx_ini:] = sta_vals / (lta_vals + piso_energia)

    n_sost = max(1, int(round(duracion_min_s * fs)))
    sobre_umbral = (ratio[idx_ini:] >= umbral).astype(int)
    if len(sobre_umbral) < n_sost:
        return None, ratio

    ventana_sost = np.convolve(sobre_umbral, np.ones(n_sost, dtype=int), mode="valid")
    cruces = np.where(ventana_sost == n_sost)[0]
    if cruces.size == 0:
        return None, ratio

    idx_p = int(cruces[0] + idx_ini)
    return idx_p, ratio


def obtener_referencias_p_verticales(rutas_txt):
    """Pre-escanea los canales verticales (*Z) para fijar la onda P por estación."""
    refs = {}
    for ruta in rutas_txt:
        rec = leer_txt_evtdb(ruta)
        x, fs = rec["data"], rec["fs"]
        if x.size <= int(LTA_SEG * fs) + 10 or not np.isfinite(fs) or fs <= 0:
            continue
        est = limpiar_nombre(rec["station"])
        can = limpiar_nombre(rec["channel"]).upper()
        if can.endswith("Z"):
            xf = filtro_pasabanda(x, fs)
            idx_p, _ = detectar_onda_p_stalta(xf, fs)
            if idx_p is not None:
                refs[est] = dict(t_p=idx_p / fs, starttime=rec["starttime"], channel=can)
    return refs


# ----------------------------------------------------------------------------
# 5. PARÁMETROS DE ENERGÍA (ARIAS, CAV) Y ESPECTROS (Sa, FAS)
# ----------------------------------------------------------------------------
def calcular_arias_y_cav(a_m_s2, fs):
    dt = 1.0 / fs
    a2 = a_m_s2 ** 2
    int_a2 = np.concatenate(([0.0], np.cumsum(0.5 * (a2[:-1] + a2[1:]) * dt)))
    arias = (np.pi / (2.0 * G_ACCEL)) * int_a2

    abs_a = np.abs(a_m_s2)
    cav = np.concatenate(([0.0], np.cumsum(0.5 * (abs_a[:-1] + abs_a[1:]) * dt)))
    return arias, cav


def calcular_espectro_respuesta(a_m_s2, fs, zeta=ZETA, t_min=T_MIN,
                                t_max=T_MAX, n_periods=N_PERIODS):
    periodos = np.concatenate(([0.0], np.geomspace(t_min, t_max, n_periods)))
    sa_m_s2 = np.zeros_like(periodos)
    sa_m_s2[0] = float(np.max(np.abs(a_m_s2)))

    for i, T in enumerate(periodos[1:], start=1):
        wn = 2.0 * np.pi / T
        b_s = [2.0 * zeta * wn, wn ** 2]
        a_s = [1.0, 2.0 * zeta * wn, wn ** 2]
        b_z, a_z = signal.bilinear(b_s, a_s, fs=fs)
        acc_abs = signal.lfilter(b_z, a_z, a_m_s2)
        sa_m_s2[i] = float(np.max(np.abs(acc_abs)))

    sa_g = sa_m_s2 / G_ACCEL
    idx_max = int(np.argmax(sa_g))
    return periodos, sa_g, float(periodos[idx_max]), float(sa_g[idx_max])


def calcular_fas(a_m_s2, fs, f_bajo=F_BAJO, f_alto=F_ALTO,
                 f_min_tm=F_MIN_TM, f_max_tm=F_MAX_TM):
    n = len(a_m_s2)
    dt = 1.0 / fs
    freqs = np.fft.rfftfreq(n, d=dt)
    fas = np.abs(np.fft.rfft(a_m_s2)) * dt

    f_hi_eff = min(f_alto, 0.98 * 0.5 * fs)
    mask_util = (freqs >= f_bajo) & (freqs <= f_hi_eff)
    if np.any(mask_util):
        idx_rel = int(np.argmax(fas[mask_util]))
        f_p = float(freqs[mask_util][idx_rel])
        fas_max = float(fas[mask_util][idx_rel])
        t_p = 1.0 / f_p
    else:
        f_p, fas_max, t_p = np.nan, np.nan, np.nan

    f_lo_tm = max(f_min_tm, f_bajo)
    f_hi_tm = min(f_max_tm, f_hi_eff)
    mask_tm = (freqs >= f_lo_tm) & (freqs <= f_hi_tm)
    if np.any(mask_tm) and np.sum(fas[mask_tm] ** 2) > 0:
        c2 = fas[mask_tm] ** 2
        t_m = float(np.sum(c2 / freqs[mask_tm]) / np.sum(c2))
        f_m = 1.0 / t_m
    else:
        t_m, f_m = np.nan, np.nan

    return freqs, fas, t_p, f_p, fas_max, t_m, f_m


# ----------------------------------------------------------------------------
# 6. PROCESAMIENTO Y VISUALIZACIÓN EN SPYDER
# ----------------------------------------------------------------------------
def procesar_registro(ruta, refs_p_vertical=None):
    rec = leer_txt_evtdb(ruta)
    x, fs = rec["data"], rec["fs"]
    if x.size <= int(LTA_SEG * fs) + 10 or not np.isfinite(fs) or fs <= 0:
        print(f"  [Omitido] {os.path.basename(ruta)}: datos insuficientes o fs inválida.")
        return False

    n = len(x)
    t = np.arange(n) / fs
    est_limpia = limpiar_nombre(rec["station"])
    can_limpio = limpiar_nombre(rec["channel"])
    nombre = f"{est_limpia}.{can_limpio}"

    # a) Aceleración, Velocidad y Desplazamiento
    acc = filtro_pasabanda(x, fs)
    vel = integrar_con_pasa_altos(acc, fs)
    disp_cm = integrar_con_pasa_altos(vel, fs) * 100.0

    # b) Picos (PGA, PGV, PGD)
    ipga = int(np.argmax(np.abs(acc)))
    t_pga, val_pga = float(t[ipga]), float(acc[ipga])
    pga_abs, pga_g = abs(val_pga), abs(val_pga) / G_ACCEL

    ipgv = int(np.argmax(np.abs(vel)))
    t_pgv, val_pgv = float(t[ipgv]), float(vel[ipgv])
    pgv_abs = abs(val_pgv)

    ipgd = int(np.argmax(np.abs(disp_cm)))
    t_pgd, val_pgd = float(t[ipgd]), float(disp_cm[ipgd])
    pgd_abs = abs(val_pgd)

    # c) Detección de onda P por STA/LTA (con referencia vertical Z si aplica)
    idx_p_local, _ = detectar_onda_p_stalta(acc, fs)
    idx_p = idx_p_local
    etiqueta_p = f"Onda P (STA/LTA ≥ {STA_LTA_UMBRAL:.1f})"
    if (USAR_REF_P_VERTICAL and refs_p_vertical and
            est_limpia in refs_p_vertical and not can_limpio.upper().endswith("Z")):
        ref = refs_p_vertical[est_limpia]
        if ref["starttime"] == rec["starttime"] and 0.0 < ref["t_p"] < t[-1]:
            idx_p = int(round(ref["t_p"] * fs))
            etiqueta_p = f"Onda P (STA/LTA ref. {ref['channel']})"
    t_p_onda = idx_p / fs if idx_p is not None else np.nan

    # d) Intensidad de Arias, CAV y Espectros
    arias, cav = calcular_arias_y_cav(acc, fs)
    ia_total, cav_total = float(arias[-1]), float(cav[-1])
    periodos, sa_g, t_sa_max, sa_max = calcular_espectro_respuesta(acc, fs)
    freqs, fas, t_pred, f_pred, fas_max, t_medio, f_medio = calcular_fas(acc, fs)

    # --- Figura de 7 subgráficos ---
    fig = plt.figure(figsize=(13.5, 18.5))
    gs = gridspec.GridSpec(6, 2, height_ratios=[1.15, 1.15, 1.1, 1.1, 1.1, 1.45],
                           hspace=0.45, wspace=0.22)

    ax1 = fig.add_subplot(gs[0, :])
    ax2 = fig.add_subplot(gs[1, :], sharex=ax1)
    ax3 = fig.add_subplot(gs[2, :], sharex=ax1)
    ax4 = fig.add_subplot(gs[3, :], sharex=ax1)
    ax5 = fig.add_subplot(gs[4, :], sharex=ax1)
    ax6 = fig.add_subplot(gs[5, 0])
    ax7 = fig.add_subplot(gs[5, 1])

    # 1) Acelerograma + Onda P (STA/LTA)
    ax1.plot(t, acc, lw=0.6, color="#1f77b4", label="Aceleración filtrada (0.1–25 Hz)")
    if idx_p is not None:
        ax1.axvline(t_p_onda, color="red", lw=1.4, label=f"{etiqueta_p} @ {t_p_onda:.2f} s")
        ax1.plot(t_p_onda, acc[idx_p], "rv", ms=7)
    ax1.set_title(
        f"{nombre} | Butterworth orden {ORDEN} ({F_BAJO}–{F_ALTO} Hz) | "
        f"fs = {fs:.0f} Hz | Origen: {rec['starttime']}",
        fontsize=11.5, fontweight="bold"
    )
    ax1.set_ylabel("Aceleración [m/s²]")
    ax1.legend(loc="upper right", fontsize=8.5)
    ax1.grid(alpha=0.3)

    # 2) Acelerograma + PGA
    ax2.plot(t, acc, lw=0.55, color="#5d6d7e", alpha=0.85, label="Acelerograma")
    ax2.axvline(t_pga, color="#c0392b", ls="--", lw=1.0, alpha=0.75)
    ax2.scatter([t_pga], [val_pga], color="#e74c3c", edgecolor="black", s=65, zorder=6,
                label=f"PGA = {pga_abs:.4f} m/s² ({pga_g:.4f} g) @ {t_pga:.2f} s")
    ax2.set_title("Acelerograma — Máxima aceleración (PGA)", fontsize=10)
    ax2.set_ylabel("Aceleración [m/s²]")
    ax2.legend(loc="upper right", fontsize=8.5)
    ax2.grid(alpha=0.3)

    # 3) Sismograma de Velocidad + PGV
    ax3.plot(t, vel, lw=0.65, color="#117a65", label="Velocidad")
    ax3.axvline(t_pgv, color="#d35400", ls="--", lw=1.0, alpha=0.75)
    ax3.scatter([t_pgv], [val_pgv], color="#e67e22", edgecolor="black", s=65, zorder=6,
                label=f"PGV = {pgv_abs:.4f} m/s ({pgv_abs*100:.2f} cm/s) @ {t_pgv:.2f} s")
    ax3.set_title("Sismograma — Máxima velocidad (PGV)", fontsize=10)
    ax3.set_ylabel("Velocidad [m/s]")
    ax3.legend(loc="upper right", fontsize=8.5)
    ax3.grid(alpha=0.3)

    # 4) Desplazamiento + PGD
    ax4.plot(t, disp_cm, lw=0.7, color="#6c3483", label="Desplazamiento")
    ax4.axvline(t_pgd, color="#8e44ad", ls="--", lw=1.0, alpha=0.75)
    ax4.scatter([t_pgd], [val_pgd], color="#af7ac5", edgecolor="black", s=65, zorder=6,
                label=f"PGD = {pgd_abs:.3f} cm @ {t_pgd:.2f} s")
    ax4.set_title("Desplazamiento — Máximo desplazamiento (PGD)", fontsize=10)
    ax4.set_ylabel("Desplazamiento [cm]")
    ax4.legend(loc="upper right", fontsize=8.5)
    ax4.grid(alpha=0.3)

    # 5) Intensidad de Arias y CAV (doble eje Y)
    ax5_cav = ax5.twinx()
    l1, = ax5.plot(t, arias, lw=1.4, color="#b03a2e",
                   label=f"Intensidad de Arias ($I_A$ = {ia_total:.4f} m/s)")
    l2, = ax5_cav.plot(t, cav, lw=1.4, color="#1f618d", ls="-.",
                       label=f"CAV ({cav_total:.4f} m/s)")
    ax5.set_title("Energía acumulada — Intensidad de Arias ($I_A$) y CAV", fontsize=10)
    ax5.set_ylabel("Intensidad de Arias [m/s]", color="#b03a2e")
    ax5_cav.set_ylabel("CAV [m/s]", color="#1f618d")
    ax5.set_xlabel("Tiempo desde el inicio del registro [s]")
    ax5.grid(alpha=0.3)
    ax5.legend(handles=[l1, l2], loc="upper left", fontsize=8.5)

    # 6) Espectro de Respuesta Elástico (Sa vs T)
    ax6.plot(periodos, sa_g, lw=1.5, color="#1b4f72",
             label=f"$S_a(T)$ ($\\zeta$ = {ZETA*100:.0f}%)")
    ax6.scatter([t_sa_max], [sa_max], color="#e74c3c", edgecolor="black", s=55, zorder=5,
                label=f"$S_{{a,\\max}}$ = {sa_max:.3f} g @ {t_sa_max:.2f} s")
    ax6.axvline(t_sa_max, color="#e74c3c", ls="--", lw=1.0, alpha=0.75)
    ax6.set_title("Espectro de Respuesta Elástico ($S_a$ vs. $T$)", fontsize=10, fontweight="bold")
    ax6.set_xlabel("Período $T$ [s]")
    ax6.set_ylabel("Aceleración Espectral $S_a$ [g]")
    ax6.set_xlim(0, T_MAX)
    ax6.set_ylim(bottom=0)
    ax6.legend(loc="upper right", fontsize=7.5)
    ax6.grid(alpha=0.3)

    # 7) Espectro de Amplitudes de Fourier (FAS) con Tp y Tm
    mask_plot = (freqs >= F_BAJO) & (freqs <= min(F_ALTO, 0.98 * 0.5 * fs))
    ax7.loglog(freqs[mask_plot], fas[mask_plot], lw=0.9, color="#196f3d", alpha=0.9,
               label="FAS ($|\\mathrm{FFT}(a)| \\cdot \\Delta t$)")
    if np.isfinite(f_pred):
        ax7.axvline(f_pred, color="#c0392b", ls="--", lw=1.1,
                    label=f"$T_p$ = {t_pred:.3f} s ($f_p$ = {f_pred:.2f} Hz)")
        ax7.scatter([f_pred], [fas_max], color="#c0392b", s=40, zorder=5)
    if np.isfinite(f_medio):
        ax7.axvline(f_medio, color="#2980b9", ls="-.", lw=1.3,
                    label=f"$T_m$ (Rathje) = {t_medio:.3f} s ($f_m$ = {f_medio:.2f} Hz)")
    ax7.set_title("Espectro de Amplitudes de Fourier (FAS)", fontsize=10, fontweight="bold")
    ax7.set_xlabel("Frecuencia $f$ [Hz]")
    ax7.set_ylabel("Amplitud de Fourier [m/s]")
    ax7.legend(loc="lower left", fontsize=8)
    ax7.grid(True, which="both", alpha=0.25)

    # Mostrar directamente en Spyder (panel Plots / Consola IPython)
    plt.show()

    print(
        f"  [{nombre}] P={t_p_onda:.2f}s | PGA={pga_g:.4f}g | PGV={pgv_abs*100:.2f}cm/s | "
        f"PGD={pgd_abs:.3f}cm | Ia={ia_total:.4f} | CAV={cav_total:.4f} | "
        f"Sa_max={sa_max:.4f}g | Tp={t_pred:.3f}s | Tm={t_medio:.3f}s"
    )
    return True


# ----------------------------------------------------------------------------
# EJECUCIÓN PRINCIPAL
# ----------------------------------------------------------------------------
if __name__ == "__main__":
    descargar_evento(EVENT_ID, OUTDIR, forzar=FORZAR_DESCARGA)

    rutas_txt = [
        os.path.join(OUTDIR, archivo)
        for archivo in sorted(os.listdir(OUTDIR))
        if archivo.lower().endswith(".txt")
    ]

    refs_p_vertical = obtener_referencias_p_verticales(rutas_txt) if USAR_REF_P_VERTICAL else {}
    if refs_p_vertical:
        print(f"Referencias de onda P vertical (STA/LTA) encontradas para {len(refs_p_vertical)} estaciones.")

    total_ok = 0
    for ruta in rutas_txt:
        if procesar_registro(ruta, refs_p_vertical=refs_p_vertical):
            total_ok += 1

    print(f"\nListo: {total_ok} gráficos mostrados en Spyder.")