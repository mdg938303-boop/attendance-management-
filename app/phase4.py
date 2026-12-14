"""Phase 4: institution-scoped fee setup, invoices and manual payment records.

No payment gateway or card/bank credentials are handled in this phase.
"""
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation
from fastapi import APIRouter, Body, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy import Date, DateTime, ForeignKey, Integer, Numeric, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, Session

from app.main import Base, app, get_db, current_user, User
from app.phase2 import Student

router = APIRouter()
templates = Jinja2Templates(directory="app/templates")


class FeeCategory(Base):
    __tablename__ = "fee_categories"
    __table_args__ = (UniqueConstraint("institution_id", "name", name="uq_fee_category_name"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    institution_id: Mapped[int] = mapped_column(ForeignKey("institutions.id"), index=True)
    name: Mapped[str] = mapped_column(String(120))
    description: Mapped[str] = mapped_column(String(250), default="")
    active: Mapped[bool] = mapped_column(default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc))


class FeeInvoice(Base):
    __tablename__ = "fee_invoices"
    __table_args__ = (UniqueConstraint("institution_id", "invoice_number", name="uq_invoice_number"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    institution_id: Mapped[int] = mapped_column(ForeignKey("institutions.id"), index=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("students.id"), index=True)
    category_id: Mapped[int] = mapped_column(ForeignKey("fee_categories.id"))
    invoice_number: Mapped[str] = mapped_column(String(50))
    amount: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    due_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    academic_year: Mapped[str] = mapped_column(String(20), default="")
    description: Mapped[str] = mapped_column(String(250), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc))


class FeePayment(Base):
    __tablename__ = "fee_payments"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    institution_id: Mapped[int] = mapped_column(ForeignKey("institutions.id"), index=True)
    invoice_id: Mapped[int] = mapped_column(ForeignKey("fee_invoices.id"), index=True)
    amount: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    method: Mapped[str] = mapped_column(String(30), default="cash")
    reference: Mapped[str] = mapped_column(String(100), default="")
    note: Mapped[str] = mapped_column(String(250), default="")
    received_by: Mapped[int | None] = mapped_column(Integer, nullable=True)
    paid_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc))


Base.metadata.create_all(bind=__import__("app.main", fromlist=["engine"]).engine)


def institution_admin(user: User = Depends(current_user)) -> User:
    if user.role != "institution_admin" or not user.institution_id:
        raise HTTPException(status_code=403, detail="Institution admin access required")
    return user


def money(value, field="amount") -> Decimal:
    try:
        amount = Decimal(str(value)).quantize(Decimal("0.01"))
    except (InvalidOperation, TypeError, ValueError):
        raise HTTPException(status_code=422, detail=f"Valid {field} is required")
    if not amount.is_finite() or amount <= 0 or amount > Decimal("9999999999.99"):
        raise HTTPException(status_code=422, detail=f"{field} must be greater than zero")
    return amount


def invoice_totals(db: Session, invoice: FeeInvoice):
    paid = sum((p.amount for p in db.query(FeePayment).filter(
        FeePayment.invoice_id == invoice.id,
        FeePayment.institution_id == invoice.institution_id).all()), Decimal("0.00"))
    balance = invoice.amount - paid
    status = "paid" if balance <= 0 else ("partial" if paid > 0 else "due")
    return paid, max(balance, Decimal("0.00")), status


@router.get("/finance", response_class=HTMLResponse)
def finance_page(request: Request, user: User = Depends(institution_admin)):
    return templates.TemplateResponse("finance.html", {"request": request, "user": user})


@router.get("/api/v1/fee-categories")
def list_categories(user: User = Depends(institution_admin), db: Session = Depends(get_db)):
    rows = db.query(FeeCategory).filter(FeeCategory.institution_id == user.institution_id).order_by(FeeCategory.name).all()
    return [{"id": x.id, "name": x.name, "description": x.description, "active": x.active} for x in rows]


@router.post("/api/v1/fee-categories", status_code=201)
def create_category(payload: dict = Body(...), user: User = Depends(institution_admin), db: Session = Depends(get_db)):
    name = str(payload.get("name", "")).strip()
    description = str(payload.get("description", "")).strip()
    if not name or len(name) > 120 or len(description) > 250:
        raise HTTPException(status_code=422, detail="Category name is required (max 120 characters)")
    row = FeeCategory(institution_id=user.institution_id, name=name, description=description)
    db.add(row)
    try:
        db.commit()
    except Exception:
        db.rollback()
        raise HTTPException(status_code=409, detail="Fee category already exists")
    db.refresh(row)
    return {"id": row.id, "name": row.name}


@router.post("/api/v1/fee-invoices", status_code=201)
def create_invoice(payload: dict = Body(...), user: User = Depends(institution_admin), db: Session = Depends(get_db)):
    try:
        student_id = int(payload.get("student_id"))
        category_id = int(payload.get("category_id"))
    except (TypeError, ValueError):
        raise HTTPException(status_code=422, detail="Valid student_id and category_id are required")
    student = db.query(Student).filter(Student.id == student_id,
        Student.institution_id == user.institution_id, Student.active.is_(True)).first()
    if not student:
        raise HTTPException(status_code=404, detail="Active student not found in this institution")
    category = db.query(FeeCategory).filter(FeeCategory.id == category_id,
        FeeCategory.institution_id == user.institution_id, FeeCategory.active.is_(True)).first()
    if not category:
        raise HTTPException(status_code=404, detail="Active fee category not found")
    amount = money(payload.get("amount"))
    invoice_number = str(payload.get("invoice_number", "")).strip()
    if not invoice_number or len(invoice_number) > 50:
        raise HTTPException(status_code=422, detail="Invoice number is required (max 50 characters)")
    due_date = None
    if payload.get("due_date"):
        try:
            due_date = date.fromisoformat(str(payload["due_date"]))
        except ValueError:
            raise HTTPException(status_code=422, detail="due_date must be YYYY-MM-DD")
    row = FeeInvoice(institution_id=user.institution_id, student_id=student.id,
        category_id=category.id, invoice_number=invoice_number, amount=amount,
        due_date=due_date, academic_year=str(payload.get("academic_year", "")).strip()[:20],
        description=str(payload.get("description", "")).strip()[:250])
    db.add(row)
    try:
        db.commit()
    except Exception:
        db.rollback()
        raise HTTPException(status_code=409, detail="Invoice number already exists")
    db.refresh(row)
    return {"id": row.id, "invoice_number": row.invoice_number, "amount": str(row.amount), "message": "Invoice created"}


@router.get("/api/v1/fee-invoices")
def list_invoices(user: User = Depends(institution_admin), db: Session = Depends(get_db)):
    rows = db.query(FeeInvoice).filter(FeeInvoice.institution_id == user.institution_id).order_by(FeeInvoice.id.desc()).limit(500).all()
    result = []
    for invoice in rows:
        student = db.query(Student).filter(Student.id == invoice.student_id,
            Student.institution_id == user.institution_id).first()
        category = db.query(FeeCategory).filter(FeeCategory.id == invoice.category_id,
            FeeCategory.institution_id == user.institution_id).first()
        paid, balance, status = invoice_totals(db, invoice)
        result.append({"id": invoice.id, "invoice_number": invoice.invoice_number,
            "student_id": invoice.student_id, "student_name": student.full_name if student else "Unavailable",
            "category": category.name if category else "Unavailable", "amount": str(invoice.amount),
            "paid": str(paid), "balance": str(balance), "status": status,
            "due_date": invoice.due_date.isoformat() if invoice.due_date else ""})
    return result


@router.post("/api/v1/fee-invoices/{invoice_id}/payments", status_code=201)
def record_payment(invoice_id: int, payload: dict = Body(...),
    user: User = Depends(institution_admin), db: Session = Depends(get_db)):
    invoice = db.query(FeeInvoice).filter(FeeInvoice.id == invoice_id,
        FeeInvoice.institution_id == user.institution_id).first()
    if not invoice:
        raise HTTPException(status_code=404, detail="Invoice not found")
    amount = money(payload.get("amount"))
    paid, balance, _ = invoice_totals(db, invoice)
    if amount > balance:
        raise HTTPException(status_code=422, detail=f"Payment exceeds outstanding balance ({balance})")
    method = str(payload.get("method", "cash")).strip().lower()
    if method not in ("cash", "bank", "mobile_banking", "other"):
        raise HTTPException(status_code=422, detail="Unsupported payment method")
    row = FeePayment(institution_id=user.institution_id, invoice_id=invoice.id,
        amount=amount, method=method, reference=str(payload.get("reference", "")).strip()[:100],
        note=str(payload.get("note", "")).strip()[:250], received_by=user.id)
    db.add(row)
    db.commit()
    db.refresh(row)
    new_paid, new_balance, status = invoice_totals(db, invoice)
    return {"payment_id": row.id, "paid": str(new_paid), "balance": str(new_balance), "status": status}


@router.get("/api/v1/finance/summary")
def finance_summary(user: User = Depends(institution_admin), db: Session = Depends(get_db)):
    invoices = db.query(FeeInvoice).filter(FeeInvoice.institution_id == user.institution_id).all()
    total_billed = sum((x.amount for x in invoices), Decimal("0.00"))
    total_paid = sum((p.amount for p in db.query(FeePayment).filter(
        FeePayment.institution_id == user.institution_id).all()), Decimal("0.00"))
    return {"invoice_count": len(invoices), "total_billed": str(total_billed),
        "total_collected": str(total_paid), "outstanding": str(max(total_billed-total_paid, Decimal("0.00")))}


app.include_router(router)
