"""The small round badge with a person's initial (goals planned with somebody)."""

from __future__ import annotations

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QPainter

from madhura.ui import fonts, theme

__all__ = ["initial", "paint_person"]


def initial(name: str) -> str:
    """First letter of a person's name, for the badge."""
    name = (name or "").strip()
    return name[:1].upper()


def paint_person(p: QPainter, rect: QRectF, name: str, *, muted: bool = False) -> None:
    """A round badge with the initial of *name*, in the colour that goes with the name."""
    color = QColor(theme.palette().text_subtle) if muted else QColor(theme.project_color(name))
    p.save()
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(theme.with_alpha(color, 0.22))
    p.drawEllipse(rect)
    p.setPen(color)
    p.setFont(fonts.font(max(9, round(rect.height() * 0.56)), 600))
    p.drawText(rect, int(Qt.AlignmentFlag.AlignCenter), initial(name))
    p.restore()
