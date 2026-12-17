"""
GSBC BDR Decoder - backend (decodificacion).

Lee un XML exportado de la GSBC, separa la EEPROM en eventos y decodifica
el encabezado y las muestras de cada uno.

Estructura de la EEPROM (bytes):
    5 slots de 260 bytes = 20 bytes de encabezado + 40 muestras de 6 bytes.
    Un slot vacio (todo 00) se reporta como "Empty slot".

Uso en linea de comandos (genera el PDF junto al XML):
    python bdr_decoder.py archivo.xml [-o reporte.pdf] [-l "lugar"] [-p "nombre"]
                                      [-n "notas" | --notes-file notas.txt]
    (si no se dan -l / -p / -n, se preguntan en la consola: Extraction Location y
     Extraction Performed by)

Uso desde otro script:
    from bdr_decoder import decode_file
    result = decode_file("archivo.xml")
    for ev in result.events:
        print(ev.slot, ev.header, ev.samples[:2])

El PDF se genera con bdr_pdf.py (solo libreria estandar de Python, no requiere pip).
"""

# para poder usar tipos como 'dict | None' sin problemas
from __future__ import annotations

# argparse: leer los argumentos de la consola
import argparse
# os: nombres y rutas de archivos
import os
# sys: salida de errores, stdin y codigo de salida
import sys
# ElementTree: para leer el XML
import xml.etree.ElementTree as ET
# dataclass: clases simples para guardar datos
from dataclasses import dataclass, field

# --------------------------------------------------------------------------
# Constantes de la especificacion
# --------------------------------------------------------------------------

# tamaño del encabezado de cada evento (bytes)
HEADER_SIZE = 20
# tamaño de cada muestra (bytes)
SAMPLE_SIZE = 6
# muestras por evento
SAMPLES_PER_EVENT = 40
# bytes totales de un evento (slot)
EVENT_SIZE = HEADER_SIZE + SAMPLE_SIZE * SAMPLES_PER_EVENT  # 260 bytes por slot
# si el encabezado empieza con AA55, el evento esta completo
COMPLETION_ID = 0xAA55  # 43605

ENGINE_MIN_PER_BIT = 3          # Engine Hours: 3 min/bit
POWER_UP_MS_PER_BIT = 10        # Power-Up Time: 10 ms/bit
SAMPLE_INTERVAL_S = 0.5         # intervalo entre muestras
ACCEL_PCT_PER_BIT = 3.2         # pedal: 3.2 %/bit (raw 0-29)
ACCEL_RAW_96_100 = 30           # raw 30 = 96-100 %
ACCEL_RAW_INVALID = 31          # raw 31 = invalido
SPEED_MS_PER_BIT = 1.0          # velocidad: 1 (m/s)/bit
STEERING_DEG_PER_BIT = 5.372    # volante: 5.372 grados/bit
STEERING_OFFSET_DEG = 0.0       # la especificacion no define offset ni signo

# --------------------------------------------------------------------------
# Modelo de datos
# --------------------------------------------------------------------------


# un evento ya decodificado
@dataclass
class DecodedEvent:
    # numero de slot (1 a 5)
    slot: int
    # True si el slot esta vacio (todo en ceros)
    empty: bool = False
    # datos del encabezado (diccionario)
    header: dict | None = None
    # lista con las 40 muestras
    samples: list = field(default_factory=list)
    # avisos de este evento
    warnings: list = field(default_factory=list)


# el resultado de decodificar todo el archivo
@dataclass
class DecodeResult:
    # nombre del XML
    source_file: str
    # datos del ECU que vienen en el XML (VIN, serial, etc.)
    ecu_info: dict
    # cuantos bytes tenia la EEPROM
    total_bytes: int
    # lista de eventos (uno por slot)
    events: list = field(default_factory=list)
    # avisos generales
    warnings: list = field(default_factory=list)


# columnas de muestras que usaba el formato anterior (ya casi no se usan)
# Columnas de muestra: (clave, etiqueta corta, etiqueta larga)
FLAG_COLUMNS = (
    ("abs_warning_lamp", "ABS Warn. Lamp", "ABS Warning Lamp"),
    ("atc_warning_lamp", "ATC Warn. Lamp", "ATC Warning Lamp"),
    ("abs_status", "ABS Status", "ABS Status"),
    ("abs_activity", "ABS Activity", "ABS Activity"),
    ("trailer_abs_status", "Trailer ABS Status", "Trailer ABS Status"),
    ("parking_brake", "Parking Brake", "Parking Brake"),
    ("atc_mud_snow_switch", "ATC Mud Snow", "ATC Mud Snow Switch"),
    ("abs_off_road_switch", "ABS Off Road", "ABS Off Road Switch"),
    ("bdr_nvm_event_storage", "BDR NVM Storage", "BDR NVM Event Storage"),
    ("hill_start_aid_active", "Hill Start Aid", "Hill Start Aid Active"),
    ("vdc1_brake_lamp", "VDC1 Brake Lamp", "VDC1 Brake Lamp"),
    ("esp_intervention", "ESP Interv.", "ESP Intervention"),
    ("esp_status", "ESP Status", "ESP Status"),
)

# mas columnas del formato anterior
VALUE_COLUMNS = (
    ("accel_text", "Accel. Pedal (%)", "Accelerator Pedal Position (%)"),
    ("speed_ms", "Speed (m/s)", "Vehicle Speed (m/s)"),
    ("speed_kmh", "Speed (km/h)", "Vehicle Speed (km/h)"),
    ("steering_deg", "Steering (deg)", "Steering Angle (degrees)"),
    ("stop_lamp_switch", "Stop Lamp Switch", "Stop Lamp Switch (0-3)"),
    ("cruise_control_status", "Cruise Control", "Cruise Control Status (0-3)"),
    ("radar_status", "Fwd RADAR", "Forward Looking RADAR Status (0-3)"),
    ("driver_service_application", "Driver Service App.", "Driver Service Application (0-3)"),
)

# encabezados de la tabla de resumen de eventos (la lista de slots del GUI)
SUMMARY_HEADERS = (
    "Slot", "Event Completion ID", "Event ID", "Engine Hours",
    "Power-Up Time (s)", "Trigger Type", "Samples",
)

# --------------------------------------------------------------------------
# Lectura del XML
# --------------------------------------------------------------------------


# lee el XML y regresa los datos del ECU y los bytes de la EEPROM
def read_xml(path: str) -> tuple[dict, bytes]:
    """Devuelve (etiquetas del encabezado XML, bytes de la EEPROM)."""
    # intentar abrir y leer el XML
    try:
        # parse lee el archivo y getroot() da el nodo principal
        root = ET.parse(path).getroot()
    # si el XML esta mal formado...
    except ET.ParseError as exc:
        # ...avisar con un error claro
        raise ValueError(f"Not a valid XML file: {exc}") from exc

    # buscar todas las celdas TD dentro de RawEEPROM
    cells = root.findall(".//RawEEPROM//TD")
    # si no hay celdas...
    if not cells:
        # ...no hay datos de EEPROM, error
        raise ValueError(
            'No EEPROM data found (expected <RawEEPROM> with <TD CLASS=".."/> cells).'
        )

    # aqui voy juntando los bytes
    data = bytearray()
    # recorrer cada celda (n = numero de celda, empieza en 1)
    for n, td in enumerate(cells, start=1):
        # el valor viene en el atributo CLASS, en hexadecimal (ej. 'AA')
        text = (td.get("CLASS") or "").strip()
        # convertir ese texto hexadecimal a numero
        try:
            # int(texto, 16) = de hexadecimal a entero
            value = int(text, 16)
        # si no es hexadecimal valido...
        except ValueError:
            # ...error indicando cual celda fallo
            raise ValueError(f"TD #{n} has an invalid CLASS value: {text!r}") from None
        # un byte solo puede valer de 0 a 255
        if not 0 <= value <= 255:
            # si no, error
            raise ValueError(f"TD #{n} is not a single byte: CLASS={text}")
        # guardar el byte
        data.append(value)

    # los demas datos del XML (VIN, serial, etc.) cambian segun el archivo
    # Etiquetas de encabezado: lo que venga en el XML (varia entre archivos).
    # diccionario {nombre de etiqueta: texto}
    info = {
        # etiqueta y su texto sin espacios sobrantes
        child.tag: (child.text or "").strip()
        # recorrer las etiquetas principales del XML
        for child in root
        # menos EEPromData, que son los bytes
        if child.tag != "EEPromData"
    }
    # regresar los datos del ECU y los bytes
    return info, bytes(data)


# --------------------------------------------------------------------------
# Decodificacion
# --------------------------------------------------------------------------


# decodifica los 20 bytes del encabezado (el primer byte es el 0)
def decode_header(h: bytes) -> dict:
    """Decodifica los 20 bytes del encabezado (indices 0-based)."""
    # bytes 1 y 2: Event Completion ID (primer byte * 256 + segundo)
    completion_id = (h[0] << 8) | h[1]
    # bytes 7 a 10: horas de motor, en crudo (big-endian)
    engine_raw = int.from_bytes(h[6:10], "big")
    # bytes 11 a 13: power-up, en crudo (big-endian)
    power_raw = int.from_bytes(h[10:13], "big")
    # armar el diccionario con todo ya decodificado
    return {
        # ID de evento completo (numero)
        "completion_id": completion_id,
        # True si es AA55
        "complete": completion_id == COMPLETION_ID,
        # bytes 3 a 6: numero de evento
        "event_id": int.from_bytes(h[2:6], "big"),
        # horas de motor en crudo
        "engine_hours_raw": engine_raw,
        # horas de motor en minutos (crudo * 3)
        "engine_minutes": engine_raw * ENGINE_MIN_PER_BIT,
        # horas de motor en horas
        "engine_hours": engine_raw * ENGINE_MIN_PER_BIT / 60.0,
        # power-up en crudo
        "power_up_raw": power_raw,
        # power-up en segundos (crudo * 10 ms / 1000)
        "power_up_s": power_raw * POWER_UP_MS_PER_BIT / 1000.0,
        # byte 14: indice de la muestra pre-trigger mas antigua (solo es un dato)
        "oldest_pre_trigger_index": h[13],   # solo se reporta como dato
        # bytes 15 a 18: Event Lock Number
        "event_lock_number": int.from_bytes(h[14:18], "big"),
        # byte 19: indice de la tabla de distancia de seguimiento
        "following_distance_index": h[18],
        # byte 20: tipo de trigger
        "trigger_type": h[19],
        # los 20 bytes en hexadecimal, para mostrarlos tal cual
        "raw_hex": " ".join(f"{b:02X}" for b in h),
    }


# decodifica una muestra de 6 bytes (el bit 7 es el mas importante)
def decode_sample(index: int, s: bytes) -> dict:
    """Decodifica una muestra de 6 bytes (bit 7 = bit mas significativo)."""
    # separar los 6 bytes en b1 a b6
    b1, b2, b3, b4, b5, b6 = s

    # pedal: los 5 bits de abajo del byte 2
    accel_raw = b2 & 0x1F
    # si vale 31...
    if accel_raw == ACCEL_RAW_INVALID:
        # ...es invalido: no hay porcentaje, se muestra 'Invalid'
        accel_pct, accel_text = None, "Invalid"
    # si vale 30...
    elif accel_raw == ACCEL_RAW_96_100:
        # ...es de 96 a 100 %, se muestra '96-100'
        accel_pct, accel_text = None, "96-100"
    # en cualquier otro caso...
    else:
        # ...porcentaje = crudo * 3.2
        accel_pct = accel_raw * ACCEL_PCT_PER_BIT
        # texto con un decimal
        accel_text = f"{accel_pct:.1f}"

    # velocidad: 6 bits del byte 3 (0x3F = 00111111), en m/s
    speed_ms = (b3 & 0x3F) * SPEED_MS_PER_BIT
    # volante: 7 bits del byte 5 (0x7F = 01111111)
    steering_raw = b5 & 0x7F

    # armar el diccionario de la muestra
    return {
        # numero de muestra (0 a 39)
        "index": index,
        # tiempo = numero de muestra * 0.5 s
        "time_s": index * SAMPLE_INTERVAL_S,
        # los 6 bytes en hexadecimal
        "raw_hex": " ".join(f"{b:02X}" for b in s),
        # -- Byte 1: banderas de 1 bit. '>> n' mueve el bit a la derecha y '& 1' se queda solo con ese bit --
        # Byte 1
        # bit 7: ABS Warning Lamp
        "abs_warning_lamp": (b1 >> 7) & 1,
        # bit 6: ATC Warning Lamp
        "atc_warning_lamp": (b1 >> 6) & 1,
        # bit 5: ABS Status
        "abs_status": (b1 >> 5) & 1,
        # bit 4: ABS Activity
        "abs_activity": (b1 >> 4) & 1,
        # bit 3: Trailer ABS Status
        "trailer_abs_status": (b1 >> 3) & 1,
        # bit 2: Parking Brake
        "parking_brake": (b1 >> 2) & 1,
        # bit 1: ATC Mud Snow Switch
        "atc_mud_snow_switch": (b1 >> 1) & 1,
        # bit 0: ABS Off Road Switch
        "abs_off_road_switch": b1 & 1,
        # -- Byte 2 --
        # Byte 2
        # bit 7: BDR NVM Event Storage
        "bdr_nvm_event_storage": (b2 >> 7) & 1,
        # bits 6-5: Stop Lamp Switch (0 a 3, valor crudo; '& 0x03' deja solo 2 bits)
        "stop_lamp_switch": (b2 >> 5) & 0x03,
        # pedal en crudo
        "accel_raw": accel_raw,
        # pedal en %, o None si es invalido o 96-100
        "accel_pct": accel_pct,
        # pedal como texto
        "accel_text": accel_text,
        # -- Byte 3 --
        # Byte 3
        # bit 6: Hill Start Aid Active
        "hill_start_aid_active": (b3 >> 6) & 1,
        # velocidad en m/s
        "speed_ms": speed_ms,
        # velocidad en km/h (m/s * 3.6)
        "speed_kmh": speed_ms * 3.6,
        # -- Byte 4 --
        # Byte 4
        # bits 7-6: Cruise Control Status (0 a 3)
        "cruise_control_status": (b4 >> 6) & 0x03,
        # bits 5-4: Forward Looking RADAR Status (0 a 3)
        "radar_status": (b4 >> 4) & 0x03,
        # -- Byte 5 --
        # Byte 5
        # bit 7: VDC1 Brake Lamp
        "vdc1_brake_lamp": (b5 >> 7) & 1,
        # volante en crudo
        "steering_raw": steering_raw,
        # volante en grados = crudo * 5.372 (+ offset, que es 0)
        "steering_deg": steering_raw * STEERING_DEG_PER_BIT + STEERING_OFFSET_DEG,
        # -- Byte 6 --
        # Byte 6
        # bits 7-6: Driver Service Application (0 a 3)
        "driver_service_application": (b6 >> 6) & 0x03,
        # bit 5: ESP Intervention
        "esp_intervention": (b6 >> 5) & 1,
        # bit 4: ESP Status
        "esp_status": (b6 >> 4) & 1,
        # bits que la especificacion dice que no se usan (byte 3 bit 7, byte 4 bits 3-0, byte 6 bits 3-0)
        # Bits no definidos / no usados (byte 3 bit 7, byte 4 bits 3-0, byte 6 bits 3-0)
        # True si alguno de esos bits viene encendido (para avisar)
        "undefined_bits_set": bool((b3 & 0x80) or (b4 & 0x0F) or (b6 & 0x0F)),
    }


# decodifica un slot de 260 bytes
def decode_event(slot: int, chunk: bytes) -> DecodedEvent:
    # si todos los bytes son 0...
    if not any(chunk):
        # ...el slot esta vacio
        return DecodedEvent(slot=slot, empty=True)

    # decodificar el encabezado (los primeros 20 bytes)
    ev = DecodedEvent(slot=slot, header=decode_header(chunk[:HEADER_SIZE]))
    # el resto son las muestras
    body = chunk[HEADER_SIZE:]
    # cuantas muestras completas hay
    n = len(body) // SAMPLE_SIZE
    # si hay menos de 40...
    if n < SAMPLES_PER_EVENT:
        # ...avisar
        ev.warnings.append(f"Slot {slot}: only {n} of {SAMPLES_PER_EVENT} samples present.")
    # las muestras se muestran en el mismo orden en que vienen en el archivo
    # Las muestras se muestran en el orden en que vienen en el archivo.
    # decodificar cada muestra, de 6 en 6 bytes
    ev.samples = [decode_sample(i, body[i * SAMPLE_SIZE:(i + 1) * SAMPLE_SIZE]) for i in range(n)]

    # si el ID no es AA55...
    if not ev.header["complete"]:
        # ...avisar que el evento no esta completo
        ev.warnings.append(
            f"Slot {slot}: Event Completion ID is {ev.header['completion_id']:04X}, not AA55."
        )
    # si alguna muestra trae bits 'no usados' encendidos...
    if any(s["undefined_bits_set"] for s in ev.samples):
        # ...avisar
        ev.warnings.append(f"Slot {slot}: some bits marked as undefined/unused are set.")
    # regresar el evento
    return ev


# funcion principal: lee el XML y decodifica todos los slots
def decode_file(path: str) -> DecodeResult:
    # leer el XML (datos del ECU y bytes)
    info, data = read_xml(path)
    # crear el resultado vacio
    result = DecodeResult(
        source_file=os.path.basename(path), ecu_info=info, total_bytes=len(data)
    )

    # si el tamaño no es multiplo de 260...
    if len(data) % EVENT_SIZE:
        # ...avisar
        result.warnings.append(
            f"EEPROM size ({len(data)} bytes) is not a multiple of {EVENT_SIZE}."
        )
    # cuantos slots completos caben
    full = len(data) // EVENT_SIZE
    # si no cabe ni uno...
    if full == 0:
        # ...avisar que no se decodifico nada
        result.warnings.append(f"EEPROM has fewer than {EVENT_SIZE} bytes; no events decoded.")

    # recorrer los slots (1, 2, 3...)
    for slot in range(1, full + 1):
        # tomar los 260 bytes de este slot
        chunk = data[(slot - 1) * EVENT_SIZE: slot * EVENT_SIZE]
        # decodificarlo
        ev = decode_event(slot, chunk)
        # agregarlo al resultado
        result.events.append(ev)
        # juntar sus avisos con los generales
        result.warnings.extend(ev.warnings)

    # bytes que sobran al final
    rest = len(data) - full * EVENT_SIZE
    # si sobran...
    if rest:
        # ...avisar que se ignoran
        result.warnings.append(f"Slot {full + 1}: only {rest} trailing byte(s), ignored.")
    # regresar el resultado
    return result


# --------------------------------------------------------------------------
# Formato de texto (lo usan el PDF y la interfaz)
# --------------------------------------------------------------------------


# convierte un valor de muestra a texto
def fmt(key: str, value) -> str:
    """Formato de texto de un valor de muestra."""
    # tiempo: 1 decimal
    if key == "time_s":
        return f"{value:.1f}"
    # velocidad m/s: sin ceros de mas
    if key == "speed_ms":
        return f"{value:g}"
    # velocidad km/h: 1 decimal
    if key == "speed_kmh":
        return f"{value:.1f}"
    # volante: 2 decimales
    if key == "steering_deg":
        return f"{value:.2f}"
    # cualquier otro: tal cual
    return str(value)


# convierte segundos a horas:minutos:segundos
def _hms(seconds: float) -> str:
    # horas completas
    h = int(seconds // 3600)
    # minutos completos
    m = int((seconds % 3600) // 60)
    # segundos que sobran
    s = seconds % 60
    # armar el texto (ej. 00:03:21.50)
    return f"{h:02d}:{m:02d}:{s:05.2f}"


# filas (campo, valor) del encabezado, del formato anterior
def header_rows(h: dict) -> list[tuple[str, str]]:
    """Filas (campo, valor) del encabezado ya decodificado."""
    # lista de pares (nombre del campo, valor)
    return [
        ("Event Completion ID",
         f"{h['completion_id']:04X} = {'TRUE' if h['complete'] else 'FALSE'}"),
        ("Event ID Number", f"{h['event_id']} (0x{h['event_id']:08X})"),
        ("Engine Hours",
         f"{h['engine_hours_raw']} raw = {h['engine_minutes']} min ({h['engine_hours']:.2f} h)"),
        ("Power-Up Time",
         f"{h['power_up_raw']} raw = {h['power_up_s']:.2f} s ({_hms(h['power_up_s'])})"),
        ("Oldest Pre-Trigger Sample Index", str(h["oldest_pre_trigger_index"])),
        ("Event Lock Number", str(h["event_lock_number"])),
        ("Active Following Distance Table Index", str(h["following_distance_index"])),
        ("Trigger Type", str(h["trigger_type"])),
        ("Header bytes (hex)", h["raw_hex"]),
    ]


# una fila de resumen por slot (para la lista de eventos del GUI)
def event_summary(ev: DecodedEvent) -> list[str]:
    """Una fila de resumen por slot (para la tabla de eventos)."""
    # si el slot esta vacio...
    if ev.empty:
        # ...fila de 'slot vacio'
        return [str(ev.slot), "(empty slot)", "-", "-", "-", "-", "0"]
    # atajo para el encabezado
    h = ev.header
    # fila con los datos principales del evento
    return [
        str(ev.slot),
        f"{h['completion_id']:04X} = {'TRUE' if h['complete'] else 'FALSE'}",
        str(h["event_id"]),
        f"{h['engine_minutes']} min ({h['engine_hours']:.2f} h)",
        f"{h['power_up_s']:.2f}",
        str(h["trigger_type"]),
        str(len(ev.samples)),
    ]


# --------------------------------------------------------------------------
# Contenido del reporte (lo comparten el PDF y la interfaz)
# --------------------------------------------------------------------------

# version de la herramienta (sale en la portada)
TOOL_VERSION = "1.0"
# nombres de los trigger; por ahora solo se conoce el 3
TRIGGER_NAMES = {3: "Testing"}   # solo se conoce el 3; los demas se muestran como numero
# para convertir m/s a mph
MPH_PER_MS = 2.2369362920544
# maximo de caracteres para Location y Performed by
MAX_FIELD_CHARS = 200            # largo maximo de los textos que escribe el usuario

# columnas de la tabla de muestras del reporte
# Columnas de la tabla de muestras del reporte:
# (clave, encabezado, peso de ancho, es_bit_0_1)
# "Raw bytes" no va en el reporte; la interfaz lo agrega al final (RAW_COLUMN).
# cada una es (clave, titulo, ancho relativo, es bandera 0-1)
EVENT_COLUMNS = [
    ("time_s", "Time", 30, False),
    ("trigger", "Trigger", 52, False),
    ("radar_status", "FLR Status", 44, False),
    ("abs_status", "ABS Status", 44, True),
    ("trailer_abs_status", "Trailer ABS Status", 50, True),
    ("esp_status", "ESP Status", 44, True),
    ("abs_warning_lamp", "ABS Warning Lamp", 50, True),
    ("atc_warning_lamp", "ATC Warning Lamp", 50, True),
    ("atc_mud_snow_switch", "ATC Mud Snow Switch", 52, True),
    ("abs_off_road_switch", "ABS Off Road Switch", 52, True),
    ("speed_mph", "Vehicle Speed (mph)", 52, False),
    ("speed_kmh", "Vehicle Speed (km/h)", 52, False),
    ("steering_deg", "Steering Angle (degrees)", 56, False),
    ("accel", "Accelerator Pedal Position", 58, False),
    ("driver_service_application", "Driver Service Application", 58, False),
    ("parking_brake", "Parking Brake", 46, True),
    ("cruise_control_status", "Cruise Control Status", 52, False),
    ("vdc1_brake_lamp", "VDC1 Brake Lamp", 48, True),
    ("abs_activity", "ABS Activity", 46, True),
    ("esp_intervention", "ESP Intervention", 50, True),
    ("hill_start_aid_active", "Hill Start Aid Active", 50, True),
    ("bdr_nvm_event_storage", "BDR NVM Event Storage", 54, True),
    ("stop_lamp_switch", "Stop Lamp Switch", 50, False),
]
# Raw bytes solo aparece en el GUI
RAW_COLUMN = ("raw_hex", "Raw bytes")   # solo en la interfaz


# maximo de caracteres para Notes (limite de seguridad)
MAX_NOTES_CHARS = 6000           # tope de seguridad para las notas (texto libre)


# limpia el texto de Notes: deja cualquier simbolo, solo quita caracteres de control
def clean_notes(text) -> str:
    """Notes: texto libre. Conserva saltos de linea, espacios y cualquier simbolo;
    solo quita caracteres de control y espacios sobrantes al final."""
    # unificar saltos de linea y cambiar tabuladores por 4 espacios
    t = str(text or "").replace("\r\n", "\n").replace("\r", "\n").replace("\t", "    ")
    # quitar caracteres de control (menos el salto de linea)
    t = "".join(c for c in t if c == "\n" or c >= " " and c != "\x7f")
    # quitar espacios al final de cada linea y cortar al maximo permitido
    return "\n".join(ln.rstrip() for ln in t.split("\n")).strip("\n")[:MAX_NOTES_CHARS]


# limpia Location y Performed by: un solo renglon, espacios normales
def clean_field(text) -> str:
    """Texto escrito por el usuario: espacios normalizados y largo acotado."""
    # unir las palabras con un espacio y cortar al maximo
    return " ".join(str(text or "").split())[:MAX_FIELD_CHARS]


# nombre del trigger (si no se conoce, el numero)
def trigger_name(trigger_type: int) -> str:
    # buscar el nombre; si no existe, usar el numero
    return TRIGGER_NAMES.get(trigger_type, str(trigger_type))


# texto de una celda de la tabla de muestras
def sample_cell(key: str, s: dict, trig: str) -> str:
    """Texto de una celda de la tabla de muestras del reporte (o de la interfaz)."""
    # tiempo con 1 decimal
    if key == "time_s":
        return f"{s['time_s']:.1f}"
    # trigger: el nombre que ya viene calculado
    if key == "trigger":
        return trig
    # velocidad en mph
    if key == "speed_mph":
        return f"{s['speed_ms'] * MPH_PER_MS:.2f}"
    # velocidad en km/h con 2 decimales
    if key == "speed_kmh":
        return f"{s['speed_kmh']:.2f}"
    # volante con 2 decimales
    if key == "steering_deg":
        return f"{s['steering_deg']:.2f}"
    # pedal: con 2 decimales, o el texto si es invalido / 96-100
    if key == "accel":
        return f"{s['accel_pct']:.2f}" if s["accel_pct"] is not None else s["accel_text"]
    # los demas: el valor tal cual como texto
    return str(s[key])


# datos del bloque que aparece arriba de cada evento en el reporte
def event_block_rows(h: dict) -> list[tuple[str, str]]:
    """Bloque de datos de cada evento, tal como va en el reporte."""
    # minutos de motor
    minutes = h["engine_minutes"]
    # lista de pares (nombre, valor)
    return [
        # TRUE si el evento esta completo
        ("Event Completed", "TRUE" if h["complete"] else "FALSE"),
        # numero de evento
        ("Event Number", str(h["event_id"])),
        # Event Lock Number
        ("Event Lock Number", str(h["event_lock_number"])),
        # horas y minutos (ej. '0 hours 3 minutes')
        ("Engine Hours", f"{minutes // 60} hours {minutes % 60} minutes"),
        # power-up en segundos
        ("Power Up Time", f"{h['power_up_s']:.2f} seconds"),
        # tipo de trigger
        ("Trigger Type", str(h["trigger_type"])),
        # indice de la tabla de distancia de seguimiento
        ("FDA Table Index", str(h["following_distance_index"])),
        # indice de la muestra pre-trigger mas antigua
        ("Oldest Pre-Trigger Sample Index", str(h["oldest_pre_trigger_index"])),
    ]


# arma los bloques de la primera hoja (portada)
def cover_blocks(result: DecodeResult, extracted_at=None, location="", performed_by="", notes=""):
    """Bloques de la portada: lista de bloques, cada uno una lista de (campo, valor).

    extracted_at: datetime de la extraccion (None = todavia no se genera el reporte).
    location / performed_by: lo que escribe el usuario (Extraction Location /
    Extraction Performed by); notes: texto libre de "Notes".
    """
    # datos del ECU que vienen en el XML
    info = result.ecu_info

    # busca un dato del ECU; si no hay, pone '-'
    def g(tag):
        # el dato, o '-' si viene vacio
        return info.get(tag) or "-"

    # cuantos eventos tienen datos
    n_events = sum(1 for ev in result.events if not ev.empty)
    # lista de bloques; cada bloque es una lista de (campo, valor)
    return [
        # bloque 1: datos de la extraccion
        [
            # fecha (vacia si todavia no se genera el PDF)
            ("Extraction Date", f"{extracted_at:%Y-%m-%d}" if extracted_at else ""),
            # hora (igual)
            ("Extraction Time", f"{extracted_at:%H:%M:%S}" if extracted_at else ""),
            # version de la herramienta
            ("Extraction Tool Version", TOOL_VERSION),
            # lo que escribio el usuario como lugar
            ("Extraction Location", clean_field(location)),
            # lo que escribio el usuario como nombre
            ("Extraction Performed by", clean_field(performed_by)),
        ],
        # bloque 2: datos del vehiculo y el ECU
        [
            # marca del vehiculo
            ("Vehicle Make", g("VehicleMake")),
            # modelo del vehiculo
            ("Vehicle Model", g("VehicleModel")),
            # marca del ECU
            ("ECU Make", g("Make")),
            # modelo del ECU
            ("ECU Model", g("Model")),
            # VIN
            ("VIN", g("Vin")),
            # tipo de ECU
            ("ECU Type", g("AbsEcuType")),
            # numero de parte
            ("ECU Part Number", g("AbsEcuPartNumber")),
            # numero de serie
            ("ECU Serial Number", g("AbsEcuSerialNumber")),
        ],
        # bloque 3: Notes (texto libre del usuario)
        [("Notes", clean_notes(notes))],
        # bloque 4: total de eventos
        [("Total BDR Event Count", str(n_events))],
    ]


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------


# pide las Notes por consola (varias lineas)
def _ask_notes() -> str:
    """Notes por consola: varias lineas, termina con una linea vacia."""
    # si no hay consola interactiva, no pregunta
    if not sys.stdin or not sys.stdin.isatty():
        # texto vacio
        return ""
    # mostrar la indicacion
    print("Notes (optional, free text; finish with an empty line):")
    # aqui voy guardando las lineas
    lines = []
    # repetir hasta que el usuario deje una linea vacia
    while True:
        # leer una linea
        ln = input("> ")
        # si esta vacia...
        if not ln.strip():
            # ...terminar
            break
        # si no, guardarla
        lines.append(ln)
    # unir las lineas con saltos de linea
    return "\n".join(lines)


# pregunta algo en la consola
def _ask(prompt: str) -> str:
    """Pregunta en la consola; sin consola interactiva devuelve texto vacio."""
    # si no hay consola interactiva, no pregunta
    if not sys.stdin or not sys.stdin.isatty():
        # texto vacio
        return ""
    # mostrar la pregunta y regresar lo que escriba
    return input(prompt)


# modo consola: XML -> PDF
def main(argv=None) -> int:
    # crear el lector de argumentos
    ap = argparse.ArgumentParser(description="GSBC BDR Decoder: XML -> PDF")
    # argumento obligatorio: el XML
    ap.add_argument("xml", help="XML de entrada")
    # -o: nombre del PDF
    ap.add_argument("-o", "--output", help="PDF de salida (por defecto junto al XML)")
    # -l: lugar de la extraccion
    ap.add_argument("-l", "--location",
                    help="Extraction Location: donde se hizo la extraccion del XML "
                         "(si se omite, se pregunta en la consola)")
    # -p: quien hizo la extraccion
    ap.add_argument("-p", "--performed-by",
                    help="Extraction Performed by: nombre de quien hizo la extraccion "
                         "(si se omite, se pregunta en la consola)")
    # -n: notas en texto
    ap.add_argument("-n", "--notes",
                    help="Notes: texto libre (use \\n para salto de linea). "
                         "Si se omite, se pregunta en la consola")
    # --notes-file: notas desde un archivo de texto
    ap.add_argument("--notes-file", help="Archivo de texto (UTF-8) con las Notes")
    # leer los argumentos
    args = ap.parse_args(argv)

    # PDF de salida: el que se pidio, o el nombre del XML + '_report.pdf'
    out = args.output or os.path.splitext(args.xml)[0] + "_report.pdf"
    # decodificar el XML
    try:
        # importar el generador de PDF (debe estar en la misma carpeta)
        from bdr_pdf import build_pdf
        # decodificar el archivo
        result = decode_file(args.xml)
    # si falta bdr_pdf.py...
    except ImportError as exc:
        # ...avisar
        print(f"Error: {exc}. Keep bdr_pdf.py in the same folder as bdr_decoder.py.", file=sys.stderr)
        # salir con error
        return 1
    # si el archivo no se puede leer o el XML esta mal...
    except (OSError, ValueError) as exc:
        # ...mostrar el error
        print(f"Error: {exc}", file=sys.stderr)
        # salir con error
        return 1

    # pedir los datos que falten
    try:
        # lugar: el que se paso con -l, o preguntar
        location = args.location if args.location is not None else _ask(
            "Extraction Location (where the XML was extracted): ")
        # nombre: el que se paso con -p, o preguntar
        performed_by = args.performed_by if args.performed_by is not None else _ask(
            "Extraction Performed by (name of the person): ")
        # si se paso un archivo de notas...
        if args.notes_file:
            # ...abrirlo (UTF-8)
            with open(args.notes_file, encoding="utf-8-sig", errors="replace") as fh:
                # ...y leer todo el texto
                notes = fh.read()
        # si se paso -n...
        elif args.notes is not None:
            # ...usar ese texto ('\n' se vuelve salto de linea)
            notes = args.notes.replace("\\n", "\n")
        # si no se paso nada...
        else:
            # ...preguntar por consola
            notes = _ask_notes()
    # si el usuario cancela (Ctrl+C o Ctrl+Z)...
    except (EOFError, KeyboardInterrupt):
        # ...avisar
        print("\nCancelled.", file=sys.stderr)
        # salir (130 = cancelado)
        return 130
    # si no se pudo leer el archivo de notas...
    except OSError as exc:
        # ...mostrar el error
        print(f"Error: {exc}", file=sys.stderr)
        # salir con error
        return 1

    # generar el PDF
    try:
        # crear el PDF con lo decodificado y lo que escribio el usuario
        build_pdf(result, out, location, performed_by, notes=notes)
    # si no se pudo escribir el archivo...
    except OSError as exc:
        # ...mostrar el error
        print(f"Error: {exc}", file=sys.stderr)
        # salir con error
        return 1

    # mostrar los avisos de la decodificacion
    for w in result.warnings:
        # cada aviso en pantalla
        print(f"Warning: {w}", file=sys.stderr)
    # cuantos slots estaban vacios
    n_empty = sum(1 for e in result.events if e.empty)
    # resumen: eventos decodificados y slots vacios
    print(f"{len(result.events) - n_empty} event(s) decoded, {n_empty} empty slot(s).")
    # donde quedo el PDF
    print(f"PDF written: {out}")
    # 0 = todo bien
    return 0


# solo corre main() si se ejecuta este archivo directo (no si lo importan)
if __name__ == "__main__":
    sys.exit(main())
