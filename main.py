from __future__ import annotations
import json
import mimetypes
import re
import secrets
import shutil
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Optional
import qrcode
from fastapi import Depends, FastAPI, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from sqlalchemy import desc, text
from sqlalchemy.orm import Session
from starlette.datastructures import UploadFile as StarletteUploadFile
from database import Base, engine, get_db
from models import (
    CampusFile,
    CostEstimate,
    Document,
    Feedback,
    PrintOrder,
    PrintSetting,
    QRPass,
    RecentActivity,
    Student,
    TemporaryVault,
)
app = FastAPI(
    title="Automation for Amenities API",
    description="Student printing, document vault, QR collection and campus file API",
    version="2.2.0",
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5500",
        "http://127.0.0.1:5500",
        "http://localhost:3000",
        "http://127.0.0.1:3000",
        "https://demo-nine-black-11.vercel.app",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
BASE_DIR = Path(__file__).resolve().parent
FRONTEND_DIR = BASE_DIR.parent
UPLOAD_DIR = BASE_DIR / "uploads"
VAULT_DIR = UPLOAD_DIR / "vault"
CAMPUS_DIR = UPLOAD_DIR / "campus"
QR_DIR = UPLOAD_DIR / "qr"
PREVIEW_DIR = UPLOAD_DIR / "previews"

for folder in (UPLOAD_DIR, VAULT_DIR, CAMPUS_DIR, QR_DIR, PREVIEW_DIR):
    folder.mkdir(parents=True, exist_ok=True)

MAX_UPLOAD_BYTES = 50 * 1024 * 1024
VAULT_HOURS = 3
BLACK_WHITE_RATE = 2.00
COLOUR_RATE = 10.00

ALLOWED_EXTENSIONS = {
    ".pdf", ".doc", ".docx", ".ppt", ".pptx", ".txt",
    ".png", ".jpg", ".jpeg",
}


@app.on_event("startup")
def startup():
    Base.metadata.create_all(bind=engine)


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def success(message: str, data=None):
    return {"success": True, "message": message, "data": data}


def safe_filename(filename: str) -> str:
    name = Path(filename or "upload").name
    name = re.sub(r"[^A-Za-z0-9._-]", "_", name)
    return name[:200] or "upload"


def get_student_or_404(db: Session, student_id: int) -> Student:
    student = db.query(Student).filter(Student.student_id == student_id).first()
    if not student:
        raise HTTPException(status_code=404, detail="Student not found")
    return student


def save_activity(
    db: Session,
    student_id: int,
    title: str,
    description: str = "",
    order_id: Optional[int] = None,
):
    db.add(
        RecentActivity(
            student_id=student_id,
            order_id=order_id,
            activity_title=title[:150],
            activity_description=description,
        )
    )


def save_upload(upload: UploadFile, destination: Path) -> tuple[str, int]:
    filename = safe_filename(upload.filename or "upload")
    extension = Path(filename).suffix.lower()
    if extension not in ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=400,
            detail="Unsupported file type. Upload PDF, DOC, DOCX, PPT, PPTX, TXT or an image.",
        )
    destination.mkdir(parents=True, exist_ok=True)
    stored_name = f"{secrets.token_hex(12)}_{filename}"
    target = destination / stored_name
    total = 0
    try:
        with target.open("wb") as output:
            while True:
                chunk = upload.file.read(1024 * 1024)
                if not chunk:
                    break
                total += len(chunk)
                if total > MAX_UPLOAD_BYTES:
                    raise HTTPException(status_code=413, detail="File exceeds the 50 MB upload limit.")
                output.write(chunk)
    except Exception:
        target.unlink(missing_ok=True)
        raise
    if total == 0:
        target.unlink(missing_ok=True)
        raise HTTPException(status_code=400, detail="The uploaded file is empty.")
    return stored_name, total


def file_path_or_404(path_value: str) -> Path:
    path = Path(path_value).resolve()
    allowed_roots = [VAULT_DIR.resolve(), CAMPUS_DIR.resolve()]
    if not any(root == path or root in path.parents for root in allowed_roots):
        raise HTTPException(status_code=400, detail="Invalid file path")
    if not path.is_file():
        raise HTTPException(status_code=404, detail="File not found")
    return path


def clean_expired_vault_files(db: Session):
    now = utc_now()
    expired = db.query(TemporaryVault).filter(TemporaryVault.expires_at <= now).all()
    for item in expired:
        try:
            Path(item.file_path).unlink(missing_ok=True)
        except OSError:
            pass
        db.delete(item)


def generate_order_code(db: Session) -> str:
    for _ in range(20):
        value = f"AFA-ORD-{secrets.token_hex(4).upper()}"
        if not db.query(PrintOrder).filter(PrintOrder.order_code == value).first():
            return value
    raise HTTPException(status_code=500, detail="Could not generate a unique order ID")


def generate_collection_code(db: Session) -> str:
    for _ in range(100):
        value = f"{secrets.randbelow(1_000_000):06d}"
        if not db.query(QRPass).filter(QRPass.pass_token == value).first():
            return value
    raise HTTPException(status_code=500, detail="Could not generate a collection code")


def generate_qr_png(payload: str, file_name: str) -> Path:
    target = QR_DIR / file_name
    qrcode.make(payload).save(target)
    return target


def serialize_print_settings(order: PrintOrder):
    return {
        "fileName": order.document.file_name if order.document else None,
        "printType": order.print_type,
        "copies": order.copies,
        "pages": order.pages,
        "selectedPages": order.selected_pages or [],
        "printSides": order.print_sides,
        "orientation": order.orientation,
        "paperSize": order.paper_size,
    }


def get_order_response(order: PrintOrder):
    qr_pass = order.qr_pass
    estimate = order.cost_estimate
    return {
        "orderId": order.order_id,
        "orderCode": order.order_code,
        "trackingId": order.tracking_id,
        "studentId": order.student_id,
        "documentId": order.document_id,
        "documentName": order.document.file_name if order.document else None,
        "printSettings": serialize_print_settings(order),
        "status": order.status,
        "createdAt": order.created_at.isoformat() if order.created_at else None,
        "estimate": float(estimate.total_cost) if estimate else None,
        "costPerPage": float(estimate.cost_per_page) if estimate else None,
        "collectionCode": qr_pass.pass_token if qr_pass else None,
        "qrValue": qr_pass.qr_payload if qr_pass else None,
        "qrImagePath": f"/orders/{order.order_id}/qr.png" if qr_pass else None,
    }


def get_order_by_id(db: Session, order_id: int) -> PrintOrder:
    order = db.query(PrintOrder).filter(PrintOrder.order_id == order_id).first()
    if not order:
        raise HTTPException(status_code=404, detail="Order not found")
    return order


def convert_to_pdf(source: Path, output_dir: Path) -> Path:
    candidates = [
        shutil.which("soffice"),
        shutil.which("libreoffice"),
        r"C:\Program Files\LibreOffice\program\soffice.exe",
        r"C:\Program Files (x86)\LibreOffice\program\soffice.exe",
    ]
    executable = next((c for c in candidates if c and Path(c).is_file()), None)
    if not executable:
        raise HTTPException(status_code=503, detail="LibreOffice was not found.")
    output_dir.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        [executable, "--headless", "--convert-to", "pdf", "--outdir", str(output_dir), str(source)],
        check=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        timeout=90,
    )
    converted = output_dir / f"{source.stem}.pdf"
    if not converted.exists():
        raise HTTPException(status_code=500, detail="PDF preview could not be generated.")
    return converted


@app.get("/")
def home():
    frontend_file = FRONTEND_DIR / "auto.html"
    if frontend_file.exists():
        return FileResponse(frontend_file)
    return {"success": True, "message": "Automation for Amenities API is running", "docs": "/docs"}


@app.get("/health")
def health_check(db: Session = Depends(get_db)):
    try:
        db.execute(text("SELECT 1"))
        return {"success": True, "database": "PostgreSQL connected", "status": "healthy"}
    except Exception as error:
        raise HTTPException(status_code=503, detail=f"Database connection failed: {error}")


class LoginRequest(BaseModel):
    student_name: str = Field(min_length=1, max_length=150)
    roll_number: str = Field(min_length=1, max_length=50)
    department: str = Field(min_length=1, max_length=100)


@app.post("/login")
def login(payload: LoginRequest, db: Session = Depends(get_db)):
    name = payload.student_name.strip()
    roll = payload.roll_number.strip().upper()
    department = payload.department.strip()
    if not name or not roll or not department:
        raise HTTPException(status_code=400, detail="All login fields are required.")
    student = db.query(Student).filter(Student.roll_number == roll, Student.department == department).first()
    if student:
        student.student_name = name
    else:
        student = Student(student_name=name, roll_number=roll, department=department)
        db.add(student)
        db.flush()
    save_activity(db, student.student_id, "Logged in", "Student logged in successfully.")
    db.commit()
    db.refresh(student)
    return success("Login successful", {
        "student_id": student.student_id,
        "student_name": student.student_name,
        "roll_number": student.roll_number,
        "department": student.department,
    })


@app.post("/vault/upload")
async def upload_vault_file(request: Request, db: Session = Depends(get_db)):
    form = await request.form()
    raw_student_id = form.get("student_id") or form.get("studentId") or form.get("studentID") or form.get("id")
    if raw_student_id is None:
        raise HTTPException(status_code=422, detail="Missing student ID in upload form.")
    student_id = int(str(raw_student_id))

    uploads: list[UploadFile] = []
    for field_name in ("files", "file", "document", "upload"):
        for val in form.getlist(field_name):
            if isinstance(val, (UploadFile, StarletteUploadFile)):
                uploads.append(val)
    if not uploads:
        raise HTTPException(status_code=422, detail="Missing uploaded file(s).")

    student = get_student_or_404(db, student_id)
    clean_expired_vault_files(db)
    now = utc_now()
    saved_items: list[tuple[TemporaryVault, Path]] = []
    try:
        for upload in uploads:
            stored_name, size = save_upload(upload, VAULT_DIR)
            path = VAULT_DIR / stored_name
            item = TemporaryVault(
                student_id=student.student_id,
                file_name=safe_filename(upload.filename or stored_name),
                file_path=str(path),
                file_size=size,
                saved_at=now,
                expires_at=now + timedelta(hours=VAULT_HOURS),
            )
            db.add(item)
            saved_items.append((item, path))
        db.flush()
        for item, _ in saved_items:
            save_activity(db, student_id, "File uploaded", item.file_name)
        db.commit()
        for item, _ in saved_items:
            db.refresh(item)
    except Exception:
        db.rollback()
        for _, path in saved_items:
            path.unlink(missing_ok=True)
        raise

    serialized = [
        {
            "vault_id": item.vault_id,
            "student_id": item.student_id,
            "file_name": item.file_name,
            "file_size": item.file_size,
            "expires_at": item.expires_at.isoformat(),
            "download_url": f"/vault/{item.vault_id}/download?student_id={student_id}",
            "preview_url": f"/vault/{item.vault_id}/preview?student_id={student_id}",
        }
        for item, _ in saved_items
    ]
    return success("File(s) uploaded to Temporary Vault", {"files": serialized})


@app.get("/vault/{student_id}")
def list_vault_files(student_id: int, db: Session = Depends(get_db)):
    get_student_or_404(db, student_id)
    clean_expired_vault_files(db)
    db.commit()
    items = db.query(TemporaryVault).filter(TemporaryVault.student_id == student_id).order_by(desc(TemporaryVault.saved_at)).all()
    return success("Vault files retrieved", [
        {
            "vault_id": item.vault_id,
            "file_name": item.file_name,
            "file_size": item.file_size,
            "saved_at": item.saved_at.isoformat() if item.saved_at else None,
            "expires_at": item.expires_at.isoformat(),
            "download_url": f"/vault/{item.vault_id}/download?student_id={student_id}",
            "preview_url": f"/vault/{item.vault_id}/preview?student_id={student_id}",
        }
        for item in items
    ])


@app.get("/vault/file/{vault_id}")
def get_original_vault_file(vault_id: int, student_id: int = Query(...), db: Session = Depends(get_db)):
    item = db.query(TemporaryVault).filter(TemporaryVault.vault_id == vault_id, TemporaryVault.student_id == student_id).first()
    if not item:
        raise HTTPException(status_code=404, detail="Vault file not found")
    source = file_path_or_404(item.file_path)
    media_type = mimetypes.guess_type(item.file_name)[0] or "application/octet-stream"
    return FileResponse(source, media_type=media_type, filename=item.file_name, content_disposition_type="inline")


@app.get("/vault/{vault_id}/download")
def download_vault_file(vault_id: int, student_id: int = Query(...), db: Session = Depends(get_db)):
    item = db.query(TemporaryVault).filter(TemporaryVault.vault_id == vault_id, TemporaryVault.student_id == student_id).first()
    if not item:
        raise HTTPException(status_code=404, detail="Vault file not found")
    return FileResponse(file_path_or_404(item.file_path), filename=item.file_name)


@app.get("/vault/{vault_id}/preview")
def preview_vault_file(vault_id: int, student_id: int = Query(...), db: Session = Depends(get_db)):
    item = db.query(TemporaryVault).filter(TemporaryVault.vault_id == vault_id, TemporaryVault.student_id == student_id).first()
    if not item:
        raise HTTPException(status_code=404, detail="Vault file not found")
    source = file_path_or_404(item.file_path)
    ext = source.suffix.lower()
    if ext == ".pdf":
        return FileResponse(source, media_type="application/pdf", filename=item.file_name)
    if ext in {".doc", ".docx", ".ppt", ".pptx"}:
        cache_dir = PREVIEW_DIR / f"vault_{item.vault_id}_{int(source.stat().st_mtime)}"
        pdf_path = cache_dir / f"{source.stem}.pdf"
        if not pdf_path.exists():
            pdf_path = convert_to_pdf(source, cache_dir)
        return FileResponse(pdf_path, media_type="application/pdf", filename=f"{source.stem}.pdf")
    if ext in {".png", ".jpg", ".jpeg"}:
        return FileResponse(source)
    raise HTTPException(status_code=415, detail="Preview is not available for this file type")


@app.delete("/vault/{vault_id}")
def delete_vault_file(vault_id: int, student_id: int = Query(...), db: Session = Depends(get_db)):
    item = db.query(TemporaryVault).filter(TemporaryVault.vault_id == vault_id, TemporaryVault.student_id == student_id).first()
    if not item:
        raise HTTPException(status_code=404, detail="Vault file not found")
    Path(item.file_path).unlink(missing_ok=True)
    db.delete(item)
    save_activity(db, student_id, "Vault file deleted", item.file_name)
    db.commit()
    return success("Vault file deleted")


class OrderRequest(BaseModel):
    student_id: int
    vault_id: int
    print_type: str
    copies: int = Field(default=1, ge=1, le=500)
    pages: int = Field(default=1, ge=1, le=10000)
    pages_to_print: str = "All"
    selected_pages: list[int] = Field(default_factory=list)
    print_sides: str = "Single-sided"
    orientation: str = "Portrait"
    paper_size: str = "A4"
    tracking_id: str = Field(min_length=8, max_length=50)


@app.post("/orders")
def create_print_order(payload: OrderRequest, db: Session = Depends(get_db)):
    student = get_student_or_404(db, payload.student_id)
    vault_item = db.query(TemporaryVault).filter(
        TemporaryVault.vault_id == payload.vault_id,
        TemporaryVault.student_id == payload.student_id,
    ).first()
    if not vault_item:
        raise HTTPException(status_code=404, detail="File not found in this student's vault")

    if payload.print_type.strip().lower() in {"colour", "color", "colored", "colour print"}:
        print_type = "Colour"
        rate = COLOUR_RATE
    else:
        print_type = "Black & White"
        rate = BLACK_WHITE_RATE

    tracking_id = payload.tracking_id.strip().upper()
    if not re.fullmatch(r"AFA-\d{6}-[A-Z0-9]{5}", tracking_id):
        raise HTTPException(status_code=400, detail="Tracking ID format must be AFA-123456-ABCDE")
    if db.query(PrintOrder).filter(PrintOrder.tracking_id == tracking_id).first():
        raise HTTPException(status_code=409, detail="Tracking ID already exists.")

    selected_pages = sorted(set(payload.selected_pages)) or list(range(1, payload.pages + 1))

    document = Document(
        student_id=student.student_id,
        file_name=vault_item.file_name,
        file_path=vault_item.file_path,
        file_type=Path(vault_item.file_name).suffix.lower().lstrip("."),
        file_size=vault_item.file_size,
        page_count=payload.pages,
        document_status="Order Placed",
    )
    db.add(document)
    db.flush()

    order = PrintOrder(
        order_code=generate_order_code(db),
        tracking_id=tracking_id,
        student_id=student.student_id,
        document_id=document.document_id,
        print_type=print_type,
        copies=payload.copies,
        selected_pages=selected_pages,
        pages=len(selected_pages),
        print_sides=payload.print_sides,
        orientation=payload.orientation,
        paper_size=payload.paper_size,
        status="Order Placed",
    )
    db.add(order)
    db.flush()

    db.add(PrintSetting(
        tracking_id=tracking_id,
        order_id=order.order_id,
        print_type=print_type,
        copies=payload.copies,
        pages=len(selected_pages),
        selected_pages=selected_pages,
        print_sides=payload.print_sides,
        orientation=payload.orientation,
        paper_size=payload.paper_size,
    ))

    total_cost = rate * len(selected_pages) * payload.copies
    db.add(CostEstimate(
        order_id=order.order_id,
        cost_per_page=rate,
        total_pages=len(selected_pages),
        copies=payload.copies,
        total_cost=total_cost,
    ))

    collection_code = generate_collection_code(db)
    qr_payload = json.dumps(
        {
            "type": "AFA_COLLECTION_PASS",
            "version": 2,
            "order_id": order.order_id,
            "order_code": order.order_code,
            "tracking_id": tracking_id,
            "collection_code": collection_code,
            "file_name": document.file_name,
            "printing_type": print_type,
            "copies": payload.copies,
            "printing_sides": payload.print_sides,
            "orientation": payload.orientation,
            "paper_size": payload.paper_size,
            "pages_to_print": selected_pages,
        },
        separators=(",", ":"),
    )
    qr_path = generate_qr_png(qr_payload, f"order_{order.order_id}.png")
    db.add(QRPass(
        order_id=order.order_id,
        pass_token=collection_code,
        qr_payload=qr_payload,
        qr_image_path=str(qr_path),
        pass_status="Active",
    ))

    save_activity(db, student.student_id, "Print order placed", f"Tracking ID: {tracking_id} • {document.file_name}", order.order_id)
    db.commit()
    db.refresh(order)
    return success("Print order created successfully", get_order_response(order))


@app.get("/orders/{order_id}/qr.png")
def get_order_qr(order_id: int, student_id: int = Query(...), db: Session = Depends(get_db)):
    order = get_order_by_id(db, order_id)
    if order.student_id != student_id:
        raise HTTPException(status_code=403, detail="Unauthorized")
    path = Path(order.qr_pass.qr_image_path or "")
    if not path.is_file():
        path = generate_qr_png(order.qr_pass.qr_payload, f"order_{order.order_id}.png")
    return FileResponse(path, media_type="image/png", filename=f"{order.tracking_id}.png")


@app.get("/orders/track/{tracking_id}")
def track_order(tracking_id: str, db: Session = Depends(get_db)):
    order = db.query(PrintOrder).filter(PrintOrder.tracking_id == tracking_id.strip().upper()).first()
    if not order:
        raise HTTPException(status_code=404, detail="No order found for this tracking ID")
    return success("Order found", get_order_response(order))


@app.get("/students/{student_id}/orders")
def get_student_orders(student_id: int, db: Session = Depends(get_db)):
    get_student_or_404(db, student_id)
    orders = db.query(PrintOrder).filter(PrintOrder.student_id == student_id).order_by(desc(PrintOrder.created_at)).all()
    return success("Student orders retrieved", [get_order_response(o) for o in orders])


@app.get("/students/{student_id}/activities")
def get_recent_activities(student_id: int, limit: int = Query(default=20, ge=1, le=100), db: Session = Depends(get_db)):
    get_student_or_404(db, student_id)
    items = db.query(RecentActivity).filter(RecentActivity.student_id == student_id).order_by(desc(RecentActivity.created_at)).limit(limit).all()
    return success("Recent activities retrieved", [
        {"activity_id": i.activity_id, "title": i.activity_title, "description": i.activity_description, "order_id": i.order_id, "created_at": i.created_at.isoformat() if i.created_at else None}
        for i in items
    ])


@app.post("/campus-files/upload")
async def upload_campus_file(student_id: int = Form(...), title: str = Form(""), subject: str = Form(""), description: str = Form(""), file: UploadFile = File(...), db: Session = Depends(get_db)):
    get_student_or_404(db, student_id)
    stored_name, size = save_upload(file, CAMPUS_DIR)
    item = CampusFile(
        student_id=student_id,
        file_name=safe_filename(file.filename or stored_name),
        file_path=str(CAMPUS_DIR / stored_name),
        title=title.strip() or safe_filename(file.filename or stored_name),
        subject=subject.strip() or None,
        description=description.strip() or None,
        file_size=size,
    )
    db.add(item)
    save_activity(db, student_id, "Campus file shared", item.title)
    db.commit()
    db.refresh(item)
    return success("Campus file uploaded", {"campus_file_id": item.campus_file_id, "file_name": item.file_name, "title": item.title, "subject": item.subject, "description": item.description, "file_size": item.file_size, "uploaded_at": item.uploaded_at.isoformat() if item.uploaded_at else None})


@app.get("/campus-files")
def list_campus_files(db: Session = Depends(get_db)):
    items = db.query(CampusFile).order_by(desc(CampusFile.uploaded_at)).all()
    return success("Campus files retrieved", [
        {"campus_file_id": i.campus_file_id, "file_name": i.file_name, "title": i.title, "subject": i.subject, "description": i.description, "file_size": i.file_size, "uploaded_at": i.uploaded_at.isoformat() if i.uploaded_at else None}
        for i in items
    ])


@app.get("/campus-files/{campus_file_id}/download")
def download_campus_file(campus_file_id: int, db: Session = Depends(get_db)):
    item = db.query(CampusFile).filter(CampusFile.campus_file_id == campus_file_id).first()
    if not item:
        raise HTTPException(status_code=404, detail="Campus file not found")
    return FileResponse(file_path_or_404(item.file_path), filename=item.file_name)


class FeedbackRequest(BaseModel):
    student_id: int
    category: str = Field(min_length=1, max_length=100)
    rating: int = Field(ge=1, le=5)
    message: str = Field(min_length=1)


@app.post("/feedback")
def submit_feedback(payload: FeedbackRequest, db: Session = Depends(get_db)):
    get_student_or_404(db, payload.student_id)
    item = Feedback(student_id=payload.student_id, category=payload.category.strip(), rating=payload.rating, message=payload.message.strip())
    db.add(item)
    save_activity(db, payload.student_id, "Feedback submitted", payload.category)
    db.commit()
    db.refresh(item)
    return success("Feedback submitted successfully", {"feedback_id": item.feedback_id, "category": item.category, "rating": item.rating, "message": item.message, "created_at": item.created_at.isoformat() if item.created_at else None})


@app.get("/students/{student_id}/feedback")
def get_student_feedback(student_id: int, db: Session = Depends(get_db)):
    get_student_or_404(db, student_id)
    items = db.query(Feedback).filter(Feedback.student_id == student_id).order_by(desc(Feedback.created_at)).all()
    return success("Feedback retrieved", [
        {"feedback_id": i.feedback_id, "category": i.category, "rating": i.rating, "message": i.message, "created_at": i.created_at.isoformat() if i.created_at else None}
        for i in items
    ])


if UPLOAD_DIR.exists():
    app.mount("/uploads", StaticFiles(directory=str(UPLOAD_DIR)), name="uploads")

if FRONTEND_DIR.exists():
    app.mount("/", StaticFiles(directory=str(FRONTEND_DIR), html=True), name="frontend")