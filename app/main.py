import os
from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import FastAPI, Request, Form, Depends, HTTPException
from fastapi.responses import HTMLResponse, RedirectResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from sqlalchemy import create_engine, String, Boolean, DateTime, ForeignKey, Integer, Text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker, Session, relationship
from passlib.context import CryptContext
from jose import jwt, JWTError

DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./educloud.db")
if DATABASE_URL.startswith("postgres://"):
    DATABASE_URL = DATABASE_URL.replace("postgres://", "postgresql+psycopg://", 1)
engine_args = {"pool_pre_ping": True}
if DATABASE_URL.startswith("postgresql://"):
    DATABASE_URL = DATABASE_URL.replace("postgresql://", "postgresql+psycopg://", 1)

if DATABASE_URL.startswith("sqlite"):
    engine_args["connect_args"] = {"check_same_thread": False}
engine = create_engine(DATABASE_URL, **engine_args)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)

SECRET_KEY = os.getenv("SECRET_KEY", "CHANGE-ME-BEFORE-DEPLOYMENT")
ALGORITHM = "HS256"
TOKEN_HOURS = 12
pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")

class Base(DeclarativeBase):
    pass

class Institution(Base):
    __tablename__ = "institutions"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(180))
    slug: Mapped[str] = mapped_column(String(100), unique=True, index=True)
    institution_type: Mapped[str] = mapped_column(String(40), default="madrasa")
    email: Mapped[str] = mapped_column(String(180), unique=True, index=True)
    phone: Mapped[str] = mapped_column(String(40), default="")
    address: Mapped[str] = mapped_column(String(300), default="")
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc))
    users = relationship("User", back_populates="institution")

class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    institution_id: Mapped[Optional[int]] = mapped_column(ForeignKey("institutions.id"), nullable=True, index=True)
    name: Mapped[str] = mapped_column(String(140))
    email: Mapped[str] = mapped_column(String(180), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(30), default="institution_admin")
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc))
    institution = relationship("Institution", back_populates="users")

class AuditLog(Base):
    __tablename__ = "audit_logs"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    institution_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    action: Mapped[str] = mapped_column(String(100))
    details: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc))

Base.metadata.create_all(bind=engine)

app = FastAPI(title="Universal EduCloud", version="0.1.0", description="Phase 1 foundation")
app.mount("/static", StaticFiles(directory="app/static"), name="static")
templates = Jinja2Templates(directory="app/templates")

def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

def hash_password(password: str) -> str:
    return pwd_context.hash(password)

def verify_password(password: str, hashed: str) -> bool:
    return pwd_context.verify(password, hashed)

def make_token(user: User) -> str:
    payload = {"sub": str(user.id), "role": user.role, "exp": datetime.now(timezone.utc) + timedelta(hours=TOKEN_HOURS)}
    return jwt.encode(payload, SECRET_KEY, algorithm=ALGORITHM)

def current_user(request: Request, db: Session = Depends(get_db)) -> User:
    token = request.cookies.get("educloud_session")
    if not token:
        raise HTTPException(status_code=401, detail="Login required")
    try:
        data = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        user = db.get(User, int(data["sub"]))
    except (JWTError, ValueError, KeyError):
        raise HTTPException(status_code=401, detail="Invalid session")
    if not user or not user.active:
        raise HTTPException(status_code=401, detail="Account unavailable")
    return user

def page_user(request: Request, db: Session):
    token = request.cookies.get("educloud_session")
    if not token:
        return None
    try:
        data = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        user = db.get(User, int(data["sub"]))
        return user if user and user.active else None
    except Exception:
        return None

def slugify(value: str) -> str:
    import re, secrets
    base = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")[:75] or "institution"
    return f"{base}-{secrets.token_hex(2)}"

def audit(db, user, action, details=""):
    db.add(AuditLog(user_id=user.id if user else None,
                    institution_id=user.institution_id if user else None,
                    action=action, details=details))
    db.commit()

@app.on_event("startup")
def create_super_admin():
    email = os.getenv("SUPERADMIN_EMAIL", "").strip().lower()
    password = os.getenv("SUPERADMIN_PASSWORD", "")
    if not email or not password:
        return
    db = SessionLocal()
    try:
        existing = db.query(User).filter(User.email == email).first()
        if not existing:
            db.add(User(name="Platform Owner", email=email, password_hash=hash_password(password),
                        role="super_admin", institution_id=None))
            db.commit()
    finally:
        db.close()

@app.get("/", response_class=HTMLResponse)
def home(request: Request, db: Session = Depends(get_db)):
    user = page_user(request, db)
    if user:
        return RedirectResponse("/dashboard", status_code=303)
    return templates.TemplateResponse("index.html", {"request": request})

@app.get("/register", response_class=HTMLResponse)
def register_page(request: Request):
    return templates.TemplateResponse("register.html", {"request": request, "error": None})

@app.post("/register", response_class=HTMLResponse)
def register(request: Request, institution_name: str = Form(...), institution_type: str = Form(...),
             name: str = Form(...), email: str = Form(...), phone: str = Form(""),
             password: str = Form(...), db: Session = Depends(get_db)):
    email = email.strip().lower()
    if len(password) < 10:
        return templates.TemplateResponse("register.html", {"request": request, "error": "পাসওয়ার্ড কমপক্ষে ১০ অক্ষরের হতে হবে।"})
    if db.query(User).filter(User.email == email).first() or db.query(Institution).filter(Institution.email == email).first():
        return templates.TemplateResponse("register.html", {"request": request, "error": "এই ইমেইল আগে ব্যবহার করা হয়েছে।"})
    inst = Institution(name=institution_name.strip(), slug=slugify(institution_name),
                       institution_type=institution_type, email=email, phone=phone.strip())
    db.add(inst)
    db.flush()
    user = User(institution_id=inst.id, name=name.strip(), email=email,
                password_hash=hash_password(password), role="institution_admin")
    db.add(user)
    db.commit()
    response = RedirectResponse("/dashboard", status_code=303)
    response.set_cookie("educloud_session", make_token(user), httponly=True, secure=bool(os.getenv("RENDER_EXTERNAL_HOSTNAME")),
                        samesite="lax", max_age=TOKEN_HOURS*3600)
    return response

@app.get("/login", response_class=HTMLResponse)
def login_page(request: Request):
    return templates.TemplateResponse("login.html", {"request": request, "error": None})

@app.post("/login", response_class=HTMLResponse)
def login(request: Request, email: str = Form(...), password: str = Form(...), db: Session = Depends(get_db)):
    user = db.query(User).filter(User.email == email.strip().lower()).first()
    if not user or not user.active or not verify_password(password, user.password_hash):
        return templates.TemplateResponse("login.html", {"request": request, "error": "ইমেইল অথবা পাসওয়ার্ড সঠিক নয়।"})
    response = RedirectResponse("/dashboard", status_code=303)
    response.set_cookie("educloud_session", make_token(user), httponly=True, secure=bool(os.getenv("RENDER_EXTERNAL_HOSTNAME")),
                        samesite="lax", max_age=TOKEN_HOURS*3600)
    audit(db, user, "login", "Successful login")
    return response

@app.post("/logout")
def logout():
    response = RedirectResponse("/", status_code=303)
    response.delete_cookie("educloud_session")
    return response

@app.get("/dashboard", response_class=HTMLResponse)
def dashboard(request: Request, db: Session = Depends(get_db)):
    user = page_user(request, db)
    if not user:
        return RedirectResponse("/login", status_code=303)
    if user.role == "super_admin":
        institutions = db.query(Institution).count()
        users = db.query(User).count()
        return templates.TemplateResponse("super_admin.html", {"request": request, "user": user,
            "institutions": institutions, "users": users})
    institution = db.get(Institution, user.institution_id)
    member_count = db.query(User).filter(User.institution_id == user.institution_id).count()
    return templates.TemplateResponse("institution.html", {"request": request, "user": user,
        "institution": institution, "member_count": member_count})

@app.get("/api/v1/me")
def me(user: User = Depends(current_user), db: Session = Depends(get_db)):
    return {"id": user.id, "name": user.name, "email": user.email, "role": user.role,
            "institution_id": user.institution_id}

@app.get("/api/v1/institutions")
def list_institutions(user: User = Depends(current_user), db: Session = Depends(get_db)):
    if user.role != "super_admin":
        raise HTTPException(status_code=403, detail="Super admin only")
    rows = db.query(Institution).order_by(Institution.created_at.desc()).all()
    return [{"id": x.id, "name": x.name, "slug": x.slug, "type": x.institution_type,
             "email": x.email, "active": x.active} for x in rows]

@app.get("/health")
def health():
    return {"status": "ok", "service": "universal-educloud"}

@app.get("/api/v1/audit-logs")
def audit_logs(user: User = Depends(current_user), db: Session = Depends(get_db)):
    q = db.query(AuditLog)
    if user.role != "super_admin":
        q = q.filter(AuditLog.institution_id == user.institution_id)
    rows = q.order_by(AuditLog.created_at.desc()).limit(100).all()
    return [{"action": x.action, "details": x.details, "created_at": x.created_at.isoformat()} for x in rows]

# Phase 2 module is loaded after the Phase 1 routes and database models.
from app import phase2  # noqa: E402,F401
from app import phase3  # noqa: E402,F401
from app import phase4  # noqa: E402,F401
