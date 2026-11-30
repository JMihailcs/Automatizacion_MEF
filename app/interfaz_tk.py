#!/usr/bin/env python3
"""Ventana con un boton que corre el flujo completo.

Tkinter viene con Python, asi que la interfaz no agrega ninguna dependencia.
Dos cosas que no son obvias:

  - El trabajo corre en un HILO APARTE. Si corriera en el hilo de la ventana,
    Windows la pintaria como "no responde" durante los minutos que toma bajar
    390 MB. El hilo manda mensajes por una cola y la ventana la revisa cada
    100 ms.
  - El aspecto no usa el tema nativo: los widgets de Tk se ven de los anios 90.
    Se parte de 'clam' (el unico tema ttk realmente personalizable, y presente
    tanto en Windows como en Linux) y el boton principal se DIBUJA en un canvas
    para poder tener esquinas redondeadas, que Tk no da de fabrica.
"""
import os, queue, shutil, subprocess, sys, threading, time, traceback

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(RAIZ, "app"))

import tkinter as tk
import tkinter.font as tkfont
from tkinter import filedialog, messagebox, ttk

import actualizar, flujo, version  # noqa: E402

# ---------------------------------------------------------------- paleta
FONDO      = "#eef1f6"
SUPERFICIE = "#ffffff"
BORDE      = "#dde3ec"
TINTA      = "#131a24"
TINTA2     = "#5b6878"
ACENTO     = "#1f5fd0"
ACENTO_HOV = "#1a51b4"
ACENTO_PRE = "#164494"
APAGADO    = "#b9c3d1"
OK         = "#0d8a45"
AVISO      = "#b26a00"
ERROR      = "#c23b32"
AVISO_FONDO = "#e9f0ff"
AVISO_BORDE = "#c7d8f7"

LOG_FONDO  = "#0f1620"
LOG_TINTA  = "#cdd6e3"
LOG_TENUE  = "#7d8ca1"
LOG_FUERTE = "#e8eef7"
LOG_OK     = "#4ade80"
LOG_AVISO  = "#fbbf24"
LOG_ERROR  = "#f87171"

UI_CANDIDATAS = ("Segoe UI Variable Text", "Segoe UI", "Inter", "Noto Sans",
                 "Cantarell", "Ubuntu", "DejaVu Sans", "Liberation Sans")
MONO_CANDIDATAS = ("Cascadia Mono", "Consolas", "JetBrains Mono", "Source Code Pro",
                   "Noto Sans Mono", "DejaVu Sans Mono", "Liberation Mono", "Courier New")


def _primera(raiz, candidatas, defecto):
    disponibles = set(tkfont.families(raiz))
    for c in candidatas:
        if c in disponibles:
            return c
    return defecto


def _acortar(ruta, limite=70):
    if len(ruta) <= limite:
        return ruta
    mitad = (limite - 3) // 2
    return ruta[:mitad] + "..." + ruta[-mitad:]


def _selector_del_sistema(inicial):
    """Devuelve una ruta elegida con el dialogo del escritorio, o None.

    En Windows y macOS no hace falta: ahi Tk ya delega en el dialogo NATIVO
    del sistema. En X11 dibuja uno propio que se ve de los anios 90, asi que
    si el escritorio trae zenity o kdialog se usa ese. Si no hay ninguno,
    devuelve None y el que llama cae al de Tk.
    """
    if os.name == "nt" or sys.platform == "darwin":
        return None
    carpeta = os.path.dirname(inicial) or os.path.expanduser("~")
    nombre = os.path.basename(inicial) or "cusco_ingresos.parquet"
    completa = os.path.join(carpeta, nombre)
    if shutil.which("zenity"):
        orden = ["zenity", "--file-selection", "--save",
                 "--title=¿Dónde va el .parquet que lee Power BI?",
                 f"--filename={completa}",
                 "--file-filter=Parquet | *.parquet", "--file-filter=Todos | *"]
    elif shutil.which("kdialog"):
        orden = ["kdialog", "--getsavefilename", completa,
                 "*.parquet|Parquet"]
    else:
        return None
    try:
        r = subprocess.run(orden, capture_output=True, text=True, timeout=600)
    except (OSError, subprocess.SubprocessError):
        return None
    return (r.stdout or "").strip() or None


def _rect_redondo(lienzo, x1, y1, x2, y2, r, **kw):
    """Tk no tiene esquinas redondeadas; se dibuja un poligono suavizado."""
    pts = [x1+r, y1, x2-r, y1, x2, y1, x2, y1+r, x2, y2-r, x2, y2,
           x2-r, y2, x1+r, y2, x1, y2, x1, y2-r, x1, y1+r, x1, y1]
    return lienzo.create_polygon(pts, smooth=True, **kw)


class Boton(tk.Canvas):
    """Boton plano con esquinas redondeadas, dibujado a mano."""

    def __init__(self, padre, texto, comando, fuente, tipo="primario",
                 alto=40, relleno=22, fondo=FONDO):
        self.tipo = tipo
        self.comando = comando
        self.habilitado = True
        self._dentro = False
        ancho = tkfont.Font(font=fuente).measure(texto) + relleno * 2
        super().__init__(padre, width=ancho, height=alto, highlightthickness=0,
                         bd=0, bg=fondo, cursor="hand2")
        self._forma = _rect_redondo(self, 1, 1, ancho - 1, alto - 1, 9,
                                    fill=ACENTO, outline="")
        self._texto = self.create_text(ancho / 2, alto / 2 + 1, text=texto,
                                       font=fuente, fill="#ffffff")
        self.bind("<Enter>", self._entra)
        self.bind("<Leave>", self._sale)
        self.bind("<Button-1>", self._presiona)
        self.bind("<ButtonRelease-1>", self._suelta)
        self._pintar()

    def _colores(self, estado):
        if not self.habilitado:
            return (APAGADO, "#ffffff", "") if self.tipo == "primario" else (FONDO, APAGADO, APAGADO)
        if self.tipo == "primario":
            relleno = {"normal": ACENTO, "hover": ACENTO_HOV, "presionado": ACENTO_PRE}[estado]
            return relleno, "#ffffff", ""
        relleno = {"normal": SUPERFICIE, "hover": "#f3f6fb", "presionado": "#e9eef7"}[estado]
        return relleno, TINTA2, BORDE

    def _pintar(self, estado="normal"):
        relleno, tinta, borde = self._colores(estado)
        self.itemconfigure(self._forma, fill=relleno, outline=borde,
                           width=1 if borde else 0)
        self.itemconfigure(self._texto, fill=tinta)
        self.configure(cursor="hand2" if self.habilitado else "arrow")

    def _entra(self, _):
        self._dentro = True
        if self.habilitado:
            self._pintar("hover")

    def _sale(self, _):
        self._dentro = False
        if self.habilitado:
            self._pintar("normal")

    def _presiona(self, _):
        if self.habilitado:
            self._pintar("presionado")

    def _suelta(self, _):
        if not self.habilitado:
            return
        self._pintar("hover" if self._dentro else "normal")
        if self._dentro:
            self.comando()

    def habilitar(self, si):
        self.habilitado = si
        self._pintar("hover" if (si and self._dentro) else "normal")


class Chip(tk.Frame):
    """Punto de color + texto: el estado de un vistazo."""

    def __init__(self, padre, fuente, fondo=FONDO):
        super().__init__(padre, bg=fondo)
        self.punto = tk.Canvas(self, width=10, height=10, highlightthickness=0,
                               bd=0, bg=fondo)
        self._circulo = self.punto.create_oval(1, 1, 9, 9, fill=TINTA2, outline="")
        self.punto.grid(row=0, column=0, padx=(0, 7))
        self.texto = tk.Label(self, text="Listo", font=fuente, bg=fondo, fg=TINTA2)
        self.texto.grid(row=0, column=1)

    def poner(self, texto, color):
        self.texto.configure(text=texto, fg=color)
        self.punto.itemconfigure(self._circulo, fill=color)


class Ventana:
    def __init__(self, raiz):
        self.raiz = raiz
        self.cola = queue.Queue()
        self.corriendo = False
        self.inicio = None
        self.cfg = flujo.leer_config()

        fam_ui = _primera(raiz, UI_CANDIDATAS, "Helvetica")
        fam_mono = _primera(raiz, MONO_CANDIDATAS, "Courier")
        self.f_titulo = (fam_ui, 16, "bold")
        self.f_sub = (fam_ui, 10)
        self.f_base = (fam_ui, 10)
        self.f_etiqueta = (fam_ui, 9, "bold")
        self.f_boton = (fam_ui, 10, "bold")
        self.f_mono = (fam_mono, 9)
        self.f_ruta = (fam_mono, 9)

        raiz.title(f"{version.NOMBRE}  ·  {version.VERSION}")
        raiz.configure(bg=FONDO)
        raiz.minsize(820, 640)
        raiz.columnconfigure(0, weight=1)
        raiz.rowconfigure(4, weight=1)

        self._estilos()
        self._encabezado()
        self._banner()
        self._destino()
        self._acciones()
        self._bitacora()
        self._pie()

        self.escribir("Presiona «Actualizar datos» para empezar.\n", "tenue")
        self.raiz.after(100, self.revisar_cola)

    # ------------------------------------------------------------ estilos
    def _estilos(self):
        e = ttk.Style()
        e.theme_use("clam")   # el unico ttk realmente personalizable
        e.configure("Mef.Horizontal.TProgressbar", troughcolor="#dfe5ee",
                    bordercolor="#dfe5ee", background=ACENTO, lightcolor=ACENTO,
                    darkcolor=ACENTO, borderwidth=0, thickness=6)
        # barra de scroll sin flechas: solo el pulgar
        e.layout("Mef.Vertical.TScrollbar",
                 [("Vertical.Scrollbar.trough",
                   {"children": [("Vertical.Scrollbar.thumb",
                                  {"expand": "1", "sticky": "nswe"})],
                    "sticky": "ns"})])
        e.configure("Mef.Vertical.TScrollbar", troughcolor=LOG_FONDO,
                    bordercolor=LOG_FONDO, background="#2b3747",
                    borderwidth=0, width=10)
        e.map("Mef.Vertical.TScrollbar", background=[("active", "#3e4d61")])

    # ------------------------------------------------------------ bloques
    def _encabezado(self):
        barra = tk.Frame(self.raiz, bg=SUPERFICIE)
        barra.grid(row=0, column=0, sticky="ew")
        barra.columnconfigure(0, weight=1)
        interior = tk.Frame(barra, bg=SUPERFICIE)
        interior.grid(row=0, column=0, sticky="ew", padx=26, pady=(20, 16))
        interior.columnconfigure(0, weight=1)
        tk.Label(interior, text="Ingresos públicos de Cusco", font=self.f_titulo,
                 bg=SUPERFICIE, fg=TINTA, anchor="w").grid(row=0, column=0, sticky="w")
        tk.Label(interior, bg=SUPERFICIE, fg=TINTA2, font=self.f_sub,
                 anchor="w", justify="left",
                 text="Descarga el archivo del MEF, filtra Cusco y reemplaza el .parquet "
                      "que lee Power BI.").grid(row=1, column=0, sticky="w", pady=(5, 0))
        tk.Label(interior, bg=SUPERFICIE, fg=TINTA2, font=self.f_sub,
                 anchor="w", justify="left",
                 text="Mide los ingresos de las unidades ejecutoras registradas en Cusco: "
                      "no incluye lo que SUNAT recauda en Cusco."
                 ).grid(row=2, column=0, sticky="w", pady=(2, 0))
        tk.Frame(barra, bg=BORDE, height=1).grid(row=1, column=0, sticky="ew")

    def _banner(self):
        """Franja de aviso de version nueva. Nace oculta."""
        self.banda = tk.Frame(self.raiz, bg=AVISO_FONDO,
                              highlightbackground=AVISO_BORDE, highlightthickness=1)
        self.banda.columnconfigure(0, weight=1)
        self.lbl_nueva = tk.Label(self.banda, text="", font=self.f_base,
                                  bg=AVISO_FONDO, fg=TINTA, anchor="w")
        self.lbl_nueva.grid(row=0, column=0, sticky="w", padx=14, pady=9)
        self.btn_nueva = Boton(self.banda, "Actualizar ahora", self._actualizar_ahora,
                               self.f_base, alto=32, relleno=14, fondo=AVISO_FONDO)
        self.btn_nueva.grid(row=0, column=1, padx=(8, 6), pady=7)
        Boton(self.banda, "Ahora no", self._ocultar_banner, self.f_base,
              tipo="secundario", alto=32, relleno=14,
              fondo=AVISO_FONDO).grid(row=0, column=2, padx=(0, 8), pady=7)
        self.nueva = None
        # no bloquea el arranque: se consulta en un hilo, y si falla no pasa nada
        self.raiz.after(1500, self._buscar_actualizacion)

    def _mostrar_banner(self, nueva):
        self.nueva = nueva
        self.lbl_nueva.configure(
            text=f"Hay una versión nueva: {nueva['version']}  "
                 f"(tienes la {version.VERSION})")
        self.banda.grid(row=1, column=0, sticky="ew", padx=26, pady=(16, 0))

    def _ocultar_banner(self):
        self.banda.grid_remove()

    def _buscar_actualizacion(self):
        def tarea():
            n = actualizar.hay_nueva()
            if n:
                self.cola.put(("nueva", n))
        threading.Thread(target=tarea, daemon=True).start()

    def _actualizar_ahora(self):
        if self.corriendo or not self.nueva:
            return
        if not messagebox.askyesno(
                "Actualizar",
                f"Se descargará la versión {self.nueva['version']} "
                f"({self.nueva['bytes']/1e6:,.0f} MB) y el programa se cerrará "
                f"para instalarla.\n\n¿Continuar?"):
            return
        self.corriendo = True
        self.boton.habilitar(False)
        self.btn_nueva.habilitar(False)
        self.chip.poner("Descargando la actualización", ACENTO)
        self.escribir(f"\nDescargando {self.nueva['nombre']}...\n", "tenue")

        def tarea():
            try:
                ruta = actualizar.descargar(
                    self.nueva,
                    progreso=lambda h, t: self.cola.put(("progreso", (h, t))))
                actualizar.lanzar(ruta)
                self.cola.put(("salir", None))
            except Exception as e:
                self.cola.put(("error", f"No se pudo actualizar: {e}"))
        threading.Thread(target=tarea, daemon=True).start()

    def _destino(self):
        env = tk.Frame(self.raiz, bg=FONDO)
        env.grid(row=2, column=0, sticky="ew", padx=26, pady=(20, 0))
        env.columnconfigure(0, weight=1)

        tk.Label(env, text="ARCHIVO QUE LEE POWER BI", font=self.f_etiqueta,
                 bg=FONDO, fg=TINTA2, anchor="w").grid(row=0, column=0, sticky="w")

        tarjeta = tk.Frame(env, bg=SUPERFICIE, highlightbackground=BORDE,
                           highlightthickness=1, bd=0)
        tarjeta.grid(row=1, column=0, sticky="ew", pady=(7, 0))
        tarjeta.columnconfigure(0, weight=1)

        self.var_ruta = tk.StringVar(value=self.cfg["parquet"]["ingreso"])
        self.lbl_ruta = tk.Label(tarjeta, text=_acortar(self.var_ruta.get()),
                                 font=self.f_ruta, bg=SUPERFICIE, fg=TINTA,
                                 anchor="w", justify="left")
        self.lbl_ruta.grid(row=0, column=0, sticky="ew", padx=14, pady=13)
        self.btn_ruta = Boton(tarjeta, "Cambiar…", self.elegir_ruta, self.f_base,
                              tipo="secundario", alto=34, relleno=16, fondo=SUPERFICIE)
        self.btn_ruta.grid(row=0, column=1, padx=(8, 10), pady=8)

    def _acciones(self):
        fila = tk.Frame(self.raiz, bg=FONDO)
        fila.grid(row=3, column=0, sticky="ew", padx=26, pady=(18, 0))
        fila.columnconfigure(1, weight=1)
        self.boton = Boton(fila, "Actualizar datos", self.arrancar, self.f_boton)
        self.boton.grid(row=0, column=0)
        self.chip = Chip(fila, self.f_base)
        self.chip.grid(row=0, column=1, sticky="w", padx=14)
        self.barra = ttk.Progressbar(fila, style="Mef.Horizontal.TProgressbar",
                                     mode="determinate", maximum=100)
        self.barra.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(16, 0))

    def _bitacora(self):
        caja = tk.Frame(self.raiz, bg=LOG_FONDO, highlightbackground="#1d2838",
                        highlightthickness=1, bd=0)
        caja.grid(row=4, column=0, sticky="nsew", padx=26, pady=(18, 0))
        caja.columnconfigure(0, weight=1)
        caja.rowconfigure(0, weight=1)
        self.log = tk.Text(caja, height=14, wrap="word", font=self.f_mono,
                           bg=LOG_FONDO, fg=LOG_TINTA, relief="flat", bd=0,
                           padx=16, pady=14, insertbackground=LOG_TINTA,
                           selectbackground="#2d3d52", spacing1=1, spacing3=2)
        self.log.grid(row=0, column=0, sticky="nsew")
        scr = ttk.Scrollbar(caja, orient="vertical", style="Mef.Vertical.TScrollbar",
                            command=self.log.yview)
        scr.grid(row=0, column=1, sticky="ns", padx=(0, 3), pady=3)
        self.log["yscrollcommand"] = scr.set
        self.log.tag_configure("falla", foreground=LOG_ERROR)
        self.log.tag_configure("bien", foreground=LOG_OK)
        self.log.tag_configure("aviso", foreground=LOG_AVISO)
        self.log.tag_configure("tenue", foreground=LOG_TENUE)
        self.log.tag_configure("paso", foreground=LOG_FUERTE)
        self.log.configure(state="disabled")

    def _pie(self):
        pie = tk.Frame(self.raiz, bg=FONDO)
        pie.grid(row=5, column=0, sticky="ew", padx=26, pady=(14, 20))
        Boton(pie, "Abrir la carpeta", self.abrir_carpeta, self.f_base,
              tipo="secundario", alto=34, relleno=16).grid(row=0, column=0)
        Boton(pie, "Salir", self.raiz.destroy, self.f_base,
              tipo="secundario", alto=34, relleno=16).grid(row=0, column=1, padx=8)
        pie.columnconfigure(2, weight=1)
        tk.Label(pie, text=f"{version.NOMBRE} {version.VERSION}", font=self.f_sub,
                 bg=FONDO, fg=APAGADO, anchor="e").grid(row=0, column=2, sticky="e")

    # ------------------------------------------------------------ utilidades
    def escribir(self, texto, tag=None):
        self.log.configure(state="normal")
        self.log.insert("end", texto, tag or ())
        self.log.see("end")
        self.log.configure(state="disabled")

    def elegir_ruta(self):
        if self.corriendo:
            return
        actual = self.var_ruta.get()
        ruta = _selector_del_sistema(actual)
        if ruta is None:
            ruta = filedialog.asksaveasfilename(
                title="¿Dónde va el .parquet que lee Power BI?",
                initialdir=os.path.dirname(actual) or RAIZ,
                initialfile=os.path.basename(actual) or "cusco_ingresos.parquet",
                defaultextension=".parquet",
                filetypes=[("Parquet", "*.parquet"), ("Todos", "*.*")],
                confirmoverwrite=False)
        if ruta:
            self.var_ruta.set(os.path.normpath(ruta))
            self.lbl_ruta.configure(text=_acortar(self.var_ruta.get()))
            self.cfg["parquet"]["ingreso"] = self.var_ruta.get()
            flujo.guardar_config(self.cfg)
            self.escribir(f"Destino guardado: {self.var_ruta.get()}\n", "tenue")

    def abrir_carpeta(self):
        carpeta = os.path.dirname(self.var_ruta.get()) or RAIZ
        if not os.path.isdir(carpeta):
            messagebox.showinfo("Carpeta", f"Todavía no existe:\n{carpeta}")
            return
        try:
            if os.name == "nt":
                os.startfile(carpeta)               # noqa: S606
            elif sys.platform == "darwin":
                os.system(f'open "{carpeta}"')      # noqa: S605
            else:
                os.system(f'xdg-open "{carpeta}"')  # noqa: S605
        except OSError as e:
            messagebox.showwarning("Carpeta", f"No se pudo abrir:\n{e}")

    # ------------------------------------------------------------ el flujo
    def arrancar(self):
        if self.corriendo:
            return
        self.corriendo = True
        self.inicio = time.time()
        self.boton.habilitar(False)
        self.btn_ruta.habilitar(False)
        self.chip.poner("Trabajando…", ACENTO)
        self.barra.configure(mode="determinate", maximum=100, value=0)
        self.log.configure(state="normal")
        self.log.delete("1.0", "end")
        self.log.configure(state="disabled")
        self._tictac()
        threading.Thread(target=self.trabajar, args=(self.var_ruta.get(),),
                         daemon=True).start()

    def _tictac(self):
        if not self.corriendo:
            return
        seg = int(time.time() - self.inicio)
        if self.chip.texto["text"].startswith(("Trabajando", "Descargando")):
            base = self.chip.texto["text"].split("  ·")[0]
            self.chip.poner(f"{base}  ·  {seg//60}:{seg%60:02d}", ACENTO)
        self.raiz.after(1000, self._tictac)

    def trabajar(self, destino):
        pon = self.cola.put
        try:
            r = flujo.correr(destino,
                             avisar=lambda t: pon(("log", t + "\n")),
                             progreso=lambda h, t: pon(("progreso", (h, t))))
            pon(("fin", r))
        except ImportError as e:
            pon(("error", "Falta una dependencia (pyarrow): " + str(e) +
                 "\n\nCierra esta ventana y vuelve a ejecutar Actualizar_MEF.bat: "
                 "reinstala el entorno."))
        except Exception as e:
            pon(("error", f"{type(e).__name__}: {e}"))
            if os.environ.get("MEF_DEBUG"):
                pon(("log", traceback.format_exc()))

    def revisar_cola(self):
        try:
            while True:
                tipo, dato = self.cola.get_nowait()
                if tipo == "log":
                    pelado = dato.strip()
                    tag = "paso" if pelado[:1].isdigit() and "/5" in pelado[:4] else None
                    self.escribir(dato, tag)
                    if pelado.startswith(("2/5", "3/5")):
                        self.chip.poner("Procesando", ACENTO)
                        self.barra.configure(mode="indeterminate")
                        self.barra.start(12)
                elif tipo == "progreso":
                    hecho, total = dato
                    self.barra.stop()
                    self.barra.configure(mode="determinate", maximum=100,
                                         value=100 * hecho / max(total, 1))
                    self.chip.poner(f"Descargando {hecho/1e6:,.0f} / {total/1e6:,.0f} MB",
                                    ACENTO)
                elif tipo == "fin":
                    self.terminar_bien(dato)
                elif tipo == "nueva":
                    self._mostrar_banner(dato)
                elif tipo == "salir":
                    self.escribir("Instalador lanzado. El programa se cierra.\n", "tenue")
                    self.raiz.after(900, self.raiz.destroy)
                elif tipo == "error":
                    self.terminar_mal(dato)
        except queue.Empty:
            pass
        self.raiz.after(100, self.revisar_cola)

    def _soltar(self):
        self.barra.stop()
        self.corriendo = False
        self.boton.habilitar(True)
        self.btn_ruta.habilitar(True)

    def terminar_bien(self, r):
        tardo = int(time.time() - self.inicio)
        self._soltar()
        self.barra.configure(mode="determinate", maximum=100, value=100)
        self.chip.poner(f"Listo en {tardo//60}:{tardo%60:02d}", OK)
        self.escribir("\n" + "─" * 64 + "\n", "tenue")
        self.escribir("TERMINÓ BIEN\n", "bien")
        self.escribir(
            f"  corte del MEF      {r['corte']}\n"
            f"  filas de Cusco     {r['filas']:,}  (meses 1 a {r['mes_max']})\n"
            f"  PIA                {r['pia']:>18,.0f}\n")
        self.escribir(f"  PIM VIGENTE        {r['pim_vigente']:>18,.0f}   <- este es el PIM\n",
                      "paso")
        self.escribir(f"  RECAUDADO          {r['recaudado']:>18,.0f}\n"
                      f"  parquet            {r['parquet']}\n")
        if r.get("desde_cache"):
            self.escribir("  (el MEF no publicó nada nuevo: no se descargó el archivo)\n",
                          "tenue")
        if r.get("avisos"):
            self.escribir("\nATENCIÓN: el MEF revisó meses ya cerrados.\n", "aviso")
            for a in r["avisos"]:
                self.escribir("  " + a + "\n", "aviso")
            self.escribir("  El tablero va a cambiar respecto de ayer por esto.\n", "aviso")
        self.escribir("\nActualiza Power BI para que tome el archivo nuevo.\n", "tenue")

    def terminar_mal(self, msg):
        self._soltar()
        self.barra.configure(mode="determinate", value=0)
        self.chip.poner("Falló", ERROR)
        self.escribir("\n" + "─" * 64 + "\n", "tenue")
        self.escribir("FALLÓ\n", "falla")
        self.escribir(msg + "\n", "falla")
        self.escribir("\nNo se tocó el parquet anterior: el tablero sigue funcionando "
                      "con el dato del corte pasado.\n", "tenue")
        messagebox.showerror("No se pudo actualizar", msg)


def main():
    raiz = tk.Tk()
    Ventana(raiz)
    raiz.mainloop()


if __name__ == "__main__":
    main()
