"""Shared lightweight tables for read-only lists."""
from dataclasses import dataclass
import html
from PySide6.QtCore import QAbstractTableModel, Qt, QSortFilterProxyModel, QSize, QRectF
from PySide6.QtGui import QColor, QIcon
from PySide6.QtWidgets import QAbstractItemView, QHeaderView, QTableView, QLineEdit, QStyledItemDelegate
from visuals import icon, BLUE


@dataclass(slots=True)
class Row:
    cells: tuple
    value: object = None
    sort: tuple = ()
    symbol: str = ""
    hint: str = ""
    color: str = ""


class RowModel(QAbstractTableModel):
    def __init__(self,parent,headers):
        super().__init__(parent)
        self.headers = headers
        self.rows = []
        self.icons = {}

    def rowCount(self,parent=None):
        return 0 if parent and parent.isValid() else len(self.rows)

    def columnCount(self,parent=None):
        return 0 if parent and parent.isValid() else len(self.headers)

    def headerData(self,section,orientation,role):
        if role==Qt.DisplayRole and orientation==Qt.Horizontal and section<len(self.headers):
            return self.headers[section]

    def data(self,index,role=Qt.DisplayRole):
        if not index.isValid():
            return
        row = self.rows[index.row()]
        col = index.column()
        if role==Qt.DisplayRole:
            return str(row.cells[col])
        if role==Qt.UserRole:
            return row.sort[col] if row.sort else str(row.cells[col]).casefold()
        if role==Qt.ToolTipRole:
            return html.escape(row.hint or str(row.cells[col]))
        if role==Qt.DecorationRole and col==0 and row.symbol:
            key = row.symbol, row.color or BLUE
            if key not in self.icons:
                self.icons[key] = QIcon(icon(*key))
            return self.icons[key]
        if role==Qt.ForegroundRole:
            return QColor((row.color or "#e3edff") if col==0 else "#b8cae4")


class PercentDelegate(QStyledItemDelegate):
    """Keep the original numeric cell sortable and draw a small comparison bar."""
    def __init__(self,parent,warning):
        super().__init__(parent)
        self.warning = warning

    def paint(self,painter,option,index):
        super().paint(painter,option,index)
        value = max(0,min(100,index.data(Qt.UserRole) or 0))
        area = option.rect
        track = QRectF(area.x()+9,area.bottom()-6,area.width()-22,3)
        painter.fillRect(track,QColor("#2b3c58"))
        track.setWidth(track.width()*value/100)
        painter.fillRect(track,QColor("#ffb76a" if self.warning and value>=90 else BLUE))


class Table(QTableView):
    def __init__(self,columns,minimum=205):
        super().__init__()
        self.source = RowModel(self,[label for label,width in columns])
        self.proxy = QSortFilterProxyModel(self)
        self.proxy.setSourceModel(self.source)
        self.proxy.setFilterKeyColumn(-1)
        self.proxy.setFilterCaseSensitivity(Qt.CaseInsensitive)
        self.proxy.setSortRole(Qt.UserRole)
        self.setModel(self.proxy)
        self.setShowGrid(False)
        self.setAlternatingRowColors(True)
        self.setWordWrap(False)
        self.setTextElideMode(Qt.ElideMiddle)
        self.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.setSelectionMode(QAbstractItemView.SingleSelection)
        self.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.setHorizontalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.setIconSize(QSize(18,18))
        self.verticalHeader().hide()
        self.verticalHeader().setDefaultSectionSize(39)
        self.setMinimumHeight(minimum)
        header = self.horizontalHeader()
        header.setMinimumSectionSize(75)
        header.setHighlightSections(False)
        header.setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        for i,(_,width) in enumerate(columns):
            if width:
                self.setColumnWidth(i,width)
                header.setSectionResizeMode(i,QHeaderView.Interactive)
            else:
                header.setSectionResizeMode(i,QHeaderView.Stretch)
        header.setSortIndicator(-1,Qt.AscendingOrder)
        self.setSortingEnabled(True)

    def percentages(self,column,warning=False):
        self.setItemDelegateForColumn(column,PercentDelegate(self,warning))

    def fill(self,rows):
        self.source.beginResetModel()
        self.source.rows = list(rows)
        self.source.endResetModel()
        self.scrollToTop()

    def selected(self):
        rows = self.selectionModel().selectedRows()
        if not rows:
            return None
        index = self.proxy.mapToSource(rows[0])
        return self.source.rows[index.row()].value if index.isValid() else None

    def search(self,placeholder):
        field = QLineEdit()
        field.setClearButtonEnabled(True)
        field.setPlaceholderText(placeholder)
        field.setAccessibleName(placeholder)
        field.textChanged.connect(self.proxy.setFilterFixedString)
        return field
