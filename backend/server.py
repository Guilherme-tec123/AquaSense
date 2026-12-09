
from fastapi import FastAPI, APIRouter, HTTPException, Depends, Request, Header
from fastapi.responses import StreamingResponse, JSONResponse, PlainTextResponse
from google import genai
from dotenv import load_dotenv
from starlette.middleware.cors import CORSMiddleware
from motor.motor_asyncio import AsyncIOMotorClient
import os
SIMULATION_MODE = os.getenv("AQUASENSE_SIMULATION", "false").lower() == "true"
import logging
from pathlib import Path
from pydantic import BaseModel, Field, ConfigDict
from typing import List, Optional
import uuid
from datetime import datetime, timezone, timedelta
from zoneinfo import ZoneInfo
import requests
import json
import asyncio

ROOT_DIR = Path(__file__).parent
load_dotenv(ROOT_DIR / '.env')

# MongoDB connection
mongo_url = os.environ['MONGO_URL']
client = AsyncIOMotorClient(mongo_url)
db = client[os.environ['DB_NAME']]


# Main application
app = FastAPI()
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "https://localhost",
        "http://localhost",
        "http://localhost:3000",
        "http://127.0.0.1:3000",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# API router
api_router = APIRouter(prefix="/api")

LITERS_PER_MIN = 1.5
LOCAL_TZ = ZoneInfo("America/Sao_Paulo")


def _local_date(iso):
    return datetime.fromisoformat(iso).astimezone(LOCAL_TZ).date()


from auth import build_auth  # noqa: E402
auth_router, current_user, auth_setup = build_auth(db)


# MODELS

class StatusCheck(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    client_name: str
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class StatusCheckCreate(BaseModel):
    client_name: str


class Schedule(BaseModel):
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    days: List[str]
    time: str
    duration: int = 10
    enabled: bool = True


class ScheduleInput(BaseModel):
    days: List[str]
    time: str
    duration: int = 10
    enabled: bool = True


class IrrigationAction(BaseModel):
    duration: int = 10


class ArduinoSettings(BaseModel):
    address: str


class AssistantInput(BaseModel):
    message: str
    context: dict = {}


class EconomySettings(BaseModel):
    enabled: bool
    threshold: int = Field(60, ge=10, le=95)


class DeviceReport(BaseModel):
    problem: str = Field(min_length=1, max_length=300)
    level: str = "critical"


# GENERAL ROUTES

@api_router.get("/")
async def root():
    return {"message": "AquaSense API online"}


def _uid(user):
    return user["_id"]


async def _arduino(uid):
    return await db.settings.find_one(
        {"key": "arduino", "user_id": uid},
        {"_id": 0}
    )


async def _add_alert(uid, message, level="warning", source="sistema"):
    recent = (
        datetime.now(timezone.utc) - timedelta(minutes=10)
    ).isoformat()

    if await db.alerts.find_one({
        "user_id": uid,
        "message": message,
        "created_at": {"$gte": recent}
    }):
        return

    await db.alerts.insert_one({
        "id": str(uuid.uuid4()),
        "user_id": uid,
        "message": message,
        "level": level,
        "source": source,
        "read": False,
        "created_at": datetime.now(timezone.utc).isoformat()
    })


# SENSOR READING

async def _read_sensors(uid, arduino):
    if not (
        arduino
        and arduino.get("connected")
        and arduino.get("address")
    ):
        return {"available": False}

    try:
        resp = await asyncio.to_thread(
            requests.get,
            f"{arduino['address'].rstrip('/')}/sensors",
            timeout=3
        )

        if resp.ok:
            payload = resp.json()
            problem = payload.get("problem") or payload.get("error")

            if problem:
                await _add_alert(
                    uid,
                    f"Arduino relatou: {problem}",
                    "critical",
                    "arduino"
                )

            return {
                "available": True,
                "humidity": int(payload.get("humidity", 0)),
                "temperature": payload.get("temperature")
            }

    except Exception:
        pass

    await _add_alert(
        uid,
        "O sensor do Arduino não respondeu à leitura de umidade.",
        "warning",
        "arduino"
    )

    return {
        "available": False,
        "message": "Arduino não respondeu à leitura."
    }


# ECONOMY

async def _get_economy(uid):
    doc = await db.settings.find_one(
        {"key": "economy", "user_id": uid},
        {"_id": 0}
    )

    return {
        "enabled": bool(doc and doc.get("enabled")),
        "threshold": (doc or {}).get("threshold", 60)
    }


@api_router.get("/economy")
async def get_economy(user=Depends(current_user)):
    return await _get_economy(_uid(user))


@api_router.put("/economy")
async def put_economy(
    body: EconomySettings,
    user=Depends(current_user)
):
    await db.settings.update_one(
        {"key": "economy", "user_id": _uid(user)},
        {
            "$set": {
                "key": "economy",
                "user_id": _uid(user),
                **body.model_dump()
            }
        },
        upsert=True
    )

    return body.model_dump()


# VALVE

async def _send_valve(uid, state, duration=0):
    arduino = await _arduino(uid)

    if not (arduino and arduino.get("address")):
        return {
            "sent": False,
            "message": "Arduino não configurado"
        }

    try:
        resp = await asyncio.to_thread(
            requests.post,
            f"{arduino['address'].rstrip('/')}/valve",
            json={"state": state, "duration": duration},
            timeout=1.5
        )

        if resp.ok:
            return {
                "sent": True,
                "message": "Válvula acionada"
            }

        message = f"Arduino respondeu {resp.status_code}"

    except Exception:
        message = "Arduino não respondeu ao comando"

    await _add_alert(
        uid,
        f"A válvula não confirmou o comando '{state}': {message}.",
        "critical",
        "válvula"
    )

    return {"sent": False, "message": message}


# DEVICE

@api_router.post("/device/report")
async def device_report(
    body: DeviceReport,
    x_device_token: str = Header(...)
):
    owner = await db.users.find_one({
        "device_token": x_device_token
    })

    if not owner:
        raise HTTPException(401, "Token do dispositivo inválido")

    level = (
        body.level
        if body.level in {"warning", "critical"}
        else "critical"
    )

    await _add_alert(
        str(owner["_id"]),
        f"Arduino relatou: {body.problem}",
        level,
        "arduino"
    )

    return {"ok": True}


@api_router.get("/device/token")
async def device_token(user=Depends(current_user)):
    doc = await db.users.find_one(
        {"email": user["email"]},
        {"device_token": 1}
    )

    return {"device_token": doc.get("device_token")}


# ALERTS

@api_router.get("/alerts")
async def list_alerts(user=Depends(current_user)):
    items = await db.alerts.find(
        {"user_id": _uid(user)},
        {"_id": 0, "user_id": 0}
    ).sort("created_at", -1).to_list(20)

    unread = await db.alerts.count_documents({
        "user_id": _uid(user),
        "read": False
    })

    return {"items": items, "unread": unread}


@api_router.post("/alerts/read-all")
async def read_all_alerts(user=Depends(current_user)):
    await db.alerts.update_many(
        {"user_id": _uid(user), "read": False},
        {"$set": {"read": True}}
    )

    return {"ok": True}


# DASHBOARD

@api_router.get("/dashboard")
async def dashboard(user=Depends(current_user)):
    uid = _uid(user)

    schedules = await db.schedules.find(
        {"user_id": uid},
        {"_id": 0, "user_id": 0}
    ).to_list(100)

    active = await db.irrigation.find_one(
        {
            "user_id": uid,
            "status": {"$in": ["running", "paused"]}
        },
        {"_id": 0, "user_id": 0}
    )

    arduino = await _arduino(uid) or {
        "address": "",
        "connected": False
    }

    arduino.pop("user_id", None)

    sensors = await _read_sensors(uid, arduino)
    economy = await _get_economy(uid)

    return {
        "schedules": schedules,
        "arduino": arduino,
        "sensors": sensors,
        "economy": economy,
        "irrigation": active
    }


# WEEKLY SUMMARY

WEEKDAYS = ["Seg", "Ter", "Qua", "Qui", "Sex", "Sáb", "Dom"]


@api_router.get("/summary/weekly")
async def weekly_summary(user=Depends(current_user)):
    uid = _uid(user)
    today = datetime.now(LOCAL_TZ).date()

    days = [
        today - timedelta(days=i)
        for i in range(6, -1, -1)
    ]

    runs = await db.irrigation.find(
        {
            "user_id": uid,
            "started_at": {"$gte": days[0].isoformat()}
        },
        {"_id": 0}
    ).to_list(2000)

    per_day = []

    for d in days:
        secs = sum(
            _elapsed(r)
            for r in runs
            if _local_date(r["started_at"]) == d
        )

        per_day.append({
            "date": d.isoformat(),
            "label": WEEKDAYS[d.weekday()],
            "minutes": round(secs / 60, 1),
            "liters": round(secs / 60 * LITERS_PER_MIN, 1)
        })

    schedules = await db.schedules.find(
        {"user_id": uid, "enabled": True},
        {"_id": 0}
    ).to_list(100)

    upcoming = []

    for offset in range(1, 8):
        d = today + timedelta(days=offset)

        for s in sorted(schedules, key=lambda x: x["time"]):
            if WEEKDAYS[d.weekday()] in s["days"]:
                upcoming.append({
                    "date": d.isoformat(),
                    "label": WEEKDAYS[d.weekday()],
                    "time": s["time"],
                    "duration": s["duration"]
                })

    planned = round(
        sum(u["duration"] for u in upcoming) * LITERS_PER_MIN,
        1
    )

    return {
        "is_sunday": today.weekday() == 6,
        "total_liters": round(
            sum(p["liters"] for p in per_day), 1
        ),
        "total_minutes": round(
            sum(p["minutes"] for p in per_day), 1
        ),
        "days": per_day,
        "upcoming": upcoming[:7],
        "planned_liters": planned
    }


# DAILY SUMMARY

@api_router.get("/summary")
async def daily_summary(user=Depends(current_user)):
    uid = _uid(user)
    local_today = datetime.now(LOCAL_TZ).date()
    today = local_today.isoformat()

    since = (
        local_today - timedelta(days=1)
    ).isoformat()

    runs = [
        r for r in await db.irrigation.find(
            {
                "user_id": uid,
                "started_at": {"$gte": since}
            },
            {"_id": 0}
        ).to_list(500)
        if _local_date(r["started_at"]) == local_today
    ]

    total_seconds = sum(_elapsed(r) for r in runs)
    liters = round(total_seconds / 60 * LITERS_PER_MIN, 1)

    schedules = await db.schedules.find(
        {"user_id": uid, "enabled": True},
        {"_id": 0, "user_id": 0}
    ).to_list(100)

    upcoming = sorted(
        schedules,
        key=lambda s: s["time"]
    )[:3]

    return {
        "date": today,
        "runs": len(runs),
        "minutes": round(total_seconds / 60, 1),
        "liters": liters,
        "upcoming": upcoming
    }


# IRRIGATION TIME CALCULATION

def _elapsed(doc):
    if not doc:
        return 0

    base = doc.get("elapsed", 0)

    if doc.get("status") == "running" and doc.get("resumed_at"):
        base += (
            datetime.now(timezone.utc)
            - datetime.fromisoformat(doc["resumed_at"])
        ).total_seconds()

    return base


# IRRIGATION

@api_router.post("/irrigation/start")
async def start_irrigation(
    action: IrrigationAction,
    user=Depends(current_user)
):
    uid = _uid(user)
    now = datetime.now(timezone.utc).isoformat()

    duration = action.duration
    economy_note = None

    economy = await _get_economy(uid)

    if economy["enabled"]:
        sensors = await _read_sensors(
            uid,
            await _arduino(uid)
        )

        if (
            sensors["available"]
            and sensors["humidity"] >= economy["threshold"] + 15
        ):
            return {
                "skipped": True,
                "message": (
                    f"Modo economia: solo com "
                    f"{sensors['humidity']}% de umidade, "
                    "rega dispensada."
                )
            }

        if (
            sensors["available"]
            and sensors["humidity"] >= economy["threshold"]
        ):
            duration = max(1, round(duration / 2))

            economy_note = (
                f"Modo economia: solo com "
                f"{sensors['humidity']}%, "
                f"rega reduzida para {duration} min."
            )

    await db.irrigation.update_many(
        {
            "user_id": uid,
            "status": {"$in": ["running", "paused"]}
        },
        {"$set": {"status": "finished"}}
    )

    item = {
        "id": str(uuid.uuid4()),
        "user_id": uid,
        "status": "running",
        "duration": duration,
        "started_at": now,
        "resumed_at": now,
        "elapsed": 0,
        "updated_at": now
    }

    await db.irrigation.insert_one(item)

    item.pop("_id", None)
    item.pop("user_id", None)

    item["valve"] = await _send_valve(
        uid,
        "on",
        duration
    )

    item["economy_note"] = economy_note

    return item


@api_router.post("/irrigation/{action}")
async def update_irrigation(
    action: str,
    user=Depends(current_user)
):
    uid = _uid(user)

    if action not in {"pause", "resume", "stop"}:
        raise HTTPException(400, "Ação inválida")

    current = await db.irrigation.find_one(
        {
            "user_id": uid,
            "status": {"$in": ["running", "paused"]}
        },
        {"_id": 0, "user_id": 0}
    )

    if not current:
        raise HTTPException(
            404,
            "Nenhuma irrigação ativa"
        )

    now_iso = datetime.now(timezone.utc).isoformat()

    status = {
        "pause": "paused",
        "resume": "running",
        "stop": "finished"
    }[action]

    update = {
        "status": status,
        "updated_at": now_iso
    }

    if action == "pause":
        update.update({
            "elapsed": _elapsed(current),
            "resumed_at": None
        })

    elif action == "resume":
        update["resumed_at"] = now_iso

    else:
        update["elapsed"] = _elapsed(current)

    await db.irrigation.update_one(
        {
            "id": current["id"],
            "user_id": uid
        },
        {"$set": update}
    )

    current.update(update)

    current["valve"] = await _send_valve(
        uid,
        "on" if action == "resume" else "off"
    )

    return current


# SCHEDULES

@api_router.get("/schedules", response_model=List[Schedule])
async def get_schedules(user=Depends(current_user)):
    return await db.schedules.find(
        {"user_id": _uid(user)},
        {"_id": 0, "user_id": 0}
    ).to_list(100)


@api_router.post("/schedules", response_model=Schedule)
async def create_schedule(
    input: ScheduleInput,
    user=Depends(current_user)
):
    item = Schedule(**input.model_dump())

    await db.schedules.insert_one({
        **item.model_dump(),
        "user_id": _uid(user)
    })

    return item


@api_router.put("/schedules/{schedule_id}", response_model=Schedule)
async def update_schedule(
    schedule_id: str,
    input: ScheduleInput,
    user=Depends(current_user)
):
    item = Schedule(
        id=schedule_id,
        **input.model_dump()
    )

    result = await db.schedules.replace_one(
        {
            "id": schedule_id,
            "user_id": _uid(user)
        },
        {
            **item.model_dump(),
            "user_id": _uid(user)
        }
    )

    if result.matched_count == 0:
        raise HTTPException(
            404,
            "Programação não encontrada"
        )

    return item


@api_router.delete("/schedules/{schedule_id}")
async def delete_schedule(
    schedule_id: str,
    user=Depends(current_user)
):
    await db.schedules.delete_one({
        "id": schedule_id,
        "user_id": _uid(user)
    })

    return {"ok": True}


# ARDUINO

@api_router.post("/arduino/test")
async def test_arduino(
    settings: ArduinoSettings,
    user=Depends(current_user)
):
    uid = _uid(user)

    address = settings.address.strip().rstrip("/")

    try:
        response = await asyncio.to_thread(
            requests.get,
            f"{address}/health",
            timeout=3
        )

        connected = response.ok

    except Exception:
        connected = False

    await db.settings.update_one(
        {
            "key": "arduino",
            "user_id": uid
        },
        {
            "$set": {
                "key": "arduino",
                "user_id": uid,
                "address": address,
                "connected": connected,
                "checked_at": datetime.now(timezone.utc).isoformat()
            }
        },
        upsert=True
    )

    return {
        "connected": connected,
        "address": address,
        "message": (
            "Arduino encontrado na rede local."
            if connected
            else "Não foi possível alcançar o Arduino."
        )
    }


# WEATHER

@api_router.get("/weather")
async def get_weather(
    latitude: float = -23.55,
    longitude: float = -46.63,
    user=Depends(current_user)
):
    try:
        url = "https://api.open-meteo.com/v1/forecast"

        params = {
            "latitude": latitude,
            "longitude": longitude,
            "current": (
                "temperature_2m,weather_code,"
                "relative_humidity_2m,rain"
            ),
            "hourly": "precipitation_probability",
            "forecast_days": 1,
            "timezone": "auto"
        }

        data = await asyncio.to_thread(
            lambda: requests.get(
                url,
                params=params,
                timeout=8
            ).json()
        )

        current = data["current"]

        hourly = data.get(
            "hourly", {}
        ).get(
            "precipitation_probability",
            [0]
        )

        next_window = max(hourly[:4]) if hourly else 0

        return {
            "available": True,
            "temperature": round(current["temperature_2m"]),
            "humidity": current["relative_humidity_2m"],
            "rain": current.get("rain", 0),
            "condition": (
                "Chuva"
                if current["weather_code"] >= 51
                else "Céu aberto"
            ),
            "next_rain_probability": next_window,
            "rain_alert": next_window >= 60
        }
    except Exception:
        import logging
        logging.exception("ERRO AO BUSCAR PREVISÃO DO TEMPO")
        return {"available": False, "message": "Previsão indisponível no momento."}


# GEMINI ASSISTANT

@api_router.post("/assistant")
async def assistant(
    input: AssistantInput,
    user=Depends(current_user)
):
    api_key = os.getenv("GEMINI_API_KEY")

    if not api_key:
        raise HTTPException(
            status_code=503,
            detail="Chave da IA não configurada no servidor."
        )

    system_instruction = """
    Você é a assistente oficial do AquaSense, um aplicativo de irrigação
    inteligente para pequenos produtores.

    Suas funções:
    - Orientar sobre irrigação e umidade do solo.
    - Explicar informações dos sensores.
    - Ajudar a economizar água.
    - Interpretar dados de clima e programação.
    - Orientar sobre o Arduino e o funcionamento do AquaSense.

    Utilize os dados fornecidos pelo aplicativo quando forem relevantes.
    Nunca invente leituras de sensores ou informações do sistema.
    Se algum dado estiver indisponível, informe isso claramente.

    Responda sempre em português brasileiro, de maneira natural,
    amigável, objetiva e fácil de entender.
    """

    context_data = json.dumps(
        input.context,
        ensure_ascii=False,
        default=str
    )

    prompt = f"""
    Dados atuais do AquaSense:
    {context_data}

    Pergunta do usuário:
    {input.message}
    """

    logging.info(
        f"Tamanho do contexto: {len(context_data)} caracteres"
    )

    logging.info(
        f"Tamanho do prompt: {len(prompt)} caracteres"
    )

    def generate_answer():
        with genai.Client(api_key=api_key) as client:
            response = client.models.generate_content(
                model="gemini-3.5-flash-lite",
                contents=prompt,
                config={
                    "system_instruction": system_instruction,
                    "temperature": 0.5,
                    "max_output_tokens": 800
                }
            )

            return response.text

    try:
        start_time = asyncio.get_running_loop().time()

        answer = await asyncio.to_thread(generate_answer)

        elapsed = (
            asyncio.get_running_loop().time() - start_time
        )

        logging.info(
            f"Gemini respondeu em {elapsed:.2f} segundos"
        )

        if not answer:
            raise HTTPException(
                status_code=502,
                detail="A IA não retornou uma resposta."
            )

        return PlainTextResponse(content=answer)

    except HTTPException:
        raise

    except Exception:
        logging.exception(
            "Erro na integração com Gemini"
        )

        raise HTTPException(
            status_code=502,
            detail="Não foi possível consultar a inteligência artificial."
        )




# AGENDADOR DE IRRIGAÇÃO AUTOMÁTICA

async def _schedule_worker():
    dias = ["Seg", "Ter", "Qua", "Qui", "Sex", "Sáb", "Dom"]

    while True:
        try:
            agora = datetime.now(LOCAL_TZ)
            dia_atual = dias[agora.weekday()]
            horario_atual = agora.strftime("%H:%M")
            data_atual = agora.strftime("%Y-%m-%d")

            schedules = await db.schedules.find({
                "enabled": True,
                "days": dia_atual,
                "time": horario_atual
            }).to_list(100)

            for schedule in schedules:
                uid = schedule["user_id"]
                run_id = f'{schedule["id"]}:{data_atual}'

                try:
                    await db.schedule_runs.insert_one({
                        "_id": run_id,
                        "schedule_id": schedule["id"],
                        "user_id": uid,
                        "executed_at": agora.isoformat()
                    })
                except Exception as e:
                    if e.__class__.__name__ == "DuplicateKeyError":
                        continue
                    raise

                await db.irrigation.update_many(
                    {
                        "user_id": uid,
                        "status": {"$in": ["running", "paused"]}
                    },
                    {"$set": {"status": "finished"}}
                )

                inicio = datetime.now(timezone.utc).isoformat()

                item = {
                    "id": str(uuid.uuid4()),
                    "user_id": uid,
                    "status": "running",
                    "duration": schedule.get("duration", 10),
                    "started_at": inicio,
                    "resumed_at": inicio,
                    "elapsed": 0,
                    "updated_at": inicio
                }

                await db.irrigation.insert_one(item)

                await _send_valve(
                    uid,
                    "on",
                    item["duration"]
                )

                logging.info(
                    f"Irrigação agendada iniciada: {schedule['id']}"
                )

        except Exception:
            logging.exception("Erro no agendador de irrigação")

        await asyncio.sleep(10)


@app.on_event("startup")
async def start_schedule_worker():
    asyncio.create_task(_schedule_worker())


# REGISTER ROUTERS
# Estas linhas precisam ficar no final do arquivo.

app.include_router(auth_router)
app.include_router(api_router)
