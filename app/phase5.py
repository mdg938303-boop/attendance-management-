"""Phase 5: institution-scoped examination, subjects, marks and result summaries.

This is an initial result-management foundation. Grading thresholds are configurable
in code for the institution's applicable board/policy before real publication.
"""
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation
from fastapi import APIRouter, Body, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy import Date, DateTime, ForeignKey, Integer, Numeric, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, Session

from app.main import Base, app, get_db, current_user, User
from app.phase2 import Student

router = APIRouter()
templates = Jinja2Templates(directory="app/templates")


class ExamSubject(Base):
    __tablename__ = "exam_subjects"
    __table_args__ = (UniqueConstraint("institution_id", "code", name="uq_exam_subject_code"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    institution_id: Mapped[int] = mapped_column(ForeignKey("institutions.id"), index=True)
    name: Mapped[str] = mapped_column(String(120))
    code: Mapped[str] = mapped_column(String(30))
    class_name: Mapped[str] = mapped_column(String(80), default="")
    full_marks: Mapped[Decimal] = mapped_column(Numeric(7, 2), default=Decimal("100"))
    pass_marks: Mapped[Decimal] = mapped_column(Numeric(7, 2), default=Decimal("33"))
    active: Mapped[bool] = mapped_column(default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc))


class Examination(Base):
    __tablename__ = "examinations"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    institution_id: Mapped[int] = mapped_column(ForeignKey("institutions.id"), index=True)
    title: Mapped[str] = mapped_column(String(140))
    class_name: Mapped[str] = mapped_column(String(80))
    exam_type: Mapped[str] = mapped_column(String(50), default="term")
    exam_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    academic_year: Mapped[str] = mapped_column(String(20), default="")
    status: Mapped[str] = mapped_column(String(20), default="draft")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc))


class ExamMark(Base):
    __tablename__ = "exam_marks"
    __table_args__ = (UniqueConstraint("institution_id", "exam_id", "student_id", "subject_id", name="uq_exam_student_subject"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    institution_id: Mapped[int] = mapped_column(ForeignKey("institutions.id"), index=True)
    exam_id: Mapped[int] = mapped_column(ForeignKey("examinations.id"), index=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("students.id"), index=True)
    subject_id: Mapped[int] = mapped_column(ForeignKey("exam_subjects.id"), index=True)
    marks_obtained: Mapped[Decimal] = mapped_column(Numeric(7, 2))
    remarks: Mapped[str] = mapped_column(String(250), default="")
    entered_by: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc))


Base.metadata.create_all(bind=__import__("app.main", fromlist=["engine"]).engine)


def institution_admin(user: User = Depends(current_user)) -> User:
    if user.role != "institution_admin" or not user.institution_id:
        raise HTTPException(status_code=403, detail="Institution admin access required")
    return user


def bounded_text(payload, key, limit, required=True):
    value = str(payload.get(key, "") or "").strip()
    if required and not value:
        raise HTTPException(status_code=422, detail=f"{key} is required")
    if len(value) > limit:
        raise HTTPException(status_code=422, detail=f"{key} is too long")
    return value


def positive_decimal(value, field):
    try:
        result = Decimal(str(value)).quantize(Decimal("0.01"))
    except (InvalidOperation, TypeError, ValueError):
        raise HTTPException(status_code=422, detail=f"Valid {field} is required")
    if not result.is_finite() or result <= 0 or result > Decimal("999999.99"):
        raise HTTPException(status_code=422, detail=f"{field} must be greater than zero")
    return result


def grade_for(score: Decimal, pass_marks: Decimal):
    # Common percentage bands; institutions must verify board-specific rules.
    if score < pass_marks:
        return "F", Decimal("0.00")
    if score >= 80: return "A+", Decimal("5.00")
    if score >= 70: return "A", Decimal("4.00")
    if score >= 60: return "A-", Decimal("3.50")
    if score >= 50: return "B", Decimal("3.00")
    if score >= 40: return "C", Decimal("2.00")
    if score >= 33: return "D", Decimal("1.00")
    return "F", Decimal("0.00")


@router.get("/exams", response_class=HTMLResponse)
def exams_page(request: Request, user: User = Depends(institution_admin)):
    return templates.TemplateResponse("exams.html", {"request": request, "user": user})


@router.get("/api/v1/exam-subjects")
def list_subjects(user: User = Depends(institution_admin), db: Session = Depends(get_db)):
    rows = db.query(ExamSubject).filter(ExamSubject.institution_id == user.institution_id).order_by(ExamSubject.name).all()
    return [{"id": x.id, "name": x.name, "code": x.code, "class_name": x.class_name,
             "full_marks": str(x.full_marks), "pass_marks": str(x.pass_marks), "active": x.active} for x in rows]


@router.post("/api/v1/exam-subjects", status_code=201)
def create_subject(payload: dict = Body(...), user: User = Depends(institution_admin), db: Session = Depends(get_db)):
    name = bounded_text(payload, "name", 120)
    code = bounded_text(payload, "code", 30).upper()
    class_name = bounded_text(payload, "class_name", 80, False)
    full = positive_decimal(payload.get("full_marks", 100), "full_marks")
    passed = positive_decimal(payload.get("pass_marks", 33), "pass_marks")
    if passed >= full:
        raise HTTPException(status_code=422, detail="pass_marks must be less than full_marks")
    row = ExamSubject(institution_id=user.institution_id, name=name, code=code,
        class_name=class_name, full_marks=full, pass_marks=passed)
    db.add(row)
    try: db.commit()
    except Exception:
        db.rollback()
        raise HTTPException(status_code=409, detail="Subject code already exists")
    db.refresh(row)
    return {"id": row.id, "name": row.name, "code": row.code}


@router.get("/api/v1/examinations")
def list_examinations(user: User = Depends(institution_admin), db: Session = Depends(get_db)):
    rows = db.query(Examination).filter(Examination.institution_id == user.institution_id).order_by(Examination.id.desc()).all()
    return [{"id": x.id, "title": x.title, "class_name": x.class_name, "exam_type": x.exam_type,
        "exam_date": x.exam_date.isoformat() if x.exam_date else "", "academic_year": x.academic_year,
        "status": x.status} for x in rows]


@router.post("/api/v1/examinations", status_code=201)
def create_examination(payload: dict = Body(...), user: User = Depends(institution_admin), db: Session = Depends(get_db)):
    title = bounded_text(payload, "title", 140)
    class_name = bounded_text(payload, "class_name", 80)
    exam_type = bounded_text(payload, "exam_type", 50, False) or "term"
    academic_year = bounded_text(payload, "academic_year", 20, False)
    exam_date = None
    if payload.get("exam_date"):
        try: exam_date = date.fromisoformat(str(payload["exam_date"]))
        except ValueError: raise HTTPException(status_code=422, detail="exam_date must be YYYY-MM-DD")
    row = Examination(institution_id=user.institution_id, title=title, class_name=class_name,
        exam_type=exam_type, academic_year=academic_year, exam_date=exam_date)
    db.add(row); db.commit(); db.refresh(row)
    return {"id": row.id, "title": row.title, "status": row.status}


@router.post("/api/v1/examinations/{exam_id}/publish")
def publish_results(exam_id: int, user: User = Depends(institution_admin), db: Session = Depends(get_db)):
    exam = db.query(Examination).filter(Examination.id == exam_id,
        Examination.institution_id == user.institution_id).first()
    if not exam: raise HTTPException(status_code=404, detail="Examination not found")
    if not db.query(ExamMark).filter(ExamMark.exam_id == exam.id,
        ExamMark.institution_id == user.institution_id).first():
        raise HTTPException(status_code=422, detail="Enter marks before publishing")
    exam.status = "published"; db.commit()
    return {"id": exam.id, "status": exam.status}


@router.post("/api/v1/examinations/{exam_id}/marks", status_code=201)
def save_mark(exam_id: int, payload: dict = Body(...), user: User = Depends(institution_admin), db: Session = Depends(get_db)):
    exam = db.query(Examination).filter(Examination.id == exam_id,
        Examination.institution_id == user.institution_id).first()
    if not exam: raise HTTPException(status_code=404, detail="Examination not found")
    if exam.status == "published": raise HTTPException(status_code=409, detail="Published results are locked")
    try:
        student_id = int(payload.get("student_id")); subject_id = int(payload.get("subject_id"))
    except (TypeError, ValueError):
        raise HTTPException(status_code=422, detail="Valid student_id and subject_id are required")
    student = db.query(Student).filter(Student.id == student_id,
        Student.institution_id == user.institution_id, Student.active.is_(True),
        Student.class_name == exam.class_name).first()
    subject = db.query(ExamSubject).filter(ExamSubject.id == subject_id,
        ExamSubject.institution_id == user.institution_id, ExamSubject.active.is_(True)).first()
    if not student: raise HTTPException(status_code=404, detail="Active student not found in this class")
    if not subject or (subject.class_name and subject.class_name != exam.class_name):
        raise HTTPException(status_code=404, detail="Subject not found for this institution/class")
    try: marks = Decimal(str(payload.get("marks_obtained"))).quantize(Decimal("0.01"))
    except (InvalidOperation, TypeError, ValueError):
        raise HTTPException(status_code=422, detail="Valid marks_obtained is required")
    if not marks.is_finite() or marks < 0 or marks > subject.full_marks:
        raise HTTPException(status_code=422, detail=f"Marks must be between 0 and {subject.full_marks}")
    row = db.query(ExamMark).filter(ExamMark.institution_id == user.institution_id,
        ExamMark.exam_id == exam.id, ExamMark.student_id == student.id,
        ExamMark.subject_id == subject.id).first()
    if row:
        row.marks_obtained = marks
        row.remarks = bounded_text(payload, "remarks", 250, False)
    else:
        row = ExamMark(institution_id=user.institution_id, exam_id=exam.id,
            student_id=student.id, subject_id=subject.id, marks_obtained=marks,
            remarks=bounded_text(payload, "remarks", 250, False), entered_by=user.id)
        db.add(row)
    db.commit()
    return {"saved": True, "student_id": student.id, "subject_id": subject.id, "marks_obtained": str(marks)}


@router.get("/api/v1/examinations/{exam_id}/results")
def exam_results(exam_id: int, user: User = Depends(institution_admin), db: Session = Depends(get_db)):
    exam = db.query(Examination).filter(Examination.id == exam_id,
        Examination.institution_id == user.institution_id).first()
    if not exam: raise HTTPException(status_code=404, detail="Examination not found")
    students = db.query(Student).filter(Student.institution_id == user.institution_id,
        Student.class_name == exam.class_name, Student.active.is_(True)).order_by(Student.roll_no, Student.full_name).all()
    subjects = db.query(ExamSubject).filter(ExamSubject.institution_id == user.institution_id,
        ExamSubject.active.is_(True)).all()
    output = []
    for student in students:
        marks_rows = db.query(ExamMark).filter(ExamMark.institution_id == user.institution_id,
            ExamMark.exam_id == exam.id, ExamMark.student_id == student.id).all()
        by_subject = {m.subject_id: m for m in marks_rows}
        subject_results = []
        total_obtained = Decimal("0"); total_full = Decimal("0"); points = []; failed = False
        for subject in subjects:
            mark = by_subject.get(subject.id)
            if not mark: continue
            obtained = mark.marks_obtained
            score = (obtained / subject.full_marks * Decimal("100")).quantize(Decimal("0.01"))
            grade, point = grade_for(score, subject.pass_marks / subject.full_marks * Decimal("100"))
            total_obtained += obtained; total_full += subject.full_marks
            points.append(point); failed = failed or grade == "F"
            subject_results.append({"subject": subject.name, "code": subject.code,
                "obtained": str(obtained), "full_marks": str(subject.full_marks), "grade": grade, "grade_point": str(point)})
        if not subject_results: continue
        average = (total_obtained / total_full * Decimal("100")).quantize(Decimal("0.01")) if total_full else Decimal("0")
        gpa = Decimal("0.00") if failed or not points else (sum(points) / len(points)).quantize(Decimal("0.01"))
        output.append({"student_id": student.id, "admission_no": student.admission_no,
            "student_name": student.full_name, "roll_no": student.roll_no,
            "total_obtained": str(total_obtained), "total_full": str(total_full),
            "percentage": str(average), "gpa": str(gpa), "grade": grade_for(average, Decimal("33"))[0] if not failed else "F",
            "result": "FAIL" if failed else "PASS", "subjects": subject_results})
    return {"exam": {"id": exam.id, "title": exam.title, "class_name": exam.class_name,
        "academic_year": exam.academic_year, "status": exam.status}, "results": output}


app.include_router(router)
