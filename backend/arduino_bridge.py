
import threading
import time

import serial
import uvicorn
from fastapi import FastAPI
from pydantic import BaseModel

ARDUINO_PORT = "COM6"
BAUD_RATE = 9600

app = FastAPI(title="AquaSense Arduino Bridge")

ultima_leitura = {
    "humidity": None,
    "raw": None,
    "connected": False
}

arduino_serial = None
serial_lock = threading.Lock()

ack_events = {
    "PUMP_ON": threading.Event(),
    "PUMP_OFF": threading.Event()
}


class ValveCommand(BaseModel):
    state: str
    duration: int = 0


def ler_arduino():
    global ultima_leitura, arduino_serial

    while True:
        try:
            print(f"Conectando ao Arduino em {ARDUINO_PORT}...")

            with serial.Serial(
                ARDUINO_PORT,
                BAUD_RATE,
                timeout=0.2,
                write_timeout=1
            ) as arduino:

                arduino_serial = arduino

                time.sleep(2)
                print("Arduino conectado!")

                ultima_leitura["connected"] = True

                while True:
                    linha = arduino.readline().decode(
                        "utf-8", errors="ignore"
                    ).strip()

                    if not linha:
                        continue

                    print(f"Arduino: {linha}")

                    if linha == "ACK:PUMP_ON":
                        ack_events["PUMP_ON"].set()

                    elif linha == "ACK:PUMP_OFF":
                        ack_events["PUMP_OFF"].set()

                    elif "Leitura:" in linha and "Umidade:" in linha:
                        try:
                            partes = linha.split("|")

                            raw = int(
                                partes[0].split(":")[1].strip()
                            )

                            humidity = int(
                                partes[1].split(":")[1]
                                .replace("%", "")
                                .strip()
                            )

                            ultima_leitura.update({
                                "humidity": humidity,
                                "raw": raw,
                                "connected": True
                            })

                        except (ValueError, IndexError):
                            print("Não foi possível interpretar a leitura.")

        except serial.SerialException as erro:
            ultima_leitura["connected"] = False
            print(f"Erro na conexão com Arduino: {erro}")

        finally:
            arduino_serial = None

        time.sleep(3)


@app.get("/health")
def health():
    return {
        "status": "online",
        "arduino_connected": ultima_leitura["connected"]
    }


@app.get("/sensors")
def sensors():
    if ultima_leitura["humidity"] is None:
        return {
            "available": False,
            "message": "Aguardando leitura do sensor."
        }

    return {
        "humidity": ultima_leitura["humidity"],
        "temperature": None
    }


@app.post("/valve")
def valve(command: ValveCommand):
    state = command.state.lower()

    if state == "on":
        codigo = "PUMP_ON"
    elif state == "off":
        codigo = "PUMP_OFF"
    else:
        return {
            "success": False,
            "message": "Comando inválido."
        }

    if arduino_serial is None or not arduino_serial.is_open:
        return {
            "success": False,
            "message": "Arduino não conectado."
        }

    evento = ack_events[codigo]
    evento.clear()

    try:
        with serial_lock:
            arduino_serial.write((codigo + "\n").encode("utf-8"))
            arduino_serial.flush()

        print(f"Comando enviado: {codigo}")

        if evento.wait(timeout=2):
            return {
                "success": True,
                "message": f"Arduino confirmou {codigo}."
            }

        return {
            "success": False,
            "message": f"Arduino não confirmou {codigo}."
        }

    except (serial.SerialException, OSError) as erro:
        return {
            "success": False,
            "message": str(erro)
        }


if __name__ == "__main__":
    thread = threading.Thread(
        target=ler_arduino,
        daemon=True
    )
    thread.start()

    uvicorn.run(app, host="127.0.0.1", port=8001)
