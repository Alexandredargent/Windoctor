"""Local vector art, chart rendering and shared WinDoctor controls."""
import math
from pathlib import Path
from PySide6.QtCore import Qt, QPointF, QRectF, QSize
from PySide6.QtGui import (QColor, QFont, QIcon, QPainter, QPainterPath,
                           QPen, QLinearGradient, QPixmap, QBrush)
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import (QFrame, QWidget, QLabel, QPushButton, QHBoxLayout,
                               QVBoxLayout, QSizePolicy)

ART = Path(__file__).resolve().parent / "art"
BLUE, PURPLE, GREEN, MUTED = "#58a6ff", "#b197ff", "#50dbb0", "#98a9c2"
ICONS = {
    "gpu": "M5 5h14v14H5Z M9 9h6v6H9Z M9 2v3 M15 2v3 M9 19v3 M15 19v3 M2 9h3 M2 15h3 M19 9h3 M19 15h3",
    "launch": "M5 14l-2-2 4-4h3 M10 19l2 2 4-4v-3 M6 13Q12 2 21 3q1 9-10 15Z M6 18l-3 3 M16 7l1 1-1 1-1-1Z",
    "events": "M4 3h16v18H4Z M8 8h8 M8 12h8 M8 16h4",
    "ideas": "M9 18h6 M10 21h4 M9 15a7 7 0 1 1 6 0 M12 14v-3l2-2 M12 11l-2-2",
    "copy": "M9 9h12v12H9Z M5 15H3V3h12v2",
    "refresh": "M20 6v5h-5 M20 11a8 8 0 1 0-2 6",
    "battery": "M2 6h17v12H2Z M22 10v4 M6 10v4 M10 10v4",
    "alert": "M12 3L2 21h20Z M12 9v5 M12 17v.4",
    "spark": "M10 3Q11 12 19 13 11 14 10 22 9 14 1 13 9 12 10 3Z M19 2v6 M16 5h6",
    "overview": "M3 3h7v7H3z M14 3h7v7h-7z M3 14h7v7H3z M14 14h7v7h-7z",
    "pulse": "M2 12h5l3-9 4 18 3-9h5",
    "scan": "M3 8V5q0-2 2-2h3 M16 3h3q2 0 2 2v3 M21 16v3q0 2-2 2h-3 M8 21H5q-2 0-2-2v-3 M4 12h4l2-4 4 8 2-4h4",
    "history": "M3 11a9 9 0 1 1 2.5 7 M3 5v6h6 M12 7v5l3 2",
    "tool": "M14 4a6 6 0 0 0-2 7L3 20l2 2 9-9a6 6 0 0 0 7-7l-4 4-3-3 4-4a6 6 0 0 0-4 1Z",
    "disk": "M3 13l3-9h12l3 9 M5 13h14q2 0 2 2v3q0 2-2 2H5q-2 0-2-2v-3q0-2 2-2 M6 16.5h1 M10 16.5h1",
    "network": "M2 8q10-9 20 0 M5 12q7-6.5 14 0 M8.5 16q3.5-3.5 7 0 M12 20v-.4",
    "desktop": "M4 3h16q2 0 2 2v10q0 2-2 2H4q-2 0-2-2V5q0-2 2-2 M12 17v4 M7 21h10",
    "clock": "M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0 M12 7v5l3 2",
    "lock": "M5 10h14v11H5z M8 10V7a4 4 0 1 1 8 0v3 M12 14v3",
    "down": "M12 3v17 M5 13l7 7 7-7",
    "up": "M12 21V4 M5 11l7-7 7 7",
    "file": "M5 2h9l5 5v15H5z M14 2v6h5 M9 12h6 M9 16h6",
    "folder": "M2 6q0-2 2-2h5l3 3h8q2 0 2 2v9q0 2-2 2H4q-2 0-2-2Z",
    "check": "M4 12l5 5L20 6",
    "chevron": "M6 9l6 6 6-6",
    "swap": "M3 8h17l-5-5 M21 16H4l5 5",
    "shield": "M12 2l8 3v7q0 6-8 10-8-4-8-10V5Z M8.5 12l2.5 2.5 5-5",
    "arrow": "M5 12h14 M13 6l6 6-6 6",
    "info": "M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0 M12 11v5 M12 7.5v.1",
}


def icon(key, color=MUTED, size=20):
    svg = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">'
           f'<path fill="none" stroke="{color}" stroke-width="1.8" stroke-linecap="round" '
           f'stroke-linejoin="round" d="{ICONS[key]}"/></svg>')
    pix = QPixmap(size * 3, size * 3)
    pix.fill(Qt.transparent)
    paint = QPainter(pix)
    QSvgRenderer(svg.encode()).render(paint)
    paint.end()
    pix.setDevicePixelRatio(3)
    return pix


def glyph(key, color=MUTED, size=20):
    result = QLabel()
    result.setPixmap(icon(key, color, size))
    result.setFixedSize(size, size)
    return result


def text(value, kind="", wrap=False):
    item = QLabel()
    item.setTextFormat(Qt.PlainText)
    item.setObjectName(kind)
    item.setWordWrap(wrap)
    item.setText(value)
    return item


def button(value, func, symbol=None, kind=""):
    item = QPushButton(value)
    item.setObjectName(kind)
    item.setCursor(Qt.PointingHandCursor)
    if symbol:
        item.setIcon(QIcon(icon(symbol, "#ffffff" if kind == "primary" else "#afc8ec")))
        item.setIconSize(QSize(18, 18))
    item.clicked.connect(func)
    return item


def box(parent=None, gap=12, pad=0, row=False):
    layout = QHBoxLayout(parent) if row else QVBoxLayout(parent)
    layout.setContentsMargins(*(pad if isinstance(pad, tuple) else (pad,) * 4))
    layout.setSpacing(gap)
    return layout


def card(layout, pad=20, gap=12):
    panel = QFrame()
    panel.setObjectName("card")
    layout.addWidget(panel)
    return box(panel, gap, pad)


def line(layout):
    bar = QFrame()
    bar.setObjectName("line")
    bar.setFixedHeight(1)
    layout.addWidget(bar)


def title(layout, key, label):
    head = box(row=True, gap=10)
    head.addWidget(glyph(key, BLUE, 21))
    head.addWidget(text(label, "title"))
    head.addStretch()
    layout.addLayout(head)
    return head


def rate(value):
    for unit in ("B/s", "KiB/s", "MiB/s", "GiB/s"):
        if value < 1024 or unit == "GiB/s":
            return f"{value:.0f} {unit}" if unit == "B/s" else f"{value:.1f} {unit}"
        value /= 1024


class Waves(QWidget):
    """Decorative sidebar illustration, unrelated to telemetry."""
    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = self.width(), self.height()
        for i in range(32):
            path = QPainterPath()
            for x in range(-2, w+3, 3):
                t = x / w
                y = .4 + i*.011 + (.12+.15*t)*math.sin(t*7.7 + i*.077) + .08*math.cos(10*t - i*.1)
                if x < 0:
                    path.moveTo(x, h*y)
                else:
                    path.lineTo(x, h*y)
            p.setPen(QPen(QColor(48+2*i, 169-3*i, 255, 158-4*i), 1.05))
            p.drawPath(path)
        p.end()


class Chart(QWidget):
    def __init__(self, network=False):
        super().__init__()
        self.network = network
        self.series = []
        self.hover = None
        self.setMouseTracking(True)
        self.setMinimumHeight(78 if network else 168)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setAccessibleName("Network throughput" if network else "CPU, memory and GPU utilization")

    def mouseMoveEvent(self, e):
        self.hover = e.position().x()
        self.update()

    def leaveEvent(self, e):
        self.hover = None
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        font = QFont("Segoe UI")
        font.setPixelSize(12)
        p.setFont(font)
        x0, top, end = (1, 6, self.width()-2) if self.network else (42, 12, self.width()-16)
        bottom = self.height() - (3 if self.network else 28)
        w, h = end-x0, bottom-top
        samples = self.series
        if not samples or w < 1:
            p.setPen(QColor(MUTED))
            p.drawText(self.rect(),Qt.AlignCenter,"Waiting for readings…")
            p.end()
            return
        scale = max(1024, 1.16*max(max(v[1:]) for v in samples)) if self.network else 100
        span = max(10, samples[-1][0] - samples[0][0])
        for i in range(5):
            y = int(top + h*i/4)
            if not self.network:
                p.setPen(QColor(MUTED))
                p.drawText(0, y+4, f"{100-i*25}%")
            p.setPen(QPen(QColor("#263449"), 1, Qt.DotLine))
            p.drawLine(x0, y, end, y)
        if not self.network:
            for i in range(6):
                x = int(x0+w*i/5)
                p.setPen(QColor(MUTED))
                label = f"{span*(5-i)/5:.0f}s" if i<5 else "Now"
                p.drawText(QRectF(x-19,bottom+8,38,19),Qt.AlignCenter,label)
        coords = [end-w*(samples[-1][0]-s[0])/span for s in samples]
        selected = min(range(len(coords)), key=lambda i: abs(coords[i]-self.hover)) if self.hover is not None else -1
        if selected != -1:
            p.setPen(QColor("#7084a2"))
            p.drawLine(int(coords[selected]),top,int(coords[selected]),bottom)
        colors = [(2,PURPLE),(1,BLUE)]
        if not self.network:
            colors.append((3,GREEN))
        for col, tint in colors:
            # Start a new series after a gap instead of drawing missing values as zero.
            first = next((i+1 for i in reversed(range(len(samples))) if samples[i][col] is None),0)
            points = [QPointF(x, bottom-h*s[col]/scale) for x,s in zip(coords[first:],samples[first:])]
            if not points:
                continue
            path = QPainterPath(points[0])
            for a,b in zip(points,points[1:]):
                mid = (a.x()+b.x())/2
                path.cubicTo(mid,a.y(),mid,b.y(),b.x(),b.y())
            area = QPainterPath(path)
            area.lineTo(end,bottom)
            area.lineTo(coords[first],bottom)
            area.closeSubpath()
            gradient = QLinearGradient(0,top,0,bottom)
            color = QColor(tint)
            color.setAlpha(100)
            gradient.setColorAt(0, color)
            color.setAlpha(4)
            gradient.setColorAt(1, color)
            p.fillPath(area, gradient)
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(QColor(tint),2.1))
            p.drawPath(path)
            if (not self.network or selected != -1) and (selected<0 or selected>=first):
                p.setBrush(QColor(tint))
                p.setPen(Qt.NoPen)
                p.drawEllipse(points[selected-first if selected>=0 else -1],3.7,3.7)
        if selected!=-1:
            t,a,b = samples[selected][:3]
            time = f"{samples[-1][0]-t:.0f}s ago"
            info = f"↓ {rate(a)}    ↑ {rate(b)}" if self.network else f"CPU {a:.1f}%    RAM {b:.1f}%"
            if not self.network and samples[selected][3] is not None:
                info += f"    GPU {samples[selected][3]:.0f}%"
            message = time+"    "+info
            width = p.fontMetrics().horizontalAdvance(message)+24
            left = max(1,min(self.width()-width-1,coords[selected]-width/2))
            rect = QRectF(left,3,width,30)
            p.setPen(QColor("#39526c"))
            p.setBrush(QColor("#0c1421"))
            p.drawRoundedRect(rect,7,7)
            p.setPen(QColor("#ecf5ff"))
            p.drawText(rect,Qt.AlignCenter,message)
        p.end()
