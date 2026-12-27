"""FearNote — "If I don't": the user's own words about what skipping something costs them.

Shown inside every reminder (habits, check-ins, nudges, strict mode) and on the running session.
Madhura never writes, suggests or changes this text; without one the note simply isn't there.
"""

from __future__ import annotations

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QPainter, QPaintEvent
from PySide6.QtWidgets import QHBoxLayout, QSizePolicy, QVBoxLayout, QWidget

from madhura.core.models import clean_fear
from madhura.ui import fonts, icons, theme
from madhura.ui.widgets._common import fill_rounded
from madhura.ui.widgets.labels import Label

__all__ = ["FearNote", "FEAR_LABEL", "FEAR_PLACEHOLDER"]

#: The heading above the user's words.
FEAR_LABEL = "If I don't"
#: Placeholder of every field that asks for them.
FEAR_PLACEHOLDER = "What if I don't? In your own words (optional)"

_ICON = 14
_RADIUS = 10.0


class _FlameMark(QWidget):
    """The small flame in front of the text."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedSize(_ICON, _ICON + 4)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)

    def paintEvent(self, _event: QPaintEvent) -> None:  # noqa: N802
        p = QPainter(self)
        pm = icons.pixmap("flame", _ICON, theme.palette().warning, self.devicePixelRatioF())
        p.drawPixmap(0, 2, pm)
        p.end()


class FearNote(QWidget):
    """A soft amber block with the user's words. Hidden while there are none.

    ``compact`` drops the heading and the background (several habits in one panel, the running
    session): one flame and the words.
    """

    def __init__(self, text: str | None = None, parent: QWidget | None = None, *, compact: bool = False, size_px: int = 13) -> None:
        super().__init__(parent)
        self._compact = bool(compact)
        self._text = ""
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Minimum)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        row = QHBoxLayout(self)
        row.setContentsMargins(*((0, 0, 0, 0) if compact else (12, 9, 12, 10)))
        row.setSpacing(6 if compact else 8)
        self.mark = _FlameMark(self)
        row.addWidget(self.mark, 0, Qt.AlignmentFlag.AlignTop)
        texts = QVBoxLayout()
        texts.setContentsMargins(0, 0, 0, 0)
        texts.setSpacing(1)
        self.heading = Label(FEAR_LABEL, "caption", self, tone="warning")
        self.heading.setFont(fonts.font(12, 600))
        self.heading.setVisible(not compact)
        texts.addWidget(self.heading)
        self.words = Label("", "body", self)
        self.words.setFont(fonts.font(12 if compact else size_px, 500))
        self.words.setWordWrap(True)
        self.words.setTextFormat(Qt.TextFormat.PlainText)
        texts.addWidget(self.words)
        row.addLayout(texts, 1)
        self.set_text(text)

    def text(self) -> str:
        """The user's words ("" when there are none)."""
        return self._text

    def set_text(self, text: str | None) -> None:
        """Show *text* exactly as the user wrote it; None / empty hides the note."""
        self._text = clean_fear(text) or ""
        self.words.setText(self._text)
        self.setAccessibleName(f"{FEAR_LABEL}: {self._text}" if self._text else "")
        self.setVisible(bool(self._text))
        self.updateGeometry()

    def paintEvent(self, _event: QPaintEvent) -> None:  # noqa: N802
        if self._compact:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        fill_rounded(p, QRectF(self.rect()), _RADIUS, theme.palette().warning_soft)
        p.end()
