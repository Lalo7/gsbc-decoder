"""
GSBC BDR Decoder - reporte PDF sin dependencias (solo libreria estandar).

    from bdr_pdf import build_pdf
    build_pdf(decode_file("archivo.xml"), "reporte.pdf",
              location="Planta Guadalajara", performed_by="Nombre Apellido")

Estructura del reporte:
    1. Portada: datos de extraccion (Extraction Location y Extraction Performed by los
       escribe el usuario), vehiculo / ECU, notas y total de eventos.
    2. Una pagina por evento (tamano tabloide horizontal): bloque con los datos del
       evento y una sola tabla con las 40 muestras y todos los valores decodificados.
    3. Notas de decodificacion (escalas usadas, supuestos y avisos del archivo).

El contenido (campos de la portada, bloque de evento y columnas de la tabla) se define
en bdr_decoder.py para que la interfaz muestre exactamente lo mismo que el reporte.

El PDF se escribe directamente (fuentes estandar Helvetica/Courier, sin imagenes),
asi que no hace falta instalar nada con pip.
"""

# para poder usar tipos modernos sin problemas
from __future__ import annotations

# datetime: fecha y hora de la extraccion
import datetime as dt
# zlib: comprimir las paginas del PDF (viene con Python)
import zlib

# traer del decoder lo que se necesita para dibujar el reporte
from bdr_decoder import (
    ACCEL_PCT_PER_BIT, EVENT_COLUMNS, SAMPLE_INTERVAL_S, STEERING_DEG_PER_BIT,
    cover_blocks, event_block_rows, sample_cell, trigger_name,
)

# --------------------------------------------------------------------------
# Textos y ajustes del reporte (editables)
# --------------------------------------------------------------------------

# titulo de la portada
REPORT_TITLE = "Bendix Data Recorder (BDR)"
# aviso legal (sale en la portada y debajo de cada tabla de eventos)
DISCLAIMER = (
    "Bendix makes no representations as to the accuracy of data retrieved and "
    "interpreted from Bendix ECU's for purposes of accident reconstruction."
)

# tamaño de hoja carta vertical: ancho, alto (en puntos)
PORTRAIT = (612, 792)            # carta vertical (portada y notas)
# tamaño tabloide horizontal para las hojas de eventos
EVENT_PAGE = (1224, 792)         # tabloide horizontal (una pagina por evento)
# margenes: lados, arriba, abajo
MARGIN_X, MARGIN_TOP, MARGIN_BOTTOM = 36, 40, 50


# convierte un color '#rrggbb' a tres numeros de 0 a 1 (lo que pide el PDF)
def _rgb(h: str):
    # separa rojo, verde y azul, los pasa de hexadecimal a numero y los divide entre 255
    return tuple(int(h[i:i + 2], 16) / 255 for i in (1, 3, 5))


# colores: azul marino (encabezados), gris claro (filas alternas), gris de la cuadricula
NAVY, ZEBRA, GRID = _rgb("#1f3a5f"), _rgb("#f3f5f8"), _rgb("#c9cfd8")
# gris de los bordes de los bloques
EDGE = _rgb("#8f99a8")
# amarillo (bits en 1), gris suave (bits en 0), blanco y negro
ON_BG, MUTED, WHITE, BLACK = _rgb("#fff0b3"), _rgb("#8a919c"), (1, 1, 1), (0, 0, 0)
# color de los avisos y de las notas
WARN, NOTE = _rgb("#8a4b00"), _rgb("#444444")

# ancho de cada letra de Helvetica (caracteres 32 a 126), para saber cuanto mide un texto
# Anchos de Helvetica (por 1000 em) para los caracteres ASCII 32..126.
_HELV = (
    # espacio, simbolos...
    [278, 278, 355, 556, 556, 889, 667, 191, 333, 333, 389, 584, 278, 333, 278, 278]
    # los digitos 0-9 (todos miden igual)
    + [556] * 10
    # mas simbolos
    + [278, 278, 584, 584, 584, 556, 1015]
    # letras mayusculas
    + [667, 667, 722, 722, 667, 611, 778, 722, 278, 500, 667, 556, 833,
       722, 778, 667, 778, 722, 667, 611, 722, 667, 944, 667, 667, 611]
    # simbolos entre mayusculas y minusculas
    + [278, 278, 278, 469, 556, 333]
    # letras minusculas
    + [556, 556, 500, 556, 556, 278, 556, 556, 222, 222, 500, 222, 833,
       556, 556, 556, 556, 333, 500, 278, 556, 500, 722, 500, 500, 500]
    # ultimos simbolos
    + [334, 260, 334, 584]
)


# ancho que ocupa un texto (en puntos) segun su tamaño de letra
def text_width(s: str, size: float, bold: bool = False, mono: bool = False) -> float:
    # si es letra de maquina de escribir (Courier)...
    if mono:
        # ...todas las letras miden lo mismo (0.6 del tamaño)
        return 0.6 * size * len(s)
    # sumar el ancho de cada letra (si no esta en la tabla, usa 556)
    w = sum(_HELV[ord(c) - 32] if 32 <= ord(c) <= 126 else 556 for c in s)
    # la negrita es un poco mas ancha (6 %)
    return w * size / 1000 * (1.06 if bold else 1.0)  # la negrita es un poco mas ancha


# convierte texto a los caracteres que acepta el PDF (cp1252)
def _to_cp1252(s: str) -> str:
    """Las fuentes estandar del PDF solo cubren cp1252: lo demas se translitera
    (acentos fuera de cp1252, etc.) o, si no hay equivalente, se imprime como '?'."""
    # unicodedata sirve para quitar acentos raros
    import unicodedata
    # aqui voy guardando los caracteres ya convertidos
    out = []
    # recorrer letra por letra
    for ch in s:
        # intentar convertir la letra a cp1252
        try:
            # si se puede...
            ch.encode("cp1252")
            # ...se queda igual
            out.append(ch)
        # si no se puede (emoji, japones, etc.)...
        except UnicodeEncodeError:
            # ...buscar una version sin acento
            base = unicodedata.normalize("NFKD", ch).encode("ascii", "ignore").decode()
            # si no hay, poner '?'
            out.append(base or "?")
    # unir todo en un solo texto
    return "".join(out)


# prepara el texto para meterlo en el PDF
def _pdf_text(s: str) -> str:
    # aqui voy guardando el resultado
    out = []
    # recorrer cada byte del texto ya convertido
    for c in _to_cp1252(s).encode("cp1252", "replace"):
        # byte -> letra
        ch = chr(c)
        # si es \ ( o ) hay que escaparlo con una diagonal
        if ch in "\\()":
            # agregarlo con la diagonal
            out.append("\\" + ch)
        # si es un caracter normal (ASCII)...
        elif 32 <= c < 127:
            # ...se agrega tal cual
            out.append(ch)
        # los acentos, ñ y demas se escriben en codigo octal
        else:
            # ejemplo: la ñ queda como \361
            out.append(f"\\{c:03o}")
    # unir todo en un solo texto
    return "".join(out)


# parte un texto en renglones que no pasen del ancho maximo
def _wrap(text: str, size: float, max_w: float, bold: bool = False) -> list[str]:
    # lines = renglones listos; cur = el renglon que voy armando
    lines, cur = [], ""
    # recorrer palabra por palabra
    for word in text.split():
        # probar agregar la palabra al renglon actual
        trial = word if not cur else cur + " " + word
        # si ya no cabe...
        if cur and text_width(trial, size, bold) > max_w:
            # ...cerrar el renglon actual
            lines.append(cur)
            # ...y empezar uno nuevo con esta palabra
            cur = word
        # si si cabe...
        else:
            # ...la agrego
            cur = trial
    # regresar los renglones (con el ultimo incluido)
    return lines + [cur] if cur or not lines else lines


# parte el texto libre de Notes: respeta saltos de linea y espacios
def _wrap_free(text: str, size: float, max_w: float) -> list[str]:
    """Ajuste de texto libre: respeta saltos de linea y espacios, parte palabras largas."""
    # pasar el texto a caracteres que el PDF acepte
    text = _to_cp1252(text)
    # renglones resultantes
    lines = []
    # recorrer cada parrafo (separados por salto de linea)
    for para in text.split("\n"):
        # si el parrafo esta vacio...
        if not para.strip():
            # ...dejar un renglon en blanco
            lines.append("")
            # ...y seguir con el siguiente
            continue
        # renglon que voy armando
        cur = ""
        # recorrer letra por letra
        for ch in para:
            # si con esta letra ya se pasa del ancho...
            if cur and text_width(cur + ch, size) > max_w:
                # cortar en el ultimo espacio si lo hay
                # buscar el ultimo espacio para cortar ahi
                k = cur.rfind(" ")
                # si hay un espacio (y la letra no es espacio)...
                if k > 0 and ch != " ":
                    # ...cerrar el renglon hasta ese espacio
                    lines.append(cur[:k].rstrip())
                    # ...y la palabra cortada pasa al siguiente renglon
                    cur = cur[k + 1:] + ch
                # si no hay espacio (palabra muy larga)...
                else:
                    # ...cortar donde esta
                    lines.append(cur)
                    # ...y seguir con esta letra en un nuevo renglon
                    cur = ch.lstrip() if ch == " " else ch
            # si todavia cabe...
            else:
                # ...agregar la letra
                cur += ch
        # guardar el ultimo renglon del parrafo
        lines.append(cur)
    # regresar todos los renglones
    return lines


# recorta un texto con '...' si no cabe en el ancho dado
def _fit(text: str, size: float, max_w: float, bold=False, mono=False) -> str:
    # si cabe, se queda igual
    if text_width(text, size, bold, mono) <= max_w:
        # regresar el texto
        return text
    # si no, quitar letras hasta que quepa con los '...'
    while text and text_width(text + "...", size, bold, mono) > max_w:
        # quitar la ultima letra
        text = text[:-1]
    # regresar el texto cortado con '...'
    return text + "..."


# --------------------------------------------------------------------------
# Primitivas de dibujo
# --------------------------------------------------------------------------


# una hoja del PDF
class _Page:
    # al crearla se le da el tamaño (ancho, alto)
    def __init__(self, size):
        # guardar ancho y alto
        self.w, self.h = size
        # lista de comandos de dibujo de la hoja
        self.ops: list[str] = []

    # dibuja un rectangulo (x, arriba, ancho, alto) con relleno y/o borde
    def rect(self, x, top, w, h, fill=None, stroke=None, lw=0.3):
        # el PDF mide desde abajo, yo mido desde arriba: convertir
        y = self.h - top - h
        # si lleva relleno...
        if fill is not None:
            # ...comando: color de relleno + rectangulo relleno
            self.ops.append("%.3f %.3f %.3f rg %.2f %.2f %.2f %.2f re f" % (*fill, x, y, w, h))
        # si lleva borde...
        if stroke is not None:
            # ...comando: color del borde + grosor de linea + rectangulo con borde
            self.ops.append("%.3f %.3f %.3f RG %.2f w %.2f %.2f %.2f %.2f re S" % (*stroke, lw, x, y, w, h))

    # escribe un texto en la posicion x, y
    def text(self, x, baseline_top, s, font, size, color=BLACK):
        # comando: color + fuente y tamaño + posicion + el texto
        self.ops.append("%.3f %.3f %.3f rg BT /%s %.2f Tf %.2f %.2f Td (%s) Tj ET" % (
            # (los * son para expandir el color en sus tres numeros)
            *color, font, size, x, self.h - baseline_top, _pdf_text(s)))

    # escribe un texto centrado alrededor de cx
    def text_centered(self, cx, baseline_top, s, font, size, color=BLACK):
        # medir el texto (F2 = negrita, F3 = Courier)
        w = text_width(s, size, bold=(font == "F2"), mono=(font == "F3"))
        # empezar la mitad del ancho antes del centro
        self.text(cx - w / 2, baseline_top, s, font, size, color)


# el documento completo (varias hojas)
class _Doc:
    # se crea con el nombre del XML (sale en el pie de pagina)
    def __init__(self, source_file: str):
        # guardar el nombre del XML
        self.source_file = source_file
        # lista de hojas
        self.pages: list[_Page] = []
        # la hoja en la que estoy escribiendo
        self.page: _Page
        # posicion vertical actual (donde sigue el siguiente bloque)
        self.y = MARGIN_TOP

    # propiedad: ancho util de la hoja (sin margenes)
    @property
    def content_w(self) -> float:
        # ancho de la hoja menos los dos margenes
        return self.page.w - 2 * MARGIN_X

    # agrega una hoja nueva
    def new_page(self, size=PORTRAIT):
        # crear la hoja
        self.page = _Page(size)
        # agregarla a la lista
        self.pages.append(self.page)
        # volver arriba de la hoja
        self.y = MARGIN_TOP
        # pie de pagina: nombre del archivo (recortado si es muy largo)
        foot = _fit(f"GSBC BDR Report - {self.source_file}", 8, self.content_w - 60)
        # escribirlo abajo a la izquierda
        self.page.text(MARGIN_X, self.page.h - 28, foot, "F1", 8, MUTED)
        # numero de pagina
        label = f"Page {len(self.pages)}"
        # escribirlo abajo a la derecha
        self.page.text(self.page.w - MARGIN_X - text_width(label, 8), self.page.h - 28, label, "F1", 8, MUTED)

    # si lo que sigue no cabe en esta hoja, crea otra
    def ensure(self, h: float):
        # si ya no hay espacio...
        if self.y + h > self.page.h - MARGIN_BOTTOM:
            # ...hoja nueva
            self.new_page(PORTRAIT)

    # escribe un titulo
    def heading(self, text: str, size: float, gap_before: float = 0, gap_after: float = 4):
        # asegurar que quepa el titulo y un poco de texto despues
        self.ensure(gap_before + size + gap_after + 30)
        # bajar el cursor
        self.y += gap_before + size
        # escribir el titulo en negrita
        self.page.text(MARGIN_X, self.y, text, "F2", size, BLACK)
        # dejar un espacio debajo
        self.y += gap_after

    # escribe un parrafo (con guion si es lista)
    def paragraph(self, text: str, size=8.0, color=BLACK, bullet=False):
        # los renglones con guion van un poco metidos
        indent = 8 if bullet else 0
        # partir el texto en renglones
        lines = _wrap(text, size, self.content_w - indent)
        # separacion entre renglones
        lead = size * 1.35
        # asegurar que quepa todo el parrafo
        self.ensure(lead * len(lines) + 2)
        # recorrer cada renglon
        for i, ln in enumerate(lines):
            # bajar un renglon
            self.y += lead
            # si es lista y es el primer renglon...
            if bullet and i == 0:
                # ...dibujar el guion
                self.page.text(MARGIN_X, self.y, "-", "F1", size, color)
            # escribir el renglon
            self.page.text(MARGIN_X + indent, self.y, ln, "F1", size, color)
        # dejar un espacio al final
        self.y += 2

    # bloque de filas: etiqueta azul a la izquierda, valor a la derecha
    def kv_block(self, rows, label_w, value_w, row_h, size=9.0, heights=None):
        """Bloque centrado: etiqueta (azul, texto blanco) | valor (negrita, centrado).

        Si un valor no cabe en una linea se parte en varias y la fila crece.
        """
        # x para dejar el bloque centrado en la hoja
        x = (self.page.w - (label_w + value_w)) / 2
        # separacion entre renglones del valor
        lead = size + 2.5
        # recorrer cada fila (campo, valor)
        for i, (label, value) in enumerate(rows):
            # alto de la fila (el normal, o uno especial si se pidio)
            h = (heights or {}).get(i, row_h)
            # partir el valor en renglones si es largo (y recortar si una palabra no cabe)
            lines = ([_fit(ln, size, value_w - 10, bold=True)
                      for ln in _wrap(value, size, value_w - 10, bold=True)]
                     if value else [])
            # si el valor ocupa varios renglones...
            if len(lines) > 1:
                # ...hacer la fila mas alta
                h = max(h, len(lines) * lead + 8)
            # asegurar que quepa en la hoja
            self.ensure(h)
            # dibujar la celda de la etiqueta (azul)
            self.page.rect(x, self.y, label_w, h, fill=NAVY, stroke=EDGE, lw=0.6)
            # dibujar la celda del valor (blanca)
            self.page.rect(x + label_w, self.y, value_w, h, fill=WHITE, stroke=EDGE, lw=0.6)
            # linea base del texto (para centrarlo verticalmente)
            base = self.y + h / 2 + size * 0.35
            # escribir la etiqueta en blanco y negrita
            self.page.text_centered(x + label_w / 2, base, label, "F2", size, WHITE)
            # donde empieza el primer renglon del valor
            first = base - (len(lines) - 1) * lead / 2
            # recorrer los renglones del valor
            for j, ln in enumerate(lines):
                # escribir cada renglon centrado
                self.page.text_centered(x + label_w + value_w / 2, first + j * lead, ln, "F2", size, BLACK)
            # bajar el cursor lo que mide la fila
            self.y += h

    # bloque de Notes: etiqueta azul y texto libre a la izquierda
    def notes_block(self, label_w, value_w, text, size=9.0, min_h=96, reserve=0):
        """Bloque 'Notes' (etiqueta azul | texto libre alineado a la izquierda).

        Si el texto no cabe en la hoja actual (dejando `reserve` pt libres), sigue en
        hojas adicionales con el titulo 'Notes (continued)'.
        """
        # x para centrar el bloque
        x = (self.page.w - (label_w + value_w)) / 2
        # separacion entre renglones
        lead = size + 3
        # partir las notas en renglones (si hay)
        lines = _wrap_free(text, size, value_w - 16) if text else []
        # alto que necesitan las notas (minimo 96)
        need = max(min_h, len(lines) * lead + 14)
        # espacio que queda en la hoja (dejando lugar para el bloque de abajo)
        room = self.page.h - MARGIN_BOTTOM - self.y - reserve
        # alto de la caja en esta hoja
        h = min(need, max(room, min_h))
        # cuantos renglones caben en la caja
        per_box = int((h - 14) // lead)
        # celda de la etiqueta (azul)
        self.page.rect(x, self.y, label_w, h, fill=NAVY, stroke=EDGE, lw=0.6)
        # celda del texto (blanca)
        self.page.rect(x + label_w, self.y, value_w, h, fill=WHITE, stroke=EDGE, lw=0.6)
        # escribir 'Notes' en la etiqueta
        self.page.text_centered(x + label_w / 2, self.y + h / 2 + size * 0.35, "Notes", "F2", size, WHITE)
        # escribir los renglones que caben
        for j, ln in enumerate(lines[:per_box]):
            # cada renglon a la izquierda de la caja
            self.page.text(x + label_w + 8, self.y + 7 + size + j * lead, ln, "F1", size, BLACK)
        # bajar el cursor
        self.y += h
        # los renglones que no cupieron
        rest = lines[per_box:]
        # mientras sobren renglones...
        while rest:
            # ...hoja nueva
            self.new_page(PORTRAIT)
            # ...con el titulo 'Notes (continued)'
            self.heading("Notes (continued)", 12, gap_after=6)
            # ...espacio disponible en la hoja
            h = self.page.h - MARGIN_BOTTOM - self.y
            # ...renglones que caben
            per_box = int((h - 14) // lead)
            # ...separar los que caben (chunk) de los que sobran (rest)
            chunk, rest = rest[:per_box], rest[per_box:]
            # ...alto de la caja
            h = len(chunk) * lead + 14
            # ...dibujar la caja
            self.page.rect(MARGIN_X, self.y, self.content_w, h, fill=WHITE, stroke=EDGE, lw=0.6)
            # ...escribir los renglones
            for j, ln in enumerate(chunk):
                # ...cada uno
                self.page.text(MARGIN_X + 8, self.y + 7 + size + j * lead, ln, "F1", size, BLACK)
            # ...bajar el cursor
            self.y += h

    # dibuja una tabla con encabezados azules y filas alternadas
    def table(self, widths, headers, rows, aligns, size=7.0, hsize=6.5, row_h=11.0, x0=MARGIN_X,
              mono_cols=(), cell_fn=None):
        # partir cada encabezado en renglones segun el ancho de su columna
        hdr = [_wrap(h, hsize, w - 4, bold=True) for h, w in zip(headers, widths)]
        # alto del encabezado (segun el encabezado con mas renglones)
        hh = max(len(lines) for lines in hdr) * (hsize + 1.5) + 6

        # dibuja la fila de encabezados
        def draw_header():
            # asegurar que quepa (si no, hoja nueva)
            self.ensure(hh + row_h)
            # x donde empieza la primera columna
            x = x0
            # recorrer las columnas
            for w, lines in zip(widths, hdr):
                # celda azul
                self.page.rect(x, self.y, w, hh, fill=NAVY, stroke=GRID)
                # posicion del primer renglon del encabezado
                ty = self.y + 3 + hsize
                # recorrer los renglones del encabezado
                for ln in lines:
                    # escribirlo centrado en blanco y negrita
                    self.page.text(x + (w - text_width(ln, hsize, True)) / 2, ty, ln, "F2", hsize, WHITE)
                    # bajar al siguiente renglon
                    ty += hsize + 1.5
                # pasar a la siguiente columna
                x += w
            # bajar el cursor
            self.y += hh

        # dibujar el encabezado
        draw_header()
        # recorrer las filas de datos (r = numero de fila)
        for r, row in enumerate(rows):
            # si la fila ya no cabe en la hoja...
            if self.y + row_h > self.page.h - MARGIN_BOTTOM:
                # ...hoja nueva
                self.new_page(PORTRAIT)
                # ...y repetir el encabezado
                draw_header()
            # x donde empieza la primera columna
            x = x0
            # recorrer las celdas de la fila (c = numero de columna)
            for c, (w, text) in enumerate(zip(widths, row)):
                # color normal: filas alternas blanco / gris claro
                fill, color, bold = (ZEBRA if r % 2 else WHITE), BLACK, False
                # si hay una funcion de estilo...
                if cell_fn:
                    # ...preguntarle como pintar esta celda
                    f, col, b = cell_fn(r, c, text)
                    # ...si dice color de fondo, usarlo
                    fill = fill if f is None else f
                    # ...si dice color de letra, usarlo
                    color = color if col is None else col
                    # ...si dice negrita, usarla
                    bold = bold if b is None else b
                # si la columna es de letra tipo maquina de escribir
                mono = c in mono_cols
                # fuente: F3 Courier, F2 negrita, F1 normal
                font = "F3" if mono else ("F2" if bold else "F1")
                # las letras de Courier van un poco mas chicas
                fsize = size - 0.5 if mono else size
                # recortar el texto si no cabe en la celda
                text = _fit(text, fsize, w - 4, bold, mono)
                # dibujar la celda
                self.page.rect(x, self.y, w, row_h, fill=fill, stroke=GRID)
                # ancho del texto (para centrarlo)
                tw = text_width(text, fsize, bold, mono)
                # escribir el texto centrado
                self.page.text(x + (w - tw) / 2, self.y + row_h / 2 + fsize * 0.35, text, font, fsize, color)
                # pasar a la siguiente columna
                x += w
            # bajar a la siguiente fila
            self.y += row_h
        # dejar un espacio al final de la tabla
        self.y += 4


# arma el archivo PDF final con todas las hojas
def _assemble(pages: list[_Page], title: str) -> bytes:
    # numero de hojas
    n = len(pages)
    # lista de las hojas (sus objetos son el 7, 9, 11...)
    kids = " ".join(f"{7 + 2 * i} 0 R" for i in range(n))
    # objetos del PDF: el 1 es el catalogo, el 2 la lista de paginas
    objs = [
        # objeto 1: catalogo (apunta a las paginas)
        b"<< /Type /Catalog /Pages 2 0 R >>",
        # objeto 2: lista de paginas
        f"<< /Type /Pages /Kids [{kids}] /Count {n} >>".encode(),
    ]
    # objetos 3, 4 y 5: las tres fuentes que se usan
    for base in ("Helvetica", "Helvetica-Bold", "Courier"):
        # agregar cada fuente
        objs.append(
            # (Helvetica, Helvetica negrita y Courier, con acentos en español)
            f"<< /Type /Font /Subtype /Type1 /BaseFont /{base} /Encoding /WinAnsiEncoding >>".encode())
    # objeto 6: titulo del documento
    objs.append(f"<< /Title ({_pdf_text(title)}) /Producer (GSBC BDR Decoder) >>".encode())
    # por cada hoja se agregan dos objetos: la pagina y su contenido
    for i, p in enumerate(pages):
        # objeto de la pagina: tamaño, fuentes y a donde apunta su contenido
        objs.append(
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {p.w} {p.h}] "
            f"/Resources << /Font << /F1 3 0 R /F2 4 0 R /F3 5 0 R >> >> "
            f"/Contents {8 + 2 * i} 0 R >>".encode())
        # juntar los comandos de dibujo y comprimirlos
        data = zlib.compress("\n".join(p.ops).encode("latin-1"))
        # objeto del contenido: el largo y los datos comprimidos
        objs.append(f"<< /Length {len(data)} /Filter /FlateDecode >>\nstream\n".encode()
                    + data + b"\nendstream")

    # inicio del archivo PDF
    out = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    # aqui guardo donde empieza cada objeto
    offsets = []
    # escribir cada objeto
    for i, body in enumerate(objs, start=1):
        # guardar donde empieza
        offsets.append(len(out))
        # escribirlo: 'numero 0 obj ... endobj'
        out += f"{i} 0 obj\n".encode() + body + b"\nendobj\n"
    # donde empieza la tabla de referencias
    xref = len(out)
    # escribir el encabezado de la tabla de referencias
    out += f"xref\n0 {len(objs) + 1}\n".encode() + b"0000000000 65535 f \n"
    # una linea por objeto con su posicion
    for off in offsets:
        # posicion de 10 digitos
        out += f"{off:010d} 00000 n \n".encode()
    # al final: tamaño, objeto raiz, informacion y donde esta la tabla
    out += (f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R /Info 6 0 R >>\n"
            f"startxref\n{xref}\n%%EOF\n").encode()
    # regresar los bytes del PDF
    return bytes(out)


# --------------------------------------------------------------------------
# Contenido del reporte
# --------------------------------------------------------------------------


# dibuja la portada (primera hoja)
def _cover(doc: _Doc, result, extracted_at, location: str, performed_by: str, notes: str = "") -> None:
    # hoja nueva carta vertical
    doc.new_page(PORTRAIT)
    # centro de la hoja
    cx = doc.page.w / 2
    # titulo grande
    doc.page.text_centered(cx, 72, REPORT_TITLE, "F2", 26)
    # donde empieza el aviso legal
    y = 72 + 8
    # partir el aviso legal en renglones
    for ln in _wrap(DISCLAIMER, 9, doc.content_w - 20):
        # bajar un renglon
        y += 12
        # escribirlo centrado
        doc.page.text_centered(cx, y, ln, "F1", 9)
    # dejar un espacio antes de los bloques
    doc.y = y + 18

    # ancho de la etiqueta, ancho del valor y alto de las filas
    lw, vw, rh = 170, 370, 24
    # recorrer los bloques de la portada
    for i, rows in enumerate(cover_blocks(result, extracted_at, location, performed_by, notes)):
        # si no es el primer bloque...
        if i:
            # ...dejar un espacio entre bloques
            doc.y += 16
        # si el bloque es el de Notes...
        if rows[0][0] == "Notes":
            # deja sitio para el bloque 'Total BDR Event Count' que va despues
            # ...dibujarlo con su caja especial
            doc.notes_block(lw, vw, rows[0][1], size=9.5, reserve=16 + rh)
        # si no...
        else:
            # ...dibujar el bloque normal
            doc.kv_block(rows, lw, vw, rh, size=9.5)


# dibuja la hoja de un evento
def _event_page(doc: _Doc, ev) -> None:
    # encabezado del evento
    h = ev.header
    # hoja nueva tabloide horizontal
    doc.new_page(EVENT_PAGE)
    # empezar mas arriba
    doc.y = 30
    # bloque con los datos del evento
    doc.kv_block(event_block_rows(h), 230, 250, 14.5, size=8.5)
    # dejar un espacio
    doc.y += 14

    # nombre del trigger
    trig = trigger_name(h["trigger_type"])
    # ancho disponible para la tabla
    avail = doc.page.w - 60
    # suma de los anchos relativos de las columnas
    total = sum(w for _, _, w, _ in EVENT_COLUMNS)
    # ancho real de cada columna (proporcional)
    widths = [w * avail / total for _, _, w, _ in EVENT_COLUMNS]
    # numeros de las columnas que son banderas 0/1
    flag_cols = {i for i, (_, _, _, is_flag) in enumerate(EVENT_COLUMNS) if is_flag}

    # estilo de cada celda
    def style(_r, c, text):
        # si es una columna de banderas...
        if c in flag_cols:
            # ...los 1 van amarillos y en negrita; los 0 en gris suave
            return (ON_BG, BLACK, True) if text == "1" else (None, MUTED, False)
        # las demas columnas, sin estilo especial
        return None, None, None

    # armar las filas: una por muestra, con el texto de cada celda
    rows = [[sample_cell(k, s, trig) for k, _, _, _ in EVENT_COLUMNS] for s in ev.samples]
    # dibujar la tabla con los encabezados
    doc.table(widths, [lbl for _, lbl, _, _ in EVENT_COLUMNS], rows, "c" * len(widths),
              size=7, hsize=6.3, row_h=11, x0=30, cell_fn=style)
    doc.y += 10
    # aviso legal debajo de la tabla
    doc.page.text_centered(doc.page.w / 2, doc.y + 8, DISCLAIMER, "F1", 8, NOTE)


# hoja final con las notas de decodificacion
def _notes_page(doc: _Doc, result) -> None:
    # hoja nueva
    doc.new_page(PORTRAIT)
    # titulo
    doc.heading("Decoding Notes", 16, gap_after=6)
    # lista de notas (en ingles, como el reporte)
    for n in (
        f"Each event = 20-byte header + 40 samples of 6 bytes. Sample interval: {SAMPLE_INTERVAL_S} s; "
        "Time = sample number x interval, counted from the first sample stored in the file.",
        "Samples are shown in the order stored in the file. Oldest Pre-Trigger Sample Index "
        "is reported as a data value only.",
        "Engine Hours: 3 min/bit. Power Up Time: 10 ms/bit. Event Completed = TRUE when the "
        "Event Completion ID is AA55.",
        f"Accelerator Pedal Position: raw x {ACCEL_PCT_PER_BIT} %/bit; raw 30 = 96-100 %; raw 31 = Invalid.",
        "Vehicle Speed: 1 m/s per bit, shown in mph (m/s x 2.23694) and km/h (m/s x 3.6).",
        f"Steering Angle: 7-bit raw value x {STEERING_DEG_PER_BIT} degrees/bit (no sign and no offset applied).",
        "FLR Status (Forward Looking RADAR), Cruise Control Status, Driver Service Application "
        "and Stop Lamp Switch are shown as raw 0-3 values.",
        "Trigger: only trigger type 3 (Testing) has a known name; other types are shown as a number.",
        "Highlighted cells in the event tables are bits equal to 1.",
    ):
        # escribir cada nota como punto de lista
        doc.paragraph(n, 8.5, NOTE, bullet=True)

    # si hubo avisos al decodificar...
    if result.warnings:
        # ...titulo 'File warnings'
        doc.heading("File warnings", 12, gap_before=10)
        # ...recorrer los avisos
        for w in result.warnings:
            # ...escribir cada uno
            doc.paragraph(w, 9, WARN, bullet=True)


# funcion principal: genera el PDF completo
def build_pdf(result, pdf_path: str, location: str = "", performed_by: str = "",
              extracted_at=None, notes: str = "") -> str:
    """Genera el reporte.

    location: texto de "Extraction Location" (donde se hizo la extraccion del XML).
    performed_by: texto de "Extraction Performed by" (quien hizo la extraccion).
    extracted_at: fecha y hora de la extraccion (por defecto, ahora).
    notes: texto libre de "Notes" (portada).
    """
    # si no se dio fecha, usar la de ahora
    extracted_at = extracted_at or dt.datetime.now()
    # crear el documento
    doc = _Doc(result.source_file)
    # portada
    _cover(doc, result, extracted_at, location, performed_by, notes)
    # recorrer los eventos
    for ev in result.events:
        # si el slot no esta vacio...
        if not ev.empty:
            # ...dibujar su hoja
            _event_page(doc, ev)
    # hoja de notas de decodificacion
    _notes_page(doc, result)
    # abrir el archivo PDF para escribir
    with open(pdf_path, "wb") as fh:
        # armar el PDF y guardarlo
        fh.write(_assemble(doc.pages, f"GSBC BDR Report - {result.source_file}"))
    # regresar la ruta del PDF
    return pdf_path
