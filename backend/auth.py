import os
import secrets
from datetime import datetime, timezone, timedelta

import bcrypt
import jwt
from bson import ObjectId
from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, EmailStr, Field

JWT_ALGORITHM = "HS256"
MAX_ATTEMPTS = 5
LOCKOUT_MINUTES = 15


class RegisterInput(BaseModel):
    name: str = Field(min_length=2, max_length=60)
    email: EmailStr
    password: str = Field(min_length=6, max_length=128)


class LoginInput(BaseModel):
    email: EmailStr
    password: str


class ForgotInput(BaseModel):
    email: EmailStr


class ResetInput(BaseModel):
    token: str
    password: str = Field(min_length=6, max_length=128)


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def verify_password(plain: str, hashed: str) -> bool:
    return bcrypt.checkpw(plain.encode("utf-8"), hashed.encode("utf-8"))


def _secret() -> str:
    return os.environ["JWT_SECRET"]


def create_access_token(user_id: str, email: str) -> str:
    payload = {"sub": user_id, "email": email, "exp": datetime.now(timezone.utc) + timedelta(minutes=15), "type": "access"}
    return jwt.encode(payload, _secret(), algorithm=JWT_ALGORITHM)


def create_refresh_token(user_id: str) -> str:
    payload = {"sub": user_id, "exp": datetime.now(timezone.utc) + timedelta(days=7), "type": "refresh"}
    return jwt.encode(payload, _secret(), algorithm=JWT_ALGORITHM)


def _set_cookies(response: Response, user_id: str, email: str):
    response.set_cookie("access_token", create_access_token(user_id, email), httponly=True, secure=True, samesite="none", max_age=900, path="/")
    response.set_cookie("refresh_token", create_refresh_token(user_id), httponly=True, secure=True, samesite="none", max_age=604800, path="/")


def public_user(user: dict) -> dict:
    return {"id": str(user["_id"]), "email": user["email"], "name": user.get("name", ""), "role": user.get("role", "user")}


def build_auth(db):
    router = APIRouter(prefix="/api/auth")

    async def current_user(request: Request) -> dict:
        token = request.cookies.get("access_token")
        if not token:
            header = request.headers.get("Authorization", "")
            if header.startswith("Bearer "):
                token = header[7:]
        if not token:
            raise HTTPException(401, "Não autenticado")
        try:
            payload = jwt.decode(token, _secret(), algorithms=[JWT_ALGORITHM])
        except jwt.ExpiredSignatureError:
            raise HTTPException(401, "Sessão expirada")
        except jwt.InvalidTokenError:
            raise HTTPException(401, "Token inválido")
        if payload.get("type") != "access":
            raise HTTPException(401, "Token inválido")
        user = await db.users.find_one({"_id": ObjectId(payload["sub"])})
        if not user:
            raise HTTPException(401, "Usuário não encontrado")
        user["_id"] = str(user["_id"])
        user.pop("password_hash", None)
        return user

    async def _new_user(email: str, password: str, name: str, role: str = "user"):
        doc = {"email": email, "password_hash": hash_password(password), "name": name, "role": role, "device_token": secrets.token_urlsafe(24), "created_at": datetime.now(timezone.utc).isoformat()}
        result = await db.users.insert_one(doc)
        doc["_id"] = result.inserted_id
        return doc

    @router.post("/register")
    async def register(body: RegisterInput, response: Response):
        email = body.email.lower()
        if await db.users.find_one({"email": email}):
            raise HTTPException(400, "Este email já está cadastrado")
        user = await _new_user(email, body.password, body.name.strip())
        _set_cookies(response, str(user["_id"]), email)
        return public_user(user)

    @router.post("/login")
    async def login(body: LoginInput, request: Request, response: Response):
        email = body.email.lower()
        identifier = f"login:{email}"
        attempt = await db.login_attempts.find_one({"identifier": identifier})
        now = datetime.now(timezone.utc)
        if attempt and attempt.get("locked_until") and datetime.fromisoformat(attempt["locked_until"]) > now:
            raise HTTPException(429, "Muitas tentativas. Tente novamente em 15 minutos.")
        user = await db.users.find_one({"email": email})
        if not user or not verify_password(body.password, user["password_hash"]):
            count = (attempt or {}).get("count", 0) + 1
            update = {"identifier": identifier, "count": count}
            if count >= MAX_ATTEMPTS:
                update.update({"count": 0, "locked_until": (now + timedelta(minutes=LOCKOUT_MINUTES)).isoformat()})
            await db.login_attempts.update_one({"identifier": identifier}, {"$set": update}, upsert=True)
            raise HTTPException(401, "Email ou senha incorretos")
        await db.login_attempts.delete_many({"identifier": identifier})
        _set_cookies(response, str(user["_id"]), email)
        return public_user(user)

    @router.post("/logout")
    async def logout(response: Response):
        response.delete_cookie("access_token", path="/", secure=True, samesite="none")
        response.delete_cookie("refresh_token", path="/", secure=True, samesite="none")
        return {"ok": True}

    @router.get("/me")
    async def me(request: Request):
        user = await current_user(request)
        return {"id": user["_id"], "email": user["email"], "name": user.get("name", ""), "role": user.get("role", "user")}

    @router.post("/refresh")
    async def refresh(request: Request, response: Response):
        token = request.cookies.get("refresh_token")
        if not token:
            raise HTTPException(401, "Sessão expirada")
        try:
            payload = jwt.decode(token, _secret(), algorithms=[JWT_ALGORITHM])
        except jwt.InvalidTokenError:
            raise HTTPException(401, "Sessão expirada")
        if payload.get("type") != "refresh":
            raise HTTPException(401, "Token inválido")
        user = await db.users.find_one({"_id": ObjectId(payload["sub"])})
        if not user:
            raise HTTPException(401, "Usuário não encontrado")
        response.set_cookie("access_token", create_access_token(str(user["_id"]), user["email"]), httponly=True, secure=True, samesite="none", max_age=900, path="/")
        return public_user(user)

    @router.post("/forgot-password")
    async def forgot_password(body: ForgotInput):
        user = await db.users.find_one({"email": body.email.lower()})
        if user:
            token = secrets.token_urlsafe(32)
            await db.password_reset_tokens.insert_one({"token": token, "user_id": str(user["_id"]), "used": False, "expires_at": datetime.now(timezone.utc) + timedelta(hours=1)})
            print(f"[AquaSense] Link de redefinição: {os.environ.get('FRONTEND_URL', '')}/reset-password?token={token}")
        return {"ok": True}

    @router.post("/reset-password")
    async def reset_password(body: ResetInput):
        doc = await db.password_reset_tokens.find_one({"token": body.token, "used": False})
        if not doc:
            raise HTTPException(400, "Link inválido ou já utilizado")
        expires = doc["expires_at"] if doc["expires_at"].tzinfo else doc["expires_at"].replace(tzinfo=timezone.utc)
        if expires < datetime.now(timezone.utc):
            raise HTTPException(400, "Link expirado")
        await db.users.update_one({"_id": ObjectId(doc["user_id"])}, {"$set": {"password_hash": hash_password(body.password)}})
        await db.password_reset_tokens.update_one({"_id": doc["_id"]}, {"$set": {"used": True}})
        return {"ok": True}

    async def setup():
        await db.users.create_index("email", unique=True)
        await db.users.create_index("device_token")
        await db.password_reset_tokens.create_index("expires_at", expireAfterSeconds=0)
        await db.login_attempts.create_index("identifier")
        email, password = os.environ["ADMIN_EMAIL"].lower(), os.environ["ADMIN_PASSWORD"]
        existing = await db.users.find_one({"email": email})
        if existing is None:
            await _new_user(email, password, "Administrador", "admin")
        elif not verify_password(password, existing["password_hash"]):
            await db.users.update_one({"email": email}, {"$set": {"password_hash": hash_password(password)}})

    return router, current_user, setup
