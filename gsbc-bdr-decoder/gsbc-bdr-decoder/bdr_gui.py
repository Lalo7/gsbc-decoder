"""
GSBC BDR Decoder - interfaz grafica (tkinter).

    python bdr_gui.py

Requiere bdr_decoder.py y bdr_pdf.py en la misma carpeta.
No usa librerias externas (solo la libreria estandar de Python).

La interfaz muestra los mismos valores que el reporte PDF (portada, bloque de datos de
cada evento y tabla de muestras) y, ademas, la columna "Raw bytes".
Al generar el PDF pide dos datos para la portada: Extraction Location (donde se hizo
la extraccion del XML) y Extraction Performed by (quien la hizo).
"""

# datetime: para la fecha y hora de la extraccion
import datetime as dt
# os: rutas y nombres de archivo
import os
# subprocess: abrir el PDF en Mac / Linux
import subprocess
# sys: saber en que sistema estamos
import sys
# tkinter: la ventana (viene con Python)
import tkinter as tk
# cuadros de dialogo (abrir/guardar archivo, mensajes) y widgets con mejor look
from tkinter import filedialog, messagebox, ttk

# traer del decoder lo que necesita la interfaz
from bdr_decoder import (
    EVENT_COLUMNS, RAW_COLUMN, SUMMARY_HEADERS,
    cover_blocks, decode_file, event_block_rows, event_summary, sample_cell, trigger_name,
)

# columnas de la tabla de muestras: '#', las del reporte y al final 'Raw bytes' (solo en el GUI)
# Muestras: las mismas columnas y orden que el reporte, mas "#" y "Raw bytes" (solo en la GUI).
SAMPLE_COLS = [("index", "#")] + [(k, label) for k, label, _, _ in EVENT_COLUMNS] + [RAW_COLUMN]

# textos que se ven en la Portada antes de generar el PDF
# Valores de la portada que todavia no existen antes de generar el PDF.
PENDING_AUTO = "(se asigna al generar el PDF)"  # fecha y hora se ponen solas al generar
PENDING_ASK = "(se pide al generar el PDF)"  # lugar, nombre y notas se piden al generar


# arma una fila de la tabla de muestras
def sample_row(s: dict, trig: str) -> list:
    """Una fila de la tabla de muestras de la GUI."""
    # aqui van los textos de la fila
    out = []
    # recorrer las columnas
    for key, _ in SAMPLE_COLS:
        # si es la columna '#'...
        if key == "index":
            # ...numero de muestra
            out.append(str(s["index"]))
        # si es la columna Raw bytes...
        elif key == "raw_hex":
            # ...los bytes en hexadecimal
            out.append(s["raw_hex"])
        # las demas...
        else:
            # ...el mismo texto que usa el reporte
            out.append(sample_cell(key, s, trig))
    # regresar la fila
    return out


# ancho de una columna segun el largo de su titulo (entre 46 y 210)
def _col_width(label: str) -> int:
    # 8 por letra + 20 de margen
    return max(46, min(210, 8 * len(label) + 20))


# abre un archivo con el programa predeterminado
def open_file(path: str) -> None:
    """Abre un archivo con el programa predeterminado del sistema."""
    # si es Windows...
    if sys.platform.startswith("win"):
        # ...abrirlo con su programa predeterminado
        os.startfile(path)  # type: ignore[attr-defined]
    # si es Mac...
    elif sys.platform == "darwin":
        # ...usar 'open'
        subprocess.Popen(["open", path])
    # si es Linux...
    else:
        # ...usar 'xdg-open'
        subprocess.Popen(["xdg-open", path])


# ventana emergente que pide Location, Performed by y Notes
class ExtractionDialog(tk.Toplevel):
    """Pide Extraction Location y Extraction Performed by.

    Despues de cerrarse, .result es (location, performed_by, notes) o None si se cancelo.
    """

    # se crea con la ventana principal y los ultimos valores escritos
    def __init__(self, parent, location="", performed_by="", notes=""):
        # crear la ventana emergente
        super().__init__(parent)
        # titulo de la ventana
        self.title("Datos de la extracción")
        # que no se pueda cambiar de tamaño
        self.resizable(False, False)
        # va encima de la ventana principal
        self.transient(parent)
        # aqui queda lo que escribio el usuario (o None si cancela)
        self.result = None
        # variable del campo Location, con el valor anterior
        self.loc_var = tk.StringVar(value=location)
        # variable del campo Performed by
        self.by_var = tk.StringVar(value=performed_by)

        # marco principal con margen de 16
        body = ttk.Frame(self, padding=16)
        # que ocupe toda la ventana
        body.pack(fill="both", expand=True)
        # que la columna 0 se estire
        body.columnconfigure(0, weight=1)

        # texto de arriba
        ttk.Label(body, text="Estos datos se escriben en la primera hoja del reporte.").grid(
            # (posicion: fila 0, ocupando dos columnas)
            row=0, column=0, columnspan=2, sticky="w", pady=(0, 12))

        # etiqueta Extraction Location
        ttk.Label(body, text="Extraction Location").grid(row=1, column=0, sticky="w")
        # explicacion en gris
        ttk.Label(body, text="Lugar donde se hizo la extracción del XML",
                  foreground="#666666").grid(row=2, column=0, sticky="w")
        # campo de texto de Location
        self.loc_entry = ttk.Entry(body, textvariable=self.loc_var, width=58)
        # colocarlo en la fila 3
        self.loc_entry.grid(row=3, column=0, columnspan=2, sticky="ew", pady=(2, 12))

        # etiqueta Extraction Performed by
        ttk.Label(body, text="Extraction Performed by").grid(row=4, column=0, sticky="w")
        # explicacion en gris
        ttk.Label(body, text="Nombre de la persona que hizo la extracción",
                  foreground="#666666").grid(row=5, column=0, sticky="w")
        # campo de texto de Performed by
        self.by_entry = ttk.Entry(body, textvariable=self.by_var, width=58)
        # colocarlo en la fila 6
        self.by_entry.grid(row=6, column=0, columnspan=2, sticky="ew", pady=(2, 12))

        # etiqueta Notes
        ttk.Label(body, text="Notes").grid(row=7, column=0, sticky="w")
        # explicacion en gris
        ttk.Label(body, text="Texto libre: cualquier información extra (opcional, sin restricciones de símbolos)",
                  foreground="#666666").grid(row=8, column=0, sticky="w")
        # marco para la caja de Notes y su barra
        nf = ttk.Frame(body)
        # colocarlo en la fila 9
        nf.grid(row=9, column=0, columnspan=2, sticky="ew", pady=(2, 14))
        # que la caja se estire a lo ancho
        nf.columnconfigure(0, weight=1)
        # caja de texto de varias lineas (las palabras se parten al llegar al borde)
        self.notes_text = tk.Text(nf, width=58, height=8, wrap="word", undo=True)
        # barra de desplazamiento vertical
        sb = ttk.Scrollbar(nf, orient="vertical", command=self.notes_text.yview)
        # conectar la caja con la barra
        self.notes_text.configure(yscrollcommand=sb.set)
        # colocar la caja
        self.notes_text.grid(row=0, column=0, sticky="ew")
        # colocar la barra a su derecha
        sb.grid(row=0, column=1, sticky="ns")
        # poner las notas anteriores (si habia)
        self.notes_text.insert("1.0", notes)

        # marco para los botones
        btns = ttk.Frame(body)
        # alineados a la derecha
        btns.grid(row=10, column=0, columnspan=2, sticky="e")
        # boton Continuar
        self.ok_btn = ttk.Button(btns, text="Continuar", command=self._ok)
        # ponerlo a la izquierda
        self.ok_btn.pack(side="left", padx=(0, 8))
        # boton Cancelar
        self.cancel_btn = ttk.Button(btns, text="Cancelar", command=self._cancel)
        # ponerlo a la izquierda (queda junto al otro)
        self.cancel_btn.pack(side="left")

        # Enter confirma en los campos de una linea; en Notes, Enter es salto de linea
        # Enter confirma desde los campos de una linea; en Notes, Enter es salto de linea
        # Enter en Location
        self.loc_entry.bind("<Return>", self._ok)
        # Enter en Performed by
        self.by_entry.bind("<Return>", self._ok)
        # Ctrl+Enter confirma desde cualquier lado
        self.bind("<Control-Return>", self._ok)
        # Esc cancela
        self.bind("<Escape>", self._cancel)
        # si cierran la ventana con la X, es como cancelar
        self.protocol("WM_DELETE_WINDOW", self._cancel)

        # calcular el tamaño de la ventana
        self.update_idletasks()
        # x: centrada respecto a la ventana principal
        x = parent.winfo_rootx() + (parent.winfo_width() - self.winfo_reqwidth()) // 2
        # y: un tercio hacia abajo
        y = parent.winfo_rooty() + (parent.winfo_height() - self.winfo_reqheight()) // 3
        # colocar la ventana (sin valores negativos)
        self.geometry(f"+{max(x, 0)}+{max(y, 0)}")

        # el cursor empieza en Location
        self.loc_entry.focus_set()
        # bloquear la ventana principal mientras esta abierta
        self.grab_set()
        # esperar aqui hasta que se cierre la ventana
        self.wait_window(self)

    # al pulsar Continuar
    def _ok(self, _event=None):
        # guardar los tres textos
        self.result = (self.loc_var.get(), self.by_var.get(), self.notes_text.get("1.0", "end-1c"))
        # cerrar la ventana
        self.destroy()

    # al pulsar Cancelar
    def _cancel(self, _event=None):
        # sin resultado
        self.result = None
        # cerrar la ventana
        self.destroy()


# la ventana principal
class App(tk.Tk):
    # al abrir el programa
    def __init__(self):
        # crear la ventana
        super().__init__()
        # titulo
        self.title("GSBC BDR Decoder")
        # tamaño inicial
        self.geometry("1150x700")
        # tamaño minimo
        self.minsize(900, 520)

        # resultado de decodificar el XML (aun no hay)
        self.result = None
        # ruta del XML elegido (el cuadro de arriba)
        self.xml_path = tk.StringVar()
        # texto de la barra de abajo
        self.status_var = tk.StringVar(value="Selecciona un archivo XML para empezar.")
        # texto con los datos del ECU (debajo de los botones)
        self.info_var = tk.StringVar()
        # datos de la extraccion (los pide el cuadro al generar el PDF)
        # Datos de la extraccion (los pide el dialogo al generar el PDF)
        # lugar
        self.location = ""
        # quien hizo la extraccion
        self.performed_by = ""
        # notas
        self.notes = ""
        # fecha y hora de la extraccion; None = todavia no se genera el PDF de este XML
        self.extracted_at = None   # None = todavia no se genera el PDF de este XML
        # dibujar todo
        self._build()

    # ------------------------------------------------------------------ UI
    # arma la ventana
    def _build(self):
        # margenes que se repiten
        pad = {"padx": 10, "pady": 6}

        # barra de arriba
        top = ttk.Frame(self)
        # colocarla
        top.pack(fill="x", **pad)
        # que la columna del cuadro de texto se estire
        top.columnconfigure(1, weight=1)
        # etiqueta 'Archivo XML:'
        ttk.Label(top, text="Archivo XML:").grid(row=0, column=0, sticky="w")
        # cuadro con la ruta (solo lectura)
        ttk.Entry(top, textvariable=self.xml_path, state="readonly").grid(
            row=0, column=1, sticky="ew", padx=8)
        # boton Seleccionar XML
        ttk.Button(top, text="Seleccionar XML…", command=self.pick_xml).grid(row=0, column=2)
        # boton Generar PDF (desactivado hasta elegir un XML)
        self.pdf_btn = ttk.Button(top, text="Generar PDF…", command=self.save_pdf, state="disabled")
        # colocarlo
        self.pdf_btn.grid(row=0, column=3, padx=(8, 0))

        # linea con los datos del ECU
        ttk.Label(self, textvariable=self.info_var, anchor="w").pack(fill="x", padx=10)

        # barra de estado de abajo (se pone antes para que quede al fondo)
        # Barra de estado (se empaqueta antes del panel para que quede abajo).
        ttk.Label(self, textvariable=self.status_var, anchor="w", relief="sunken").pack(
            fill="x", side="bottom")

        # pestañas
        self.tabs = ttk.Notebook(self)
        # que ocupen el resto de la ventana
        self.tabs.pack(fill="both", expand=True, **pad)

        # ---- pestaña Eventos: lista de slots arriba y detalle abajo
        # ---- Pestaña "Eventos": lista de slots + detalle del evento
        # marco de la pestaña
        ev_tab = ttk.Frame(self.tabs)
        # agregarla con el nombre 'Eventos'
        self.tabs.add(ev_tab, text="Eventos")
        # panel dividido en vertical (se puede arrastrar la division)
        panes = ttk.PanedWindow(ev_tab, orient="vertical")
        # que ocupe toda la pestaña
        panes.pack(fill="both", expand=True)

        # parte de arriba: lista de slots
        ev_frame = ttk.Frame(panes)
        # agregarla al panel
        panes.add(ev_frame, weight=1)
        # tabla de slots
        self.ev_tree = self._make_tree(
            ev_frame, SUMMARY_HEADERS, SUMMARY_HEADERS, (50, 130, 90, 120, 110, 90, 70), hscroll=False)
        # al elegir un slot, se muestran sus datos
        self.ev_tree.bind("<<TreeviewSelect>>", self._on_select_event)

        # parte de abajo: datos del evento a la izquierda y muestras a la derecha
        # Detalle del evento: datos del evento a la izquierda, muestras a la derecha
        # panel dividido en horizontal
        detail = ttk.PanedWindow(panes, orient="horizontal")
        # agregarlo (con mas espacio que la lista)
        panes.add(detail, weight=3)
        # guardar los paneles para ajustar la division despues
        self._panes, self._detail = panes, detail
        # todavia no se ha ajustado la division
        self._sash_done = False
        # cuando el panel tenga tamaño, ajustar la division
        detail.bind("<Configure>", self._on_detail_configure)

        # izquierda: datos del evento
        hd_frame = ttk.Frame(detail)
        # agregarlo
        detail.add(hd_frame, weight=1)
        # tabla de datos del evento (dos columnas: campo y valor)
        self.hd_tree = self._make_tree(
            hd_frame, ("k", "v"), ("Event data", "Value"), (210, 240), hscroll=False)
        # textos alineados a la izquierda
        self.hd_tree.column("k", anchor="w")
        # igual la segunda columna
        self.hd_tree.column("v", anchor="w")

        # derecha: muestras
        sm_frame = ttk.Frame(detail)
        # agregarlo (con mas espacio)
        detail.add(sm_frame, weight=3)
        # tabla de muestras
        self.sm_tree = self._make_tree(
            sm_frame, [k for k, _ in SAMPLE_COLS], [lbl for _, lbl in SAMPLE_COLS],
            [_col_width(lbl) for _, lbl in SAMPLE_COLS], hscroll=True)
        # columna '#' angosta
        self.sm_tree.column("index", width=40)
        # Raw bytes alineada a la izquierda
        self.sm_tree.column("raw_hex", anchor="w")

        # ---- pestaña Portada: lo mismo que la primera hoja del reporte
        # ---- Pestaña "Portada": lo mismo que la primera hoja del reporte
        # marco de la pestaña
        cv_tab = ttk.Frame(self.tabs)
        # agregarla con el nombre 'Portada'
        self.tabs.add(cv_tab, text="Portada")
        # tabla de dos columnas: campo y valor
        self.cv_tree = self._make_tree(
            cv_tab, ("k", "v"), ("Field", "Value"), (260, 520), hscroll=False)
        # textos alineados a la izquierda
        self.cv_tree.column("k", anchor="w")
        # igual la segunda columna
        self.cv_tree.column("v", anchor="w")

    # ajusta la division de los paneles la primera vez
    def _on_detail_configure(self, event):
        """Reparto inicial: la tabla ancha de muestras no debe aplastar los datos del evento."""
        # si ya se ajusto, o la ventana todavia es muy chica, no hacer nada
        if self._sash_done or event.width < 600:
            # salir
            return
        # marcar como ajustado
        self._sash_done = True

        # funcion que mueve las divisiones
        def place():
            # intentar...
            try:
                # ...division vertical: datos del evento | muestras
                self._detail.sashpos(0, 460)     # datos del evento | muestras
                # ...division horizontal: lista de slots | detalle
                self._panes.sashpos(0, 135)      # lista de slots (5 filas) | detalle
            # si falla (la ventana ya se cerro)...
            except tk.TclError:
                # ...no hacer nada
                pass
        # ejecutarla cuando la ventana este lista
        self.after_idle(place)

    # crea una tabla con barras de desplazamiento
    def _make_tree(self, parent, columns, headings, widths, hscroll):
        # la fila 0 se estira
        parent.rowconfigure(0, weight=1)
        # la columna 0 se estira
        parent.columnconfigure(0, weight=1)
        # crear la tabla (columnas, solo encabezados, una fila seleccionable)
        tree = ttk.Treeview(parent, columns=list(columns), show="headings", selectmode="browse")
        # recorrer las columnas con su titulo y su ancho
        for col, text, w in zip(columns, headings, widths):
            # poner el titulo
            tree.heading(col, text=text)
            # ancho, centrado, sin estirar
            tree.column(col, width=w, anchor="center", stretch=False)
        # barra vertical
        vsb = ttk.Scrollbar(parent, orient="vertical", command=tree.yview)
        # conectarla con la tabla
        tree.configure(yscrollcommand=vsb.set)
        # colocar la tabla
        tree.grid(row=0, column=0, sticky="nsew")
        # colocar la barra a la derecha
        vsb.grid(row=0, column=1, sticky="ns")
        # si lleva barra horizontal...
        if hscroll:
            # ...crearla
            hsb = ttk.Scrollbar(parent, orient="horizontal", command=tree.xview)
            # ...conectarla
            tree.configure(xscrollcommand=hsb.set)
            # ...colocarla abajo
            hsb.grid(row=1, column=0, sticky="ew")
        # regresar la tabla
        return tree

    # ------------------------------------------------------------- acciones
    # al pulsar 'Seleccionar XML'
    def pick_xml(self):
        # abrir el cuadro de elegir archivo
        path = filedialog.askopenfilename(
            # titulo del cuadro
            title="Selecciona el XML de la GSBC",
            # mostrar archivos XML (o todos)
            filetypes=[("Archivos XML", "*.xml"), ("Todos los archivos", "*.*")],
        )
        # si eligio un archivo...
        if path:
            # ...cargarlo
            self.load(path)

    # carga y decodifica el XML
    def load(self, path):
        # intentar decodificar
        try:
            # decodificar con el backend
            result = decode_file(path)
        # si el archivo no se puede leer o esta mal...
        except (OSError, ValueError) as exc:
            # ...mostrar el error
            messagebox.showerror("No se pudo leer el archivo", str(exc))
            # ...y avisar en la barra de abajo
            self.status_var.set("Error al leer el archivo.")
            # salir
            return

        # guardar el resultado
        self.result = result
        # mostrar la ruta
        self.xml_path.set(path)
        # es un XML nuevo: todavia no hay fecha de extraccion
        self.extracted_at = None
        # activar el boton Generar PDF
        self.pdf_btn.configure(state="normal")

        # datos del ECU
        info = result.ecu_info
        # armar la linea con ECU, Part number, Serial y VIN (si no hay, '-')
        self.info_var.set(
            f"ECU: {info.get('AbsEcuType') or '-'}"
            f"   |   Part number: {info.get('AbsEcuPartNumber') or '-'}"
            f"   |   Serial: {info.get('AbsEcuSerialNumber') or '-'}"
            f"   |   VIN: {info.get('Vin') or '-'}"
        )

        # limpiar la lista de slots
        self.ev_tree.delete(*self.ev_tree.get_children())
        # recorrer los eventos
        for i, ev in enumerate(result.events):
            # agregar la fila de resumen del slot
            self.ev_tree.insert("", "end", iid=str(i), values=event_summary(ev))
        # limpiar el detalle
        self._clear_detail()
        # llenar la Portada
        self._fill_cover()

        # cuantos slots estan vacios
        n_empty = sum(1 for ev in result.events if ev.empty)
        # mensaje de la barra de abajo
        self.status_var.set(
            f"{os.path.basename(path)}: {len(result.events) - n_empty} evento(s) con datos, "
            f"{n_empty} slot(s) vacío(s)."
        )

        # buscar el primer slot con datos
        first = next((i for i, ev in enumerate(result.events) if not ev.empty), None)
        # si hay uno...
        if first is not None:
            # ...seleccionarlo (asi se muestran sus datos)
            self.ev_tree.selection_set(str(first))
        # si el decodificador dio avisos...
        if result.warnings:
            # ...mostrarlos en una ventana
            messagebox.showwarning("Avisos", "\n".join(result.warnings))

    # llena la pestaña Portada
    def _fill_cover(self):
        """Portada: los mismos campos y valores de la primera hoja del reporte."""
        # limpiar la tabla
        self.cv_tree.delete(*self.cv_tree.get_children())
        # si no hay XML cargado...
        if self.result is None:
            # ...salir
            return
        # True si ya se genero el PDF (ya hay fecha)
        generated = self.extracted_at is not None
        # los bloques de la portada, igual que en el reporte
        blocks = cover_blocks(self.result, self.extracted_at, self.location, self.performed_by, self.notes)
        # textos que se muestran antes de generar el PDF
        pending = {
            "Extraction Date": PENDING_AUTO, "Extraction Time": PENDING_AUTO,
            "Extraction Location": PENDING_ASK, "Extraction Performed by": PENDING_ASK,
        }
        # recorrer los bloques
        for i, rows in enumerate(blocks):
            # si no es el primero...
            if i:
                # ...poner una fila vacia como separador
                self.cv_tree.insert("", "end", values=("", ""))
            # si es el bloque de Notes...
            if rows[0][0] == "Notes":      # texto libre: en la tabla va en una sola linea
                # ...juntar sus renglones en uno solo (con ¶ entre ellos)
                flat = " ¶ ".join(ln for ln in rows[0][1].split("\n")) if rows[0][1] else ""
                # si todavia no se genera...
                if not generated:
                    # ...mostrar el texto de pendiente
                    flat = PENDING_ASK
                # agregar la fila de Notes
                self.cv_tree.insert("", "end", values=("Notes", flat))
                # seguir con el siguiente bloque
                continue
            # recorrer los campos del bloque
            for label, value in rows:
                # si aun no se genera y el campo es uno de los pendientes...
                if not generated and label in pending:
                    # ...mostrar su texto de pendiente
                    value = pending[label]
                # agregar la fila (campo, valor)
                self.cv_tree.insert("", "end", values=(label, value))

    # borra los datos del detalle
    def _clear_detail(self):
        # vaciar los datos del evento
        self.hd_tree.delete(*self.hd_tree.get_children())
        # vaciar las muestras
        self.sm_tree.delete(*self.sm_tree.get_children())

    # al elegir un slot de la lista
    def _on_select_event(self, _event):
        # slot seleccionado
        sel = self.ev_tree.selection()
        # si no hay nada seleccionado o no hay XML...
        if not sel or self.result is None:
            # ...salir
            return
        # el evento elegido
        ev = self.result.events[int(sel[0])]
        # limpiar el detalle anterior
        self._clear_detail()
        # si el slot esta vacio...
        if ev.empty:
            # ...no mostrar nada
            return
        # datos del evento: los del reporte, mas los bytes del encabezado (solo en el GUI)
        # Datos del evento: los del reporte, mas los bytes del encabezado (solo en la GUI).
        # recorrer los pares (campo, valor)
        for field_name, value in event_block_rows(ev.header) + [("Header bytes (hex)", ev.header["raw_hex"])]:
            # agregar cada fila
            self.hd_tree.insert("", "end", values=(field_name, value))
        # nombre del trigger
        trig = trigger_name(ev.header["trigger_type"])
        # recorrer las 40 muestras
        for s in ev.samples:
            # agregar cada una a la tabla
            self.sm_tree.insert("", "end", values=sample_row(s, trig))

    # al pulsar 'Generar PDF'
    def save_pdf(self):
        # si no hay XML...
        if self.result is None:
            # ...salir
            return
        # 1) pedir Location, Performed by y Notes
        # 1) Extraction Location / Extraction Performed by (se escriben en la portada)
        # abrir el cuadro (con los ultimos valores) y esperar
        answer = ExtractionDialog(self, self.location, self.performed_by, self.notes).result
        # si cancela...
        if answer is None:
            # ...no hacer nada
            return
        # guardar lo que escribio
        self.location, self.performed_by, self.notes = answer

        # 2) preguntar donde guardar el PDF
        # 2) Donde guardar el PDF
        # ruta del XML
        src = self.xml_path.get()
        # abrir el cuadro de guardar
        path = filedialog.asksaveasfilename(
            # titulo del cuadro
            title="Guardar reporte PDF",
            # extension .pdf por defecto
            defaultextension=".pdf",
            # carpeta inicial: la del XML
            initialdir=os.path.dirname(src),
            # nombre sugerido: el del XML + '_report.pdf'
            initialfile=os.path.splitext(os.path.basename(src))[0] + "_report.pdf",
            # solo archivos PDF
            filetypes=[("PDF", "*.pdf")],
        )
        # si cancela...
        if not path:
            # ...no hacer nada
            return
        # importar el generador de PDF
        try:
            # traer build_pdf
            from bdr_pdf import build_pdf
        # si falta bdr_pdf.py...
        except ImportError:
            # ...avisar
            messagebox.showerror(
                "Falta bdr_pdf.py", "Deja bdr_pdf.py en la misma carpeta que bdr_gui.py.")
            # salir
            return
        # fecha y hora de ahora (la extraccion)
        extracted_at = dt.datetime.now()
        # generar el PDF
        try:
            # crear el PDF con todo lo decodificado y lo que escribio el usuario
            build_pdf(self.result, path, self.location, self.performed_by, extracted_at, self.notes)
        # si algo falla...
        except Exception as exc:  # se muestra al usuario
            # ...mostrar el error
            messagebox.showerror("No se pudo guardar el PDF", str(exc))
            # salir
            return
        # guardar la fecha y hora
        self.extracted_at = extracted_at
        # actualizar la Portada con los datos finales
        self._fill_cover()
        # avisar en la barra de abajo
        self.status_var.set(f"PDF guardado: {path}")
        # preguntar si quiere abrir el PDF
        if messagebox.askyesno("Listo", "PDF generado. ¿Quieres abrirlo?"):
            # intentar abrirlo
            try:
                # abrirlo
                open_file(path)
            # si no se puede abrir...
            except OSError:
                # ...no pasa nada
                pass


# solo abre la ventana si se ejecuta este archivo directo
if __name__ == "__main__":
    # crear la ventana y mantenerla abierta
    App().mainloop()
