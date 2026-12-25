
from sqlalchemy import Boolean, CheckConstraint, ForeignKey, Index, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db.session import Base


class CourseOffering(Base):
    __tablename__ = "course_offerings"

    __table_args__ = (
        UniqueConstraint(
            "class_id",
            "subject_id",
            name="uq_class_subject",
        ),
        CheckConstraint("weekly_periods > 0", name="chk_course_offerings_weekly_periods_positive"),
        Index("ix_course_offerings_faculty_id", "faculty_id"),
        Index("ix_course_offerings_subject_id", "subject_id"),
    )

    id: Mapped[int] = mapped_column(
        Integer,
        primary_key=True,
        index=True,
    )

    class_id: Mapped[int] = mapped_column(
        ForeignKey("classes.id", ondelete="CASCADE"),
        nullable=False,
    )

    subject_id: Mapped[int] = mapped_column(
        ForeignKey("subjects.id", ondelete="CASCADE"),
        nullable=False,
    )

    faculty_id: Mapped[int] = mapped_column(
        ForeignKey("faculty.id", ondelete="RESTRICT"),
        nullable=False,
    )

    weekly_periods: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )

    requires_lab: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        nullable=False,
    )

    # Consecutive periods per session, e.g. 2 for a double-period lab. NULL = use the rule.
    session_length: Mapped[int | None] = mapped_column(
        Integer, nullable=True, default=None
    )

    # Offerings with the same key are one joint class: same faculty, time and room. Each
    # section keeps its own subject code (e.g. EVS306 for one branch and EVS406 for another).
    combined_group: Mapped[str | None] = mapped_column(
        String(60), nullable=True, default=None, index=True
    )

    # Offerings with the same key run in parallel; each student attends one of them.
    elective_basket: Mapped[str | None] = mapped_column(
        String(60), nullable=True, default=None, index=True
    )

    # Students of this section taking the course, when it is not the whole section.
    expected_students: Mapped[int | None] = mapped_column(
        Integer, nullable=True, default=None
    )
