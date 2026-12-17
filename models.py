from sqlalchemy import (
    BigInteger,
    Boolean,
    Column,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import relationship

from database import Base


class Student(Base):
    __tablename__ = "students"

    student_id = Column(Integer, primary_key=True, index=True)
    student_name = Column(String(150), nullable=False)
    roll_number = Column(String(50), nullable=False)
    department = Column(String(100), nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    documents = relationship("Document", back_populates="student", cascade="all, delete-orphan")
    orders = relationship("PrintOrder", back_populates="student", cascade="all, delete-orphan")
    feedback = relationship("Feedback", back_populates="student", cascade="all, delete-orphan")
    campus_files = relationship("CampusFile", back_populates="student", cascade="all, delete-orphan")
    temporary_files = relationship("TemporaryVault", back_populates="student", cascade="all, delete-orphan")
    activities = relationship("RecentActivity", back_populates="student", cascade="all, delete-orphan")


class Document(Base):
    __tablename__ = "documents"

    document_id = Column(Integer, primary_key=True, index=True)
    student_id = Column(Integer, ForeignKey("students.student_id", ondelete="CASCADE"), nullable=False)
    file_name = Column(String(255), nullable=False)
    file_path = Column(Text, nullable=False)
    file_type = Column(String(20))
    file_size = Column(BigInteger)
    page_count = Column(Integer, default=1)
    document_status = Column(String(50), default="Uploaded")
    uploaded_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    student = relationship("Student", back_populates="documents")
    orders = relationship("PrintOrder", back_populates="document")


class PrintOrder(Base):
    __tablename__ = "print_orders"

    order_id = Column(Integer, primary_key=True, index=True)
    order_code = Column(String(50), unique=True, index=True, nullable=True)
    tracking_id = Column(String(50), unique=True, index=True, nullable=False)
    student_id = Column(Integer, ForeignKey("students.student_id", ondelete="CASCADE"), nullable=False)
    document_id = Column(Integer, ForeignKey("documents.document_id", ondelete="CASCADE"), nullable=False)

    print_type = Column(String(50), nullable=False)
    copies = Column(Integer, default=1, nullable=False)
    selected_pages = Column(JSONB)
    pages = Column(Integer, default=1, nullable=False)
    print_sides = Column(String(30), default="Single-sided")
    orientation = Column(String(20), default="Portrait")
    paper_size = Column(String(20), default="A4", nullable=False)
    pages_per_sheet = Column(Integer, default=1, nullable=False)
    margins = Column(String(30), default="Default", nullable=False)
    scale = Column(String(30), default="Default", nullable=False)
    scale_percent = Column(Integer, default=100, nullable=False)
    headers_footers = Column(Boolean, default=True, nullable=False)
    background_graphics = Column(Boolean, default=False, nullable=False)
    print_quality = Column(String(20), default="Standard", nullable=False)
    collate_copies = Column(Boolean, default=True, nullable=False)
    stapling = Column(String(30), default="None", nullable=False)
    binding = Column(String(30), default="None", nullable=False)
    notes = Column(Text, default="")
    status = Column(String(50), default="Order Placed", nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    student = relationship("Student", back_populates="orders")
    document = relationship("Document", back_populates="orders")
    print_settings = relationship(
        "PrintSetting",
        back_populates="order",
        uselist=False,
        cascade="all, delete-orphan",
        foreign_keys="[PrintSetting.order_id]",
    )
    qr_pass = relationship("QRPass", back_populates="order", uselist=False, cascade="all, delete-orphan")
    cost_estimate = relationship("CostEstimate", back_populates="order", uselist=False, cascade="all, delete-orphan")


class PrintSetting(Base):
    __tablename__ = "print_settings"

    setting_id = Column(Integer, primary_key=True, index=True)
    tracking_id = Column(
        String(50),
        ForeignKey("print_orders.tracking_id", ondelete="CASCADE"),
        unique=True,
        index=True,
        nullable=False,
    )
    order_id = Column(
        Integer,
        ForeignKey("print_orders.order_id", ondelete="CASCADE"),
        unique=True,
        index=True,
        nullable=False,
    )

    print_type = Column(String(50), nullable=False)
    copies = Column(Integer, default=1, nullable=False)
    pages = Column(Integer, default=1, nullable=False)
    selected_pages = Column(JSONB)
    print_sides = Column(String(30), default="Single-sided", nullable=False)
    orientation = Column(String(20), default="Portrait", nullable=False)
    paper_size = Column(String(20), default="A4", nullable=False)
    pages_per_sheet = Column(Integer, default=1, nullable=False)
    margins = Column(String(30), default="Default", nullable=False)
    scale = Column(String(30), default="Default", nullable=False)
    scale_percent = Column(Integer, default=100, nullable=False)
    headers_footers = Column(Boolean, default=True, nullable=False)
    background_graphics = Column(Boolean, default=False, nullable=False)
    print_quality = Column(String(20), default="Standard", nullable=False)
    collate_copies = Column(Boolean, default=True, nullable=False)
    stapling = Column(String(30), default="None", nullable=False)
    binding = Column(String(30), default="None", nullable=False)
    notes = Column(Text, default="")
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)

    order = relationship(
        "PrintOrder",
        back_populates="print_settings",
        foreign_keys=[order_id],
    )


class CostEstimate(Base):
    __tablename__ = "cost_estimates"

    estimate_id = Column(Integer, primary_key=True, index=True)
    order_id = Column(Integer, ForeignKey("print_orders.order_id", ondelete="CASCADE"), unique=True, nullable=False)
    cost_per_page = Column(Numeric(10, 2), nullable=False)
    total_pages = Column(Integer, nullable=False)
    copies = Column(Integer, nullable=False)
    total_cost = Column(Numeric(10, 2), nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    order = relationship("PrintOrder", back_populates="cost_estimate")


class QRPass(Base):
    __tablename__ = "qr_passes"

    pass_id = Column(Integer, primary_key=True, index=True)
    order_id = Column(Integer, ForeignKey("print_orders.order_id", ondelete="CASCADE"), unique=True, nullable=False)
    pass_token = Column(String(64), unique=True, index=True, nullable=False)
    qr_payload = Column(Text, nullable=False)
    qr_image_path = Column(Text)
    pass_status = Column(String(20), default="Active", nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    order = relationship("PrintOrder", back_populates="qr_pass")


class RecentActivity(Base):
    __tablename__ = "recent_activities"

    activity_id = Column(Integer, primary_key=True, index=True)
    student_id = Column(Integer, ForeignKey("students.student_id", ondelete="CASCADE"), nullable=False)
    order_id = Column(Integer, ForeignKey("print_orders.order_id", ondelete="SET NULL"), nullable=True)
    activity_title = Column(String(150), nullable=False)
    activity_description = Column(Text)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    student = relationship("Student", back_populates="activities")


class Feedback(Base):
    __tablename__ = "feedback"

    feedback_id = Column(Integer, primary_key=True, index=True)
    student_id = Column(Integer, ForeignKey("students.student_id", ondelete="CASCADE"), nullable=False)
    category = Column(String(100), nullable=False)
    rating = Column(Integer, nullable=False)
    message = Column(Text, nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    student = relationship("Student", back_populates="feedback")


class CampusFile(Base):
    __tablename__ = "campus_files"

    campus_file_id = Column(Integer, primary_key=True, index=True)
    student_id = Column(Integer, ForeignKey("students.student_id", ondelete="CASCADE"), nullable=False)
    file_name = Column(String(255), nullable=False)
    file_path = Column(Text, nullable=False)
    title = Column(String(255))
    subject = Column(String(100))
    description = Column(Text)
    file_size = Column(BigInteger)
    uploaded_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    student = relationship("Student", back_populates="campus_files")


class TemporaryVault(Base):
    __tablename__ = "temporary_vault"

    vault_id = Column(Integer, primary_key=True, index=True)
    student_id = Column(Integer, ForeignKey("students.student_id", ondelete="CASCADE"), nullable=False)
    file_name = Column(String(255), nullable=False)
    file_path = Column(Text, nullable=False)
    file_size = Column(BigInteger)
    saved_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    expires_at = Column(DateTime(timezone=True), nullable=False)

    student = relationship("Student", back_populates="temporary_files")