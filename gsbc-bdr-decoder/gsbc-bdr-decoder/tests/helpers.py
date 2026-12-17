"""Helpers para los tests: arman bytes y XML sinteticos (sin datos reales)."""

HEADER_SIZE, SAMPLE_SIZE, SAMPLES, SLOT_SIZE = 20, 6, 40, 260


def encode_header(event_id=1, engine_raw=100, power_raw=10000, oldest=0,
                  lock=0, fda=0, trigger=3, complete=True):
    """20 bytes de encabezado (big-endian)."""
    return (
        (b"\xAA\x55" if complete else b"\x00\x00")
        + event_id.to_bytes(4, "big")
        + engine_raw.to_bytes(4, "big")
        + power_raw.to_bytes(3, "big")
        + bytes([oldest])
        + lock.to_bytes(4, "big")
        + bytes([fda, trigger])
    )


def encode_sample(abs_warning_lamp=0, atc_warning_lamp=0, abs_status=0, abs_activity=0,
                  trailer_abs_status=0, parking_brake=0, atc_mud_snow_switch=0,
                  abs_off_road_switch=0, bdr_nvm_event_storage=0, stop_lamp_switch=0,
                  accel_raw=0, hill_start_aid_active=0, speed_ms=0, cruise_control_status=0,
                  radar_status=0, vdc1_brake_lamp=0, steering_raw=0,
                  driver_service_application=0, esp_intervention=0, esp_status=0):
    """6 bytes de muestra segun el mapa de bits de la especificacion."""
    b1 = (abs_warning_lamp << 7 | atc_warning_lamp << 6 | abs_status << 5 | abs_activity << 4
          | trailer_abs_status << 3 | parking_brake << 2 | atc_mud_snow_switch << 1
          | abs_off_road_switch)
    b2 = bdr_nvm_event_storage << 7 | stop_lamp_switch << 5 | accel_raw
    b3 = hill_start_aid_active << 6 | speed_ms
    b4 = cruise_control_status << 6 | radar_status << 4
    b5 = vdc1_brake_lamp << 7 | steering_raw
    b6 = driver_service_application << 6 | esp_intervention << 5 | esp_status << 4
    return bytes([b1, b2, b3, b4, b5, b6])


def make_event(header: bytes, samples: list) -> bytes:
    """Un slot completo de 260 bytes."""
    assert len(header) == HEADER_SIZE and len(samples) == SAMPLES
    return header + b"".join(samples)


def build_xml(eeprom: bytes, vin="SAMPLE00000000001", part="00000000 00000000",
              serial="0000000", ecu_type="GSBC") -> str:
    """XML con la misma estructura que exporta la herramienta de la GSBC."""
    rows = []
    for i in range(0, len(eeprom), 2):
        pair = eeprom[i:i + 2]
        tds = "".join(f'<TD CLASS="{b:02X}" />' for b in pair)
        rows.append(f"      <TR>{tds}</TR>")
    return (
        '<?xml version="1.0" encoding="utf-8"?>\n'
        "<GSBCParameters>\n"
        "  <Make></Make>\n  <Model></Model>\n"
        f"  <Vin>{vin}</Vin>\n"
        f"  <AbsEcuType>{ecu_type}</AbsEcuType>\n"
        f"  <AbsEcuPartNumber>{part}</AbsEcuPartNumber>\n"
        f"  <AbsEcuSerialNumber>{serial}</AbsEcuSerialNumber>\n"
        "  <EEPromData>\n    <RawEEPROM>\n" + "\n".join(rows) + "\n    </RawEEPROM>\n  </EEPromData>\n"
        "</GSBCParameters>\n"
    )


def demo_eeprom() -> bytes:
    """EEPROM de ejemplo: 2 eventos sinteticos + 3 slots vacios."""
    def braking_event(event_id, top_speed):
        samples = []
        for i in range(SAMPLES):
            speed = max(0, top_speed - i)                  # frena 1 m/s por muestra
            braking = i >= 20 and speed > 0
            samples.append(encode_sample(
                abs_status=1, esp_status=1, speed_ms=speed,
                accel_raw=0 if braking else min(29, 8 + i // 3),
                abs_activity=int(braking and i % 3 == 0),
                stop_lamp_switch=1 if braking else 0,
                steering_raw=0, cruise_control_status=0,
            ))
        return make_event(encode_header(event_id=event_id, engine_raw=100 + event_id,
                                        power_raw=10000 + 500 * event_id, oldest=0,
                                        lock=0, fda=0, trigger=3), samples)

    empty = bytes(SLOT_SIZE)
    return braking_event(1, 25) + braking_event(2, 18) + empty * 3
