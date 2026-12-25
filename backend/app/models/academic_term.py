from datetime import date

from sqlalchemy import JSON, Boolean, CheckConstraint, Date, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.db.session import Base


class AcademicTerm(Base):
    """A teaching term with real dates, so reports can count classes that took place."""

    __tablename__ = "academic_terms"
    __table_args__ = (
        CheckConstraint("start_date < end_date", name="chk_academic_terms_dates"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    name: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    start_date: Mapped[date] = mapped_column(Date, nullable=False)
    end_date: Mapped[date] = mapped_column(Date, nullable=False)
    holidays: Mapped[list | None] = mapped_column(JSON, nullable=True)  # ISO dates
    is_current: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
