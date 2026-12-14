"""The MCP button (Z 2.19.126.63). Out: an ordinary button with the MCP logo. In: lit green, with a soft green glow that breathes slowly while the bridge is on. The glow is drawn
INSIDE the button's own edge (nothing is resized or moved, so the button never shifts) and its strength is one Qt animation (a QPropertyAnimation of `haze`, 0 to 1), started
when the button turns on and stopped when it turns off or closes. The window turns the bridge on and off; this button only shows it."""
from PySide6.QtCore import Property, QByteArray, QSize, QEasingCurve, QPropertyAnimation, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QPushButton

from functional import core

GLOW_COLOR = '#3fe06a'
PULSE_MS = 2400                                      # one slow breath, in and out
RINGS = 7                                            # how far the glow reaches in from the edge, in pixels
LOGO_OFF = '#1f2328'                                 # dark and heavy when out
LOGO_ON = '#ffffff'
LOGO_SIZE = 72                                       # the picture is drawn 1.5 times bigger so it fills the button (Luis, 2026-12-08)
LOGO_WEIGHT = 36                                     # outline added to the logo's strokes (of 600), so it reads bolder


class McpButton(QPushButton):
    def __init__(self):
        super().__init__('')
        self.setCheckable(True)
        self.setFixedWidth(52)
        self.setToolTip('MCP toggle')
        self.setIconSize(QSize(34, 34))
        self.glow = 0.0
        self.pulse = QPropertyAnimation(self, QByteArray(b'haze'), self)
        self.pulse.setDuration(PULSE_MS)
        self.pulse.setStartValue(0.15)
        self.pulse.setKeyValueAt(0.5, 1.0)
        self.pulse.setEndValue(0.15)
        self.pulse.setEasingCurve(QEasingCurve.InOutSine)
        self.pulse.setLoopCount(-1)
        self.toggled.connect(self.paint_state)
        self.paint_state()

    def get_haze(self):
        return self.glow

    def set_haze(self, value):
        self.glow = value
        self.update()

    haze = Property(float, get_haze, set_haze)

    def logo(self, color):
        """The MCP logo (app_tree/assets/ui/mcp.svg) drawn in one color, with a heavier line."""
        text = core.ui_picture('mcp.svg').read_text(encoding='utf-8').replace('currentColor', color)
        text = text.replace('<svg ', f'<svg stroke="{color}" stroke-width="{LOGO_WEIGHT}" stroke-linejoin="round" ', 1)
        render = QSvgRenderer(QByteArray(text.encode('utf-8')))
        pix = QPixmap(LOGO_SIZE, LOGO_SIZE)
        pix.fill(Qt.transparent)
        painter = QPainter(pix)
        render.render(painter)
        painter.end()
        return QIcon(pix)

    def paint_state(self, _on=None):
        """The look follows the state: lit green and glowing while the bridge is on."""
        on = self.isChecked()
        self.setProperty('mcp', 'on' if on else 'off')
        self.setIcon(self.logo(LOGO_ON if on else LOGO_OFF))
        self.style().unpolish(self)
        self.style().polish(self)
        if on:
            self.pulse.start()
        else:
            self.pulse.stop()
            self.set_haze(0.0)

    def paintEvent(self, event):
        super().paintEvent(event)
        if not self.isChecked() or self.glow <= 0:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        for ring in range(RINGS):
            color = QColor(GLOW_COLOR)
            color.setAlphaF(self.glow * (1 - ring / RINGS) * 0.85)
            painter.setPen(QPen(color, 1))
            painter.drawRoundedRect(self.rect().adjusted(ring, ring, -ring - 1, -ring - 1), 5, 5)
        painter.end()

    def closeEvent(self, event):
        self.pulse.stop()
        super().closeEvent(event)
