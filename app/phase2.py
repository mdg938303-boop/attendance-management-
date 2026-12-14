"""Phase 2: institution-scoped campus, student and staff management APIs."""
from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException, Request, Body
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy import String, Integer, Boolean, DateTime, ForeignKey, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, Session
from app.main import Base, app, get_db, current_user, User, Institution

router = APIRouter()
templates = Jinja2Templates(directory="app/templates")

class Campus(Base):
    __tablename__ = "campuses"
    __table_args__ = (UniqueConstraint("institution_id", "code", name="uq_campus_institution_code"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    institution_id: Mapped[int] = mapped_column(ForeignKey("institutions.id"), index=True)
    name: Mapped[str] = mapped_column(String(160))
    code: Mapped[str] = mapped_column(String(40))
    address: Mapped[str] = mapped_column(String(300), default="")
    phone: Mapped[str] = mapped_column(String(40), default="")
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc))

class Student(Base):
    __tablename__ = "students"
    __table_args__ = (UniqueConstraint("institution_id", "admission_no", name="uq_student_admission"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    institution_id: Mapped[int] = mapped_column(ForeignKey("institutions.id"), index=True)
    campus_id: Mapped[int | None] = mapped_column(ForeignKey("campuses.id"), nullable=True, index=True)
    admission_no: Mapped[str] = mapped_column(String(60))
    full_name: Mapped[str] = mapped_column(String(160))
    guardian_name: Mapped[str] = mapped_column(String(160), default="")
    guardian_phone: Mapped[str] = mapped_column(String(40), default="")
    class_name: Mapped[str] = mapped_column(String(80), default="")
    section: Mapped[str] = mapped_column(String(80), default="")
    roll_no: Mapped[str] = mapped_column(String(40), default="")
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc))

class Staff(Base):
    __tablename__ = "staff"
    __table_args__ = (UniqueConstraint("institution_id", "employee_id", name="uq_staff_employee"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    institution_id: Mapped[int] = mapped_column(ForeignKey("institutions.id"), index=True)
    campus_id: Mapped[int | None] = mapped_column(ForeignKey("campuses.id"), nullable=True, index=True)
    employee_id: Mapped[str] = mapped_column(String(60))
    full_name: Mapped[str] = mapped_column(String(160))
    designation: Mapped[str] = mapped_column(String(100), default="")
    phone: Mapped[str] = mapped_column(String(40), default="")
    email: Mapped[str] = mapped_column(String(180), default="")
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc))

Base.metadata.create_all(bind=__import__("app.main", fromlist=["engine"]).engine)

def institution_admin(user: User = Depends(current_user)) -> User:
    if user.role != "institution_admin" or not user.institution_id:
        raise HTTPException(status_code=403, detail="Institution admin access required")
    return user

def clean(payload: dict, field: str, max_len: int, required: bool = False) -> str:
    value = str(payload.get(field, "") or "").strip()
    if required and not value:
        raise HTTPException(status_code=422, detail=f"{field} is required")
    if len(value) > max_len:
        raise HTTPException(status_code=422, detail=f"{field} is too long")
    return value

def check_campus(db: Session, institution_id: int, campus_id):
    if campus_id in (None, "", 0, "0"):
        return None
    try:
        campus_id = int(campus_id)
    except (TypeError, ValueError):
        raise HTTPException(status_code=422, detail="Invalid campus_id")
    campus = db.query(Campus).filter(Campus.id == campus_id, Campus.institution_id == institution_id).first()
    if not campus:
        raise HTTPException(status_code=422, detail="Campus does not belong to this institution")
    return campus.id

@router.get("/campuses", response_class=HTMLResponse)
def campuses_page(request: Request, user: User = Depends(institution_admin)):
    return templates.TemplateResponse("management.html", {"request": request, "user": user, "entity": "campuses", "heading": "Campus Management", "subheading": "ক্যাম্পাস তৈরি ও পরিচালনা করুন"})

@router.get("/students", response_class=HTMLResponse)
def students_page(request: Request, user: User = Depends(institution_admin)):
    return templates.TemplateResponse("management.html", {"request": request, "user": user, "entity": "students", "heading": "Student Management", "subheading": "শিক্ষার্থী ভর্তি ও তথ্য পরিচালনা করুন"})

@router.get("/staff", response_class=HTMLResponse)
def staff_page(request: Request, user: User = Depends(institution_admin)):
    return templates.TemplateResponse("management.html", {"request": request, "user": user, "entity": "staff", "heading": "Staff Management", "subheading": "শিক্ষক ও কর্মচারীর তথ্য পরিচালনা করুন"})

@router.get("/api/v1/campuses")
def list_campuses(user: User = Depends(institution_admin), db: Session = Depends(get_db)):
    rows = db.query(Campus).filter(Campus.institution_id == user.institution_id).order_by(Campus.id.desc()).all()
    return [{"id": x.id, "name": x.name, "code": x.code, "address": x.address, "phone": x.phone, "active": x.active} for x in rows]

@router.post("/api/v1/campuses", status_code=201)
def create_campus(payload: dict = Body(...), user: User = Depends(institution_admin), db: Session = Depends(get_db)):
    row = Campus(institution_id=user.institution_id, name=clean(payload, "name", 160, True),
                 code=clean(payload, "code", 40, True).upper(), address=clean(payload, "address", 300),
                 phone=clean(payload, "phone", 40))
    db.add(row)
    try:
        db.commit()
    except Exception:
        db.rollback()
        raise HTTPException(status_code=409, detail="Campus code already exists or data conflicts")
    db.refresh(row)
    return {"id": row.id, "name": row.name, "code": row.code}

@router.patch("/api/v1/campuses/{campus_id}")
def update_campus(campus_id: int, payload: dict = Body(...), user: User = Depends(institution_admin), db: Session = Depends(get_db)):
    row = db.query(Campus).filter(Campus.id == campus_id, Campus.institution_id == user.institution_id).first()
    if not row: raise HTTPException(status_code=404, detail="Campus not found")
    for field, limit in (("name",160),("code",40),("address",300),("phone",40)):
        if field in payload:
            value = clean(payload, field, limit, field in ("name","code"))
            setattr(row, field, value.upper() if field == "code" else value)
    if "active" in payload: row.active = bool(payload["active"])
    try: db.commit()
    except Exception:
        db.rollback()
        raise HTTPException(status_code=409, detail="Campus code already exists")
    return {"success": True}

@router.delete("/api/v1/campuses/{campus_id}")
def delete_campus(campus_id: int, user: User = Depends(institution_admin), db: Session = Depends(get_db)):
    row = db.query(Campus).filter(Campus.id == campus_id, Campus.institution_id == user.institution_id).first()
    if not row: raise HTTPException(status_code=404, detail="Campus not found")
    if db.query(Student).filter(Student.campus_id == campus_id).first() or db.query(Staff).filter(Staff.campus_id == campus_id).first():
        raise HTTPException(status_code=409, detail="Campus has linked students or staff; deactivate it instead")
    db.delete(row); db.commit()
    return {"success": True}

@router.get("/api/v1/students")
def list_students(user: User = Depends(institution_admin), db: Session = Depends(get_db)):
    rows = db.query(Student).filter(Student.institution_id == user.institution_id).order_by(Student.id.desc()).limit(500).all()
    return [{"id":x.id,"admission_no":x.admission_no,"full_name":x.full_name,"guardian_name":x.guardian_name,"guardian_phone":x.guardian_phone,"class_name":x.class_name,"section":x.section,"roll_no":x.roll_no,"campus_id":x.campus_id,"active":x.active} for x in rows]

@router.post("/api/v1/students", status_code=201)
def create_student(payload: dict = Body(...), user: User = Depends(institution_admin), db: Session = Depends(get_db)):
    row = Student(institution_id=user.institution_id, campus_id=check_campus(db,user.institution_id,payload.get("campus_id")),
        admission_no=clean(payload,"admission_no",60,True), full_name=clean(payload,"full_name",160,True),
        guardian_name=clean(payload,"guardian_name",160), guardian_phone=clean(payload,"guardian_phone",40),
        class_name=clean(payload,"class_name",80), section=clean(payload,"section",80), roll_no=clean(payload,"roll_no",40))
    db.add(row)
    try: db.commit()
    except Exception:
        db.rollback(); raise HTTPException(status_code=409, detail="Admission number already exists")
    db.refresh(row); return {"id":row.id,"admission_no":row.admission_no}

@router.patch("/api/v1/students/{student_id}")
def update_student(student_id: int, payload: dict = Body(...), user: User = Depends(institution_admin), db: Session = Depends(get_db)):
    row = db.query(Student).filter(Student.id==student_id,Student.institution_id==user.institution_id).first()
    if not row: raise HTTPException(status_code=404,detail="Student not found")
    limits={"admission_no":60,"full_name":160,"guardian_name":160,"guardian_phone":40,"class_name":80,"section":80,"roll_no":40}
    for field,limit in limits.items():
        if field in payload: setattr(row,field,clean(payload,field,limit,field in ("admission_no","full_name")))
    if "campus_id" in payload: row.campus_id=check_campus(db,user.institution_id,payload["campus_id"])
    if "active" in payload: row.active=bool(payload["active"])
    try: db.commit()
    except Exception:
        db.rollback(); raise HTTPException(status_code=409,detail="Admission number already exists")
    return {"success":True}

@router.delete("/api/v1/students/{student_id}")
def delete_student(student_id:int,user:User=Depends(institution_admin),db:Session=Depends(get_db)):
    row=db.query(Student).filter(Student.id==student_id,Student.institution_id==user.institution_id).first()
    if not row: raise HTTPException(status_code=404,detail="Student not found")
    row.active=False; db.commit()
    return {"success":True,"message":"Student deactivated"}

@router.get("/api/v1/staff")
def list_staff(user:User=Depends(institution_admin),db:Session=Depends(get_db)):
    rows=db.query(Staff).filter(Staff.institution_id==user.institution_id).order_by(Staff.id.desc()).limit(500).all()
    return [{"id":x.id,"employee_id":x.employee_id,"full_name":x.full_name,"designation":x.designation,"phone":x.phone,"email":x.email,"campus_id":x.campus_id,"active":x.active} for x in rows]

@router.post("/api/v1/staff",status_code=201)
def create_staff(payload:dict=Body(...),user:User=Depends(institution_admin),db:Session=Depends(get_db)):
    row=Staff(institution_id=user.institution_id,campus_id=check_campus(db,user.institution_id,payload.get("campus_id")),
        employee_id=clean(payload,"employee_id",60,True),full_name=clean(payload,"full_name",160,True),
        designation=clean(payload,"designation",100),phone=clean(payload,"phone",40),email=clean(payload,"email",180))
    db.add(row)
    try: db.commit()
    except Exception:
        db.rollback(); raise HTTPException(status_code=409,detail="Employee ID already exists")
    db.refresh(row); return {"id":row.id,"employee_id":row.employee_id}

@router.patch("/api/v1/staff/{staff_id}")
def update_staff(staff_id:int,payload:dict=Body(...),user:User=Depends(institution_admin),db:Session=Depends(get_db)):
    row=db.query(Staff).filter(Staff.id==staff_id,Staff.institution_id==user.institution_id).first()
    if not row: raise HTTPException(status_code=404,detail="Staff member not found")
    limits={"employee_id":60,"full_name":160,"designation":100,"phone":40,"email":180}
    for field,limit in limits.items():
        if field in payload: setattr(row,field,clean(payload,field,limit,field in ("employee_id","full_name")))
    if "campus_id" in payload: row.campus_id=check_campus(db,user.institution_id,payload["campus_id"])
    if "active" in payload: row.active=bool(payload["active"])
    try: db.commit()
    except Exception:
        db.rollback(); raise HTTPException(status_code=409,detail="Employee ID already exists")
    return {"success":True}

@router.delete("/api/v1/staff/{staff_id}")
def delete_staff(staff_id:int,user:User=Depends(institution_admin),db:Session=Depends(get_db)):
    row=db.query(Staff).filter(Staff.id==staff_id,Staff.institution_id==user.institution_id).first()
    if not row: raise HTTPException(status_code=404,detail="Staff member not found")
    row.active=False; db.commit()
    return {"success":True,"message":"Staff member deactivated"}

app.include_router(router)
