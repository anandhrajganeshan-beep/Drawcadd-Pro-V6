from PySide6.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QFormLayout, QLineEdit, QDialogButtonBox,
                               QTableWidget, QTableWidgetItem, QPushButton, QApplication, QFileDialog, QWidget, QLabel)
from PySide6.QtGui import QPainter, QPen, QColor
from PySide6.QtCore import Qt, QPointF


class FormDialog(QDialog):
    """fields = [(key, label, default)] -> .values() dict of strings"""
    def __init__(self, parent, title, fields, note=None):
        super().__init__(parent)
        self.setWindowTitle(title)
        lay = QVBoxLayout(self)
        if note:
            lab = QLabel(note); lab.setWordWrap(True); lay.addWidget(lab)
        form = QFormLayout()
        self.edits = {}
        for key, label, default in fields:
            e = QLineEdit(str(default))
            form.addRow(label, e)
            self.edits[key] = e
        lay.addLayout(form)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept); bb.rejected.connect(self.reject)
        lay.addWidget(bb)

    def values(self):
        return {k: e.text().strip() for k, e in self.edits.items()}


class TableDialog(QDialog):
    """Editable table with paste-from-Excel and CSV load. Returns rows of strings."""
    def __init__(self, parent, title, headers, rows=15, fields=None, note=None):
        super().__init__(parent)
        self.setWindowTitle(title); self.resize(520, 560)
        lay = QVBoxLayout(self)
        if note:
            lab = QLabel(note); lab.setWordWrap(True); lay.addWidget(lab)
        self.edits = {}
        if fields:
            form = QFormLayout()
            for key, label, default in fields:
                e = QLineEdit(str(default)); form.addRow(label, e); self.edits[key] = e
            lay.addLayout(form)
        self.table = QTableWidget(rows, len(headers))
        self.table.setHorizontalHeaderLabels(headers)
        lay.addWidget(self.table)
        row = QHBoxLayout()
        for text, fn in (("Paste (Excel)", self.paste), ("Load CSV", self.load_csv), ("+ Rows", self.add_rows)):
            b = QPushButton(text); b.clicked.connect(fn); row.addWidget(b)
        lay.addLayout(row)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept); bb.rejected.connect(self.reject)
        lay.addWidget(bb)

    def _fill(self, rows):
        if len(rows) > self.table.rowCount():
            self.table.setRowCount(len(rows))
        for r, vals in enumerate(rows):
            for c, v in enumerate(vals[: self.table.columnCount()]):
                self.table.setItem(r, c, QTableWidgetItem(v.strip()))

    def paste(self):
        txt = QApplication.clipboard().text()
        rows = [ln.replace(",", "\t").split("\t") for ln in txt.splitlines() if ln.strip()]
        self._fill(rows)

    def load_csv(self):
        path, _ = QFileDialog.getOpenFileName(self, "Load CSV", "", "CSV/TXT (*.csv *.txt)")
        if path:
            rows = []
            with open(path, encoding="utf-8-sig") as f:
                for ln in f:
                    if ln.strip():
                        rows.append(ln.replace(";", ",").strip().split(","))
            self._fill(rows)

    def add_rows(self):
        self.table.setRowCount(self.table.rowCount() + 10)

    def values(self):
        return {k: e.text().strip() for k, e in self.edits.items()}

    def rows(self):
        out = []
        for r in range(self.table.rowCount()):
            vals = []
            for c in range(self.table.columnCount()):
                it = self.table.item(r, c)
                vals.append(it.text().strip() if it else "")
            if any(vals):
                out.append(vals)
        return out


class ProfileDialog(QDialog):
    """Longitudinal profile: ground (cyan) vs formation (yellow)."""
    def __init__(self, parent, rows):
        super().__init__(parent)
        self.setWindowTitle("Longitudinal Profile"); self.resize(900, 420)
        self.rows = [r for r in rows if r["ground"] is not None]

    def paintEvent(self, ev):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(20, 24, 30))
        if len(self.rows) < 2:
            p.setPen(Qt.white); p.drawText(20, 40, "Not enough ground data"); return
        W, H, m = self.width(), self.height(), 50
        chs = [r["ch"] for r in self.rows]
        zs = [r["ground"] for r in self.rows] + [r["formation"] for r in self.rows]
        c0, c1, z0, z1 = min(chs), max(chs), min(zs) - 1, max(zs) + 1
        X = lambda c: m + (c - c0) / ((c1 - c0) or 1) * (W - 2 * m)
        Y = lambda z: H - m - (z - z0) / ((z1 - z0) or 1) * (H - 2 * m)
        p.setPen(QPen(QColor(90, 90, 90), 1))
        for r in self.rows:
            p.drawLine(QPointF(X(r["ch"]), m), QPointF(X(r["ch"]), H - m))
            p.setPen(QColor(200, 200, 200)); p.drawText(int(X(r["ch"])) - 12, H - m + 14, f"{r['ch']:.0f}")
            p.setPen(QPen(QColor(90, 90, 90), 1))
        for key, col in (("ground", QColor(0, 220, 255)), ("formation", QColor(255, 220, 0))):
            p.setPen(QPen(col, 2))
            for a, b in zip(self.rows[:-1], self.rows[1:]):
                p.drawLine(QPointF(X(a["ch"]), Y(a[key])), QPointF(X(b["ch"]), Y(b[key])))
        p.setPen(QColor(0, 220, 255)); p.drawText(m, 20, "Ground RL")
        p.setPen(QColor(255, 220, 0)); p.drawText(m + 100, 20, "Formation RL")
        p.setPen(QColor(200, 200, 200)); p.drawText(10, int(Y(z0 + 1)), f"{z0 + 1:.1f}"); p.drawText(10, int(Y(z1 - 1)), f"{z1 - 1:.1f}")


class LadderTableDialog(TableDialog):
    """FMB ladder table: ROW, L1, L2, C, R1, R2 - any number of chains (base lines)."""
    def __init__(self, parent, forward=False):
        self.forward = forward
        note = ("Type the ladder in READING ORDER (start station first): station, chainages with offsets, "
                "(chain length in brackets), next station ... One chain after another. L1 = left point no., "
                "L2 = left offset, R1 = right offset, R2 = right point no. A station name closes the "
                "previous line and starts the next. For each line you give the direction (angle or click)."
                ) if forward else None
        super().__init__(parent, "FMB ladder table - reading order (option 2)" if forward else
                         "FMB ladder table (multiple chains)", ["ROW", "L1", "L2", "C", "R1", "R2"], 30,
                         None,
                         note or
                         "Type the ladder exactly as printed on the FMB sheet (top to bottom). It is read BOTTOM-UP: "
                         "start letter, chainages with offsets, chain length (brackets allowed), end letter. "
                         "A junction letter written once ends one chain and starts the next (A-B, B-C). "
                         "Two letters in a row = new chain starts at the second letter. Put every column of "
                         "the sheet one above the other. L1 = left label, L2 = left offset, C = chainage, "
                         "R1 = right offset, R2 = right label. 'line' in an offset cell = point on the chain line.")
        self.resize(640, 640)
        row = QHBoxLayout()
        for text, fn in (("Load Excel (.xlsx)", self.load_xlsx), ("Example", self.example), ("Clear", self.clear_all)):
            b = QPushButton(text)
            b.clicked.connect(fn)
            row.addWidget(b)
        lay = self.layout()
        lay.insertLayout(lay.count() - 1, row)

    def _fill(self, rows):
        rows = [r for r in rows if any(str(c).strip() for c in r)]
        if rows and str(rows[0][0]).strip().upper() == "ROW":
            rows = rows[1:]
        fixed = []
        for i, r in enumerate(rows, 1):
            r = [str(c).strip() for c in r]
            if len(r) == 5:
                r = [str(i)] + r
            fixed.append((r + [""] * 6)[:6])
        self.table.clearContents()
        super()._fill(fixed)

    def load_xlsx(self):
        path, _ = QFileDialog.getOpenFileName(self, "Load ladder Excel", "", "Excel (*.xlsx *.xlsm)")
        if not path:
            return
        import openpyxl
        wb = openpyxl.load_workbook(path, data_only=True, read_only=True)
        rows = []
        for r in wb.active.iter_rows(values_only=True):
            vals = ["" if v is None else (str(int(v)) if isinstance(v, float) and v == int(v) else str(v))
                    for v in r[:6]]
            if any(vals):
                rows.append(vals)
        self._fill(rows)

    def example(self):
        from avmkcad.core import fmb
        self._fill(fmb.example_rows_forward() if self.forward else fmb.example_rows())

    def clear_all(self):
        self.table.clearContents()

    def fmb_rows(self):
        """Rows for fmb.parse(): (L1, L2, C, R1, R2)."""
        return [tuple(r[1:6]) for r in self.rows()]
