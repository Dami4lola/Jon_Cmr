"""
Per-company key-value settings. The session's company scope picks whose settings these are.
"""
from sqlmodel import Session, select

from ..models.settings import AppSettings


def get_setting_value(session: Session, key: str) -> str | None:
    setting = session.exec(select(AppSettings).where(AppSettings.key == key)).first()
    return setting.value if setting else None


def set_setting_value(session: Session, key: str, value: str) -> None:
    setting = session.exec(select(AppSettings).where(AppSettings.key == key)).first()
    if setting:
        setting.value = value
    else:
        setting = AppSettings(key=key, value=value)
    session.add(setting)
