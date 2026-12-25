"""Loading and saving the institution's scheduling rules."""

from sqlalchemy.orm import Session

from app.models import SchedulingRules
from app.scheduling.problem import Rules


def load_rules(db: Session) -> Rules:
    row = db.query(SchedulingRules).order_by(SchedulingRules.id).first()
    return Rules.from_dict(row.values if row else None)


def save_rules(db: Session, rules: Rules, user: str | None) -> Rules:
    row = db.query(SchedulingRules).order_by(SchedulingRules.id).first()
    if row is None:
        row = SchedulingRules(id=1, values=rules.to_dict())
        db.add(row)
    row.values = rules.to_dict()
    row.updated_by = user
    db.commit()
    return rules
