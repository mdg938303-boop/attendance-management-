"""Phase 3: tenant-scoped attendance and device registry.

The push endpoint is a generic authenticated event receiver, not a claim of
full ZKTeco firmware/protocol compatibility. Model-specific ADMS adapters are
added after testing against the exact terminal model and firmware.
"""
import hashlib
import json
import secrets
from datetime import date, datetime, timezone
from fastapi import APIRouter, Body, Depends, Header, HTTPException, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy import Boolean, Date, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, Session

from app.main import Base, app, get_db, current_user, User
from app.phase2 import Student, Staff, Campus

router = APIRouter()
templates = Jinja2Templates(directory="app/templates")


class AttendanceDevice(Base):
    __tablename__ = "attendance_devices"
    __table_args__ = (UniqueConstraint("institution_id", "serial_number", name="uq_device_institution_serial"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    institution_id: Mapped[int] = mapped_column(ForeignKey("institutions.id"), index=True)
    campus_id: Mapped[int | None] = mapped_column(ForeignKey("campuses.id"), nullable=True, index=True)
    name: Mapped[str] = mapped_column(String(140))
    serial_number: Mapped[str] = mapped_column(String(100))
    brand: Mapped[str] = mapped_column(String(60), default="ZKTeco")
    model: Mapped[str] = mapped_column(String(100), default="")
    secret_hash: Mapped[str] = mapped_column(String(64))
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc))


class AttendanceRecord(Base):
    __tablename__ = "attendance_records"
    __table_args__ = (UniqueConstraint("institution_id", "person_type", "person_id", "attendance_date", name="uq_attendance_person_day"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    institution_id: Mapped[int] = mapped_column(ForeignKey("institutions.id"), index=True)
    campus_id: Mapped[int | None] = mapped_column(ForeignKey("campuses.id"), nullable=True, index=True)
    person_type: Mapped[str] = mapped_column(String(12))
    person_id: Mapped[int] = mapped_column(Integer, index=True)
    attendance_date: Mapped[date] = mapped_column(Date, index=True)
    status: Mapped[str] = mapped_column(String(12), default="present")
    check_in: Mapped[str] = mapped_column(String(8), default="")
    source: Mapped[str] = mapped_column(String(20), default="manual")
    note: Mapped[str] = mapped_column(String(250), default="")
    created_by: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc))


class DeviceEvent(Base):
    __tablename__ = "device_events"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    institution_id: Mapped[int] = mapped_column(ForeignKey("institutions.id"), index=True)
    device_id: Mapped[int] = mapped_column(ForeignKey("attendance_devices.id"), index=True)
    device_pin: Mapped[str] = mapped_column(String(80), default="")
    event_time: Mapped[str] = mapped_column(String(40), default="")
    event_type: Mapped[str] = mapped_column(String(40), default="")
    payload_json: Mapped[str] = mapped_column(Text, default="{}")
    processed: Mapped[bool] = mapped_column(Boolean, default=False)
    received_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc))


Base.metadata.create_all(bind=__import__("app.main", fromlist=["engine"]).engine)


def institution_admin(user: User = Depends(current_user)) -> User:
    if user.role != "institution_admin" or not user.institution_id:
        raise HTTPException(status_code=403, detail="Institution admin access required")
    return user


def tenant_person(db: Session, institution_id: int, person_type: str, person_id: int):
    model = Student if person_type == "student" else Staff
    person = db.query(model).filter(model.id == person_id, model.institution_id == institution_id, model.active.is_(True)).first()
    if not person:
        raise HTTPException(status_code=404, detail="Active person not found in this institution")
    return person


@router.get("/attendance", response_class=HTMLResponse)
def attendance_page(request: Request, user: User = Depends(institution_admin)):
    return templates.TemplateResponse("attendance.html", {"request": request, "user": user})


@router.get("/devices", response_class=HTMLResponse)
def devices_page(request: Request, user: User = Depends(institution_admin)):
    return templates.TemplateResponse("devices.html", {"request": request, "user": user})


@router.get("/api/v1/attendance")
def list_attendance(attendance_date: date | None = None, user: User = Depends(institution_admin), db: Session = Depends(get_db)):
    attendance_date = attendance_date or date.today()
    rows = db.query(AttendanceRecord).filter(
        AttendanceRecord.institution_id == user.institution_id,
        AttendanceRecord.attendance_date == attendance_date
    ).order_by(AttendanceRecord.id.desc()).limit(1000).all()
    result = []
    for row in rows:
        model = Student if row.person_type == "student" else Staff
        person = db.query(model).filter(model.id == row.person_id, model.institution_id == user.institution_id).first()
        result.append({"id": row.id, "person_type": row.person_type, "person_id": row.person_id,
            "person_name": person.full_name if person else "Inactive / unavailable",
            "attendance_date": row.attendance_date.isoformat(), "status": row.status,
            "check_in": row.check_in, "source": row.source, "note": row.note})
    return result


@router.post("/api/v1/attendance", status_code=201)
def create_attendance(payload: dict = Body(...), user: User = Depends(institution_admin), db: Session = Depends(get_db)):
    person_type = str(payload.get("person_type", "")).strip().lower()
    if person_type not in ("student", "staff"):
        raise HTTPException(status_code=422, detail="person_type must be student or staff")
    try:
        person_id = int(payload.get("person_id"))
    except (TypeError, ValueError):
        raise HTTPException(status_code=422, detail="Valid person_id is required")
    person = tenant_person(db, user.institution_id, person_type, person_id)
    try:
        attendance_date = date.fromisoformat(str(payload.get("attendance_date") or date.today().isoformat()))
    except ValueError:
        raise HTTPException(status_code=422, detail="attendance_date must be YYYY-MM-DD")
    status = str(payload.get("status", "present")).lower()
    if status not in ("present", "late", "absent"):
        raise HTTPException(status_code=422, detail="status must be present, late or absent")
    check_in = str(payload.get("check_in", "") or "").strip()
    if check_in and (len(check_in) != 5 or check_in[2] != ":" or not check_in.replace(":", "").isdigit()):
        raise HTTPException(status_code=422, detail="check_in must use HH:MM")
    campus_id = getattr(person, "campus_id", None)
    row = AttendanceRecord(institution_id=user.institution_id, campus_id=campus_id,
        person_type=person_type, person_id=person_id, attendance_date=attendance_date,
        status=status, check_in=check_in, source="manual",
        note=str(payload.get("note", "") or "").strip()[:250], created_by=user.id)
    db.add(row)
    try:
        db.commit()
    except Exception:
        db.rollback()
        raise HTTPException(status_code=409, detail="Attendance already exists for this person and date")
    db.refresh(row)
    return {"id": row.id, "person_name": person.full_name, "status": row.status, "message": "Attendance saved"}


@router.get("/api/v1/attendance/summary")
def attendance_summary(attendance_date: date | None = None, user: User = Depends(institution_admin), db: Session = Depends(get_db)):
    attendance_date = attendance_date or date.today()
    rows = db.query(AttendanceRecord).filter(AttendanceRecord.institution_id == user.institution_id,
        AttendanceRecord.attendance_date == attendance_date).all()
    return {"date": attendance_date.isoformat(), "total_marked": len(rows),
        "present": sum(x.status == "present" for x in rows),
        "late": sum(x.status == "late" for x in rows),
        "absent": sum(x.status == "absent" for x in rows)}


@router.get("/api/v1/devices")
def list_devices(user: User = Depends(institution_admin), db: Session = Depends(get_db)):
    rows = db.query(AttendanceDevice).filter(AttendanceDevice.institution_id == user.institution_id).order_by(AttendanceDevice.id.desc()).all()
    return [{"id": x.id, "name": x.name, "serial_number": x.serial_number, "brand": x.brand,
        "model": x.model, "campus_id": x.campus_id, "active": x.active,
        "last_seen_at": x.last_seen_at.isoformat() if x.last_seen_at else None} for x in rows]


@router.post("/api/v1/devices", status_code=201)
def create_device(payload: dict = Body(...), user: User = Depends(institution_admin), db: Session = Depends(get_db)):
    name = str(payload.get("name", "")).strip()
    serial = str(payload.get("serial_number", "")).strip()
    brand = str(payload.get("brand", "ZKTeco")).strip()[:60]
    model = str(payload.get("model", "")).strip()[:100]
    if not name or len(name) > 140 or not serial or len(serial) > 100:
        raise HTTPException(status_code=422, detail="Device name and serial number are required (within length limits)")
    campus_id = payload.get("campus_id")
    if campus_id not in (None, ""):
        try: campus_id = int(campus_id)
        except (TypeError, ValueError): raise HTTPException(status_code=422, detail="Invalid campus_id")
        campus = db.query(Campus).filter(Campus.id == campus_id, Campus.institution_id == user.institution_id).first()
        if not campus: raise HTTPException(status_code=422, detail="Campus does not belong to this institution")
    else:
        campus_id = None
    token = secrets.token_urlsafe(32)
    row = AttendanceDevice(institution_id=user.institution_id, campus_id=campus_id,
        name=name, serial_number=serial, brand=brand, model=model,
        secret_hash=hashlib.sha256(token.encode()).hexdigest())
    db.add(row)
    try: db.commit()
    except Exception:
        db.rollback()
        raise HTTPException(status_code=409, detail="Device serial number already registered")
    db.refresh(row)
    return {"id": row.id, "name": row.name, "serial_number": row.serial_number,
        "device_key": token, "warning": "Copy this key now. It is shown only once."}


@router.post("/api/v1/devices/{device_id}/rotate-key")
def rotate_device_key(device_id: int, user: User = Depends(institution_admin), db: Session = Depends(get_db)):
    row = db.query(AttendanceDevice).filter(AttendanceDevice.id == device_id,
        AttendanceDevice.institution_id == user.institution_id).first()
    if not row: raise HTTPException(status_code=404, detail="Device not found")
    token = secrets.token_urlsafe(32)
    row.secret_hash = hashlib.sha256(token.encode()).hexdigest()
    db.commit()
    return {"device_key": token, "warning": "Old key is now invalid. Copy this key now."}


@router.post("/api/v1/devices/push/{serial_number}")
def receive_device_events(serial_number: str, payload: dict = Body(...),
    x_device_key: str = Header(default="", alias="X-Device-Key"), db: Session = Depends(get_db)):
    candidates = db.query(AttendanceDevice).filter(AttendanceDevice.serial_number == serial_number,
        AttendanceDevice.active.is_(True)).all()
    if not candidates or not x_device_key:
        raise HTTPException(status_code=401, detail="Device authentication failed")
    supplied_hash = hashlib.sha256(x_device_key.encode()).hexdigest()
    device = next((item for item in candidates if secrets.compare_digest(item.secret_hash, supplied_hash)), None)
    if not device:
        raise HTTPException(status_code=401, detail="Device authentication failed")
    events = payload.get("events")
    if not isinstance(events, list) or not events or len(events) > 100:
        raise HTTPException(status_code=422, detail="events must be a list containing 1 to 100 items")
    for event in events:
        if not isinstance(event, dict):
            raise HTTPException(status_code=422, detail="Each event must be an object")
        pin = str(event.get("pin", ""))[:80]
        event_time = str(event.get("timestamp", ""))[:40]
        event_type = str(event.get("event_type", ""))[:40]
        db.add(DeviceEvent(institution_id=device.institution_id, device_id=device.id,
            device_pin=pin, event_time=event_time, event_type=event_type,
            payload_json=json.dumps({"pin": pin, "timestamp": event_time, "event_type": event_type})))
    device.last_seen_at = datetime.now(timezone.utc)
    db.commit()
    return {"accepted": len(events), "processed": 0,
        "message": "Events received safely; person mapping and model-specific ADMS parsing are not enabled yet."}


@router.get("/api/v1/device-events")
def list_device_events(user: User = Depends(institution_admin), db: Session = Depends(get_db)):
    rows = db.query(DeviceEvent).filter(DeviceEvent.institution_id == user.institution_id).order_by(DeviceEvent.id.desc()).limit(200).all()
    return [{"id": x.id, "device_id": x.device_id, "pin": x.device_pin,
        "timestamp": x.event_time, "event_type": x.event_type, "processed": x.processed,
        "received_at": x.received_at.isoformat()} for x in rows]


app.include_router(router)
