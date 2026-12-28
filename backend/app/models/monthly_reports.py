"""Private report designs and expiring snapshots. No writes to source tables."""
from datetime import datetime

from sqlalchemy import JSON, Column, DateTime, Integer, String, UniqueConstraint

from app.models.database import Base


class MonthlyTemplate(Base):
    __tablename__ = "monthly_templates"
    __table_args__ = (
        UniqueConstraint("owner_id", "category_code", "name", name="uq_monthly_template"),
        {"sqlite_autoincrement": True},
    )

    id = Column(Integer, primary_key=True)
    owner_id = Column(Integer, nullable=False)
    category_code = Column(String(50), nullable=False)
    name = Column(String(80), nullable=False)
    version = Column(Integer, nullable=False)
    design = Column(JSON, nullable=False)


class MonthlyRun(Base):
    __tablename__ = "monthly_runs"

    id = Column(String(32), primary_key=True)
    owner_id = Column(Integer, nullable=False)
    category_code = Column(String(50), nullable=False)
    created_at = Column(DateTime, nullable=False, index=True, default=datetime.utcnow)
    status = Column(String(16), nullable=False)
    result = Column(JSON, nullable=True)
    error = Column(String(300), nullable=True)
