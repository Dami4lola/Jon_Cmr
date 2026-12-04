"""
Sequential document numbers such as INV-2026-0007 and EST-2026-0012.
"""
import re

from sqlmodel import Session, select


def next_document_number(session: Session, number_column, prefix: str, floor: int = 1) -> str:
    """
    The next number after the highest one already issued under prefix.

    Only numbers of the exact form PREFIX + digits count. A hand-typed invoice number
    such as INV-2026-12A is skipped instead of crashing every later invoice, and the
    comparison is numeric, so INV-2026-10000 sorts after INV-2026-9999.
    """
    pattern = re.compile(rf"^{re.escape(prefix)}(\d+)$")
    issued = session.exec(select(number_column).where(number_column.startswith(prefix))).all()
    highest = max(
        (int(match.group(1)) for value in issued if (match := pattern.match(value))),
        default=0,
    )
    return f"{prefix}{max(highest + 1, floor):04d}"
