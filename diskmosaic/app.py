"""DiskMosaic main window (PySide6 / Qt 6)."""
from __future__ import annotations

import datetime
import os
import sys
import threading
from typing import Dict, List, Optional

from PySide6.QtCore import (QAbstractItemModel, QAbstractTableModel, QModelIndex,
                            QSettings, QSize, Qt, QThread, QTimer, Signal)
from PySide6.QtGui import (QAction, QColor, QGuiApplication, QIcon, QImage, QKeySequence,
                           QPainter, QPixmap)
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QCheckBox, QFileDialog, QHBoxLayout,
                               QHeaderView, QLabel, QMainWindow, QMenu, QMessageBox,
                               QProgressBar, QSplitter, QStyle, QStyledItemDelegate,
                               QTableView, QToolBar, QToolButton, QTreeView, QVBoxLayout,
                               QWidget)

from . import actions, macaccess, version_label
from .filetypes import ExtStat, color_map, extension_stats
from .render import draw_highlights, paint_treemap
from .scanner import (DEFAULT_LINUX_SKIP, Node, ScanCancelled, ScanOptions, human_size,
                      remove_node, scan)
from .treemap import TileIndex

APP_NAME = "DiskMosaic"


# ---------------------------------------------------------------- scanning
class ScanWorker(QThread):
    progress = Signal(object, object, str)    # files, bytes, current folder
    done = Signal(object)                     # root Node
    failed = Signal(str)

    def __init__(self, path: str, options: ScanOptions):
        super().__init__()
        self.path = path
        self.options = options
        self.cancel_event = threading.Event()

    def run(self):
        try:
            root = scan(self.path, self.options, progress=self._progress,
                        cancel=self.cancel_event)
        except ScanCancelled:
            self.failed.emit("Scan stopped.")
            return
        except OSError as exc:
            self.failed.emit(f"Couldn't scan {self.path}: {exc.strerror or exc}")
            return
        self.done.emit(root)

    def _progress(self, files, nbytes, folder):
        self.progress.emit(files, nbytes, folder)

    def stop(self):
        self.cancel_event.set()


# ---------------------------------------------------------------- tree model
COLUMNS = ["Name", "Size", "Share of parent", "Items", "Files", "Last change"]
COL_NAME, COL_SIZE, COL_PCT, COL_ITEMS, COL_FILES, COL_MTIME = range(6)
FRACTION_ROLE = Qt.UserRole + 1
NODE_ROLE = Qt.UserRole + 2


class TreeModel(QAbstractItemModel):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.root: Optional[Node] = None
        self.sort_col = COL_SIZE
        self.sort_order = Qt.DescendingOrder
        self.version = 0
        style = QApplication.style()
        self.dir_icon = style.standardIcon(QStyle.SP_DirIcon)
        self.file_icon = style.standardIcon(QStyle.SP_FileIcon)
        self.warn_icon = style.standardIcon(QStyle.SP_MessageBoxWarning)

    def set_root(self, root: Optional[Node]):
        self.beginResetModel()
        self.root = root
        self.version += 1
        self.endResetModel()

    # -- sorting (lazy, per folder) --------------------------------------
    def _kids(self, node: Node) -> List[Node]:
        if node.sortver != self.version:
            key = {
                COL_NAME: lambda n: n.name.casefold(),
                COL_SIZE: lambda n: n.size,
                COL_PCT: lambda n: n.size,
                COL_ITEMS: lambda n: n.items,
                COL_FILES: lambda n: n.files,
                COL_MTIME: lambda n: n.mtime,
            }[self.sort_col]
            node.children.sort(key=key, reverse=self.sort_order == Qt.DescendingOrder)
            for i, c in enumerate(node.children):
                c.row = i
            node.sortver = self.version
        return node.children

    def sort(self, column, order=Qt.AscendingOrder):
        if self.root is None:
            return
        self.layoutAboutToBeChanged.emit()
        old = self.persistentIndexList()
        nodes = [i.internalPointer() for i in old]
        self.sort_col, self.sort_order = column, order
        self.version += 1
        new = [self.index_for(n, i.column()) for n, i in zip(nodes, old)]
        self.changePersistentIndexList(old, new)
        self.layoutChanged.emit()

    # -- Qt model API -----------------------------------------------------
    def index(self, row, column, parent=QModelIndex()):
        if self.root is None:
            return QModelIndex()
        if not parent.isValid():
            return self.createIndex(row, column, self.root) if row == 0 else QModelIndex()
        node: Node = parent.internalPointer()
        kids = self._kids(node)
        if 0 <= row < len(kids):
            return self.createIndex(row, column, kids[row])
        return QModelIndex()

    def parent(self, index):
        if not index.isValid():
            return QModelIndex()
        node: Node = index.internalPointer()
        p = node.parent
        if node is self.root or p is None:
            return QModelIndex()
        if p is self.root:
            return self.createIndex(0, 0, p)
        self._kids(p.parent)
        return self.createIndex(p.row, 0, p)

    def rowCount(self, parent=QModelIndex()):
        if self.root is None:
            return 0
        if not parent.isValid():
            return 1
        if parent.column() > 0:
            return 0
        node: Node = parent.internalPointer()
        return len(node.children) if node.is_dir else 0

    def hasChildren(self, parent=QModelIndex()):
        if not parent.isValid():
            return self.root is not None
        node: Node = parent.internalPointer()
        return bool(node.is_dir and node.children)

    def columnCount(self, parent=QModelIndex()):
        return len(COLUMNS)

    def headerData(self, section, orientation, role=Qt.DisplayRole):
        if orientation == Qt.Horizontal and role == Qt.DisplayRole:
            return COLUMNS[section]
        if orientation == Qt.Horizontal and role == Qt.TextAlignmentRole and section != COL_NAME:
            return int(Qt.AlignRight | Qt.AlignVCenter)
        return None

    def data(self, index, role=Qt.DisplayRole):
        if not index.isValid():
            return None
        node: Node = index.internalPointer()
        col = index.column()
        if role == NODE_ROLE:
            return node
        if role == Qt.DisplayRole:
            if col == COL_NAME:
                return node.name
            if col == COL_SIZE:
                return human_size(node.size)
            if col == COL_PCT:
                return f"{self._fraction(node) * 100:.1f}%"
            if col == COL_ITEMS:
                return f"{node.items:,}" if node.is_dir else ""
            if col == COL_FILES:
                return f"{node.files:,}" if node.is_dir else ""
            if col == COL_MTIME:
                if not node.mtime:
                    return ""
                return datetime.datetime.fromtimestamp(node.mtime).strftime("%Y-%m-%d %H:%M")
        elif role == FRACTION_ROLE:
            return self._fraction(node)
        elif role == Qt.DecorationRole and col == COL_NAME:
            if node.error:
                return self.warn_icon
            return self.dir_icon if node.is_dir else self.file_icon
        elif role == Qt.ToolTipRole:
            tip = node.path()
            if node.error:
                tip += f"\n{node.error}"
            return tip
        elif role == Qt.ForegroundRole and node.error:
            return QColor(140, 140, 140)
        elif role == Qt.TextAlignmentRole and col != COL_NAME:
            return int(Qt.AlignRight | Qt.AlignVCenter)
        return None

    @staticmethod
    def _fraction(node: Node) -> float:
        if node.parent is None:
            return 1.0
        total = node.parent.size
        return node.size / total if total else 0.0

    # -- helpers ------------------------------------------------------------
    def index_for(self, node: Node, column: int = 0) -> QModelIndex:
        if self.root is None or node is None:
            return QModelIndex()
        if node is self.root:
            return self.createIndex(0, column, node)
        if node.parent is None:
            return QModelIndex()  # detached
        chain = []
        n = node
        while n is not None and n is not self.root:
            chain.append(n)
            n = n.parent
        if n is None:
            return QModelIndex()
        for anc in reversed(chain):
            self._kids(anc.parent)
        return self.createIndex(node.row, column, node)

    def remove(self, node: Node):
        parent = node.parent
        if parent is None:
            return
        self._kids(parent)
        pidx = self.index_for(parent)
        self.beginRemoveRows(pidx, node.row, node.row)
        remove_node(node)
        self.endRemoveRows()
        # Totals of every ancestor changed.
        p = parent
        while p is not None:
            i0 = self.index_for(p, COL_SIZE)
            i1 = self.index_for(p, COL_MTIME)
            self.dataChanged.emit(i0, i1)
            p = p.parent


class ShareDelegate(QStyledItemDelegate):
    """Draws the 'share of parent' column as a small bar."""

    def paint(self, painter, option, index):
        frac = index.data(FRACTION_ROLE) or 0.0
        node = index.data(NODE_ROLE)
        if option.state & QStyle.State_Selected:
            painter.fillRect(option.rect, option.palette.highlight())
        r = option.rect.adjusted(4, 4, -4, -4)
        painter.save()
        painter.setPen(Qt.NoPen)
        painter.setBrush(option.palette.mid())
        painter.drawRect(r)
        depth = 0
        n = node
        while n is not None and n.parent is not None:
            depth += 1
            n = n.parent
        hue = (0.58 + 0.13 * depth) % 1.0
        painter.setBrush(QColor.fromHslF(hue, 0.6, 0.5))
        bar = r.adjusted(0, 0, -int(r.width() * (1.0 - frac)), 0)
        painter.drawRect(bar)
        painter.setPen(option.palette.color(option.palette.ColorRole.Text))
        painter.drawText(r, int(Qt.AlignCenter), f"{frac * 100:.1f}%")
        painter.restore()

    def sizeHint(self, option, index):
        return QSize(110, super().sizeHint(option, index).height())


# ---------------------------------------------------------------- extension model
EXT_COLUMNS = ["Extension", "Kind", "Size", "Share", "Files"]


class ExtModel(QAbstractTableModel):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.rows: List[ExtStat] = []
        self.total = 0

    def set_stats(self, stats: List[ExtStat], total: int):
        self.beginResetModel()
        self.rows = list(stats)
        self.total = total
        self.endResetModel()

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.rows)

    def columnCount(self, parent=QModelIndex()):
        return len(EXT_COLUMNS)

    def headerData(self, section, orientation, role=Qt.DisplayRole):
        if orientation == Qt.Horizontal and role == Qt.DisplayRole:
            return EXT_COLUMNS[section]
        return None

    def data(self, index, role=Qt.DisplayRole):
        if not index.isValid():
            return None
        s = self.rows[index.row()]
        col = index.column()
        if role == Qt.DisplayRole:
            return [s.ext or "(none)", s.description, human_size(s.bytes),
                    f"{(s.bytes / self.total * 100) if self.total else 0:.1f}%",
                    f"{s.files:,}"][col]
        if role == Qt.DecorationRole and col == 0:
            return _swatch(s.color)
        if role == Qt.TextAlignmentRole and col >= 2:
            return int(Qt.AlignRight | Qt.AlignVCenter)
        if role == NODE_ROLE:
            return s
        return None

    def sort(self, column, order=Qt.AscendingOrder):
        key = [lambda s: s.ext, lambda s: s.description, lambda s: s.bytes,
               lambda s: s.bytes, lambda s: s.files][column]
        self.layoutAboutToBeChanged.emit()
        self.rows.sort(key=key, reverse=order == Qt.DescendingOrder)
        self.layoutChanged.emit()


_swatches: Dict[tuple, QIcon] = {}


def _swatch(rgb) -> QIcon:
    icon = _swatches.get(rgb)
    if icon is None:
        pm = QPixmap(14, 14)
        pm.fill(QColor(*rgb))
        icon = _swatches[rgb] = QIcon(pm)
    return icon


# ---------------------------------------------------------------- treemap widget
class TreemapView(QWidget):
    nodeClicked = Signal(object)
    nodeDoubleClicked = Signal(object)
    nodeHovered = Signal(object)
    contextRequested = Signal(object, object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMouseTracking(True)
        self.setMinimumHeight(160)
        self.setFocusPolicy(Qt.ClickFocus)
        self.root: Optional[Node] = None
        self.colors: Dict[str, tuple] = {}
        self.image: Optional[QImage] = None
        self.files = []
        self.folders = []
        self.tile_of: Dict[int, object] = {}
        self.index: Optional[TileIndex] = None
        self.selected: Optional[Node] = None
        self.highlight_ext: Optional[str] = None
        self._dirty = True
        self._timer = QTimer(self, singleShot=True, interval=80, timeout=self._rebuild)

    def set_data(self, root: Optional[Node], colors):
        self.root = root
        self.colors = colors
        self.invalidate(now=True)

    def invalidate(self, now: bool = False):
        self._dirty = True
        if now:
            self._rebuild()
        else:
            self._timer.start()

    def _rebuild(self):
        dpr = self.devicePixelRatioF()
        w = max(1, int(self.width() * dpr))
        h = max(1, int(self.height() * dpr))
        img = QImage(w, h, QImage.Format_RGB32)
        if self.root is not None and self.root.size > 0:
            self.files, self.folders = paint_treemap(img, self.root, self.colors)
        else:
            img.fill(QColor(28, 30, 36))
            self.files, self.folders = [], []
        img.setDevicePixelRatio(dpr)
        self.image = img
        self.index = TileIndex(self.files, self.folders, w, h)
        self.tile_of = {id(t.node): t for t in self.folders}
        self.tile_of.update((id(t.node), t) for t in self.files)
        self._dirty = False
        self.update()

    def resizeEvent(self, event):
        self.invalidate()

    def paintEvent(self, event):
        p = QPainter(self)
        if self.image is None:
            self._rebuild()
        p.drawImage(self.rect(), self.image)
        if self.root is None:
            p.setPen(QColor(200, 200, 205))
            p.drawText(self.rect(), int(Qt.AlignCenter),
                       "Choose a folder to scan  (File ▸ Scan Folder…)")
            return
        dpr = self.image.devicePixelRatio()
        p.scale(1.0 / dpr, 1.0 / dpr)
        if self.highlight_ext is not None:
            tiles = [t for t in self.files if t.node.ext == self.highlight_ext]
            draw_highlights(p, tiles, QColor(255, 220, 60), 1.0)
        tile = self._visible_tile(self.selected)
        if tile is not None:
            draw_highlights(p, [tile], QColor(255, 255, 255), 2.0 * dpr)

    def _visible_tile(self, node):
        n = node
        while n is not None:
            t = self.tile_of.get(id(n))
            if t is not None:
                return t
            n = n.parent
        return None

    def _node_at(self, pos):
        dpr = self.image.devicePixelRatio() if self.image else 1.0
        return self.index.hit(pos.x() * dpr, pos.y() * dpr) if self.image else None

    def mousePressEvent(self, event):
        if self.root is None or event.button() != Qt.LeftButton:
            return
        node = self._node_at(event.position())
        if node is not None:
            self.nodeClicked.emit(node)

    def mouseDoubleClickEvent(self, event):
        if self.root is None:
            return
        node = self._node_at(event.position())
        # Zoom one level: the child of the current root on the path to the item.
        while node is not None and node.parent is not self.root:
            node = node.parent
        if node is not None and node.is_dir:
            self.nodeDoubleClicked.emit(node)

    def mouseMoveEvent(self, event):
        if self.root is None or self.image is None:
            return
        node = self._node_at(event.position())
        self.nodeHovered.emit(node)
        if node is not None:
            self.setToolTip(f"{node.path()}\n{human_size(node.size)}")

    def contextMenuEvent(self, event):
        if self.root is None:
            return
        node = self._node_at(event.pos())
        if node is not None:
            self.nodeClicked.emit(node)
            self.contextRequested.emit(node, event.globalPos())

    def select(self, node: Optional[Node]):
        self.selected = node
        self.update()

    def set_highlight_ext(self, ext: Optional[str]):
        self.highlight_ext = ext
        self.update()


# ---------------------------------------------------------------- main window
class MainWindow(QMainWindow):
    def __init__(self, start_path: Optional[str] = None):
        super().__init__()
        self.setWindowTitle(APP_NAME)
        self.setWindowIcon(app_icon())
        self.resize(1200, 820)
        self.settings = QSettings(APP_NAME, APP_NAME)
        self.scan_root: Optional[Node] = None
        self.zoom_root: Optional[Node] = None
        self.worker: Optional[ScanWorker] = None
        self._syncing = False
        self.ext_stats: List[ExtStat] = []
        self.skipped_for_access = 0   # protected folders left out of this scan

        # Views
        self.tree_model = TreeModel(self)
        self.tree = QTreeView()
        self.tree.setModel(self.tree_model)
        self.tree.setUniformRowHeights(True)
        self.tree.setSortingEnabled(True)
        self.tree.sortByColumn(COL_SIZE, Qt.DescendingOrder)
        self.tree.setItemDelegateForColumn(COL_PCT, ShareDelegate(self.tree))
        self.tree.setContextMenuPolicy(Qt.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self._tree_context)
        self.tree.setSelectionMode(QAbstractItemView.SingleSelection)
        hdr = self.tree.header()
        hdr.setStretchLastSection(False)
        hdr.setSectionResizeMode(COL_NAME, QHeaderView.Stretch)
        for c in (COL_SIZE, COL_ITEMS, COL_FILES):
            hdr.resizeSection(c, 90)
        hdr.resizeSection(COL_PCT, 120)
        hdr.resizeSection(COL_MTIME, 130)
        self.tree.selectionModel().currentChanged.connect(self._tree_current_changed)
        self.tree.doubleClicked.connect(self._tree_double_clicked)

        self.ext_model = ExtModel(self)
        self.ext_table = QTableView()
        self.ext_table.setModel(self.ext_model)
        self.ext_table.setSortingEnabled(True)
        self.ext_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.ext_table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.ext_table.verticalHeader().setVisible(False)
        eh = self.ext_table.horizontalHeader()
        eh.setSectionResizeMode(1, QHeaderView.Stretch)
        for col, width in ((0, 90), (2, 80), (3, 60), (4, 70)):
            eh.resizeSection(col, width)
        self.ext_table.selectionModel().currentRowChanged.connect(self._ext_changed)

        self.treemap = TreemapView()
        self.treemap.nodeClicked.connect(self._treemap_clicked)
        self.treemap.nodeDoubleClicked.connect(self.zoom_to)
        self.treemap.nodeHovered.connect(self._hovered)
        self.treemap.contextRequested.connect(self._show_menu)

        self.crumb = QLabel()
        self.crumb.setTextInteractionFlags(Qt.TextSelectableByMouse)
        up_btn = QToolButton()
        up_btn.setText("▲ Up")
        up_btn.clicked.connect(self.zoom_out)
        top_btn = QToolButton()
        top_btn.setText("Whole scan")
        top_btn.clicked.connect(lambda: self.zoom_to(self.scan_root))
        bar = QHBoxLayout()
        bar.setContentsMargins(6, 2, 6, 2)
        bar.addWidget(up_btn)
        bar.addWidget(top_btn)
        bar.addWidget(self.crumb, 1)
        map_box = QWidget()
        lay = QVBoxLayout(map_box)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        lay.addLayout(bar)
        lay.addWidget(self.treemap, 1)

        top = QSplitter(Qt.Horizontal)
        top.addWidget(self.tree)
        top.addWidget(self.ext_table)
        top.setStretchFactor(0, 3)
        top.setStretchFactor(1, 2)
        main = QSplitter(Qt.Vertical)
        main.addWidget(top)
        main.addWidget(map_box)
        main.setStretchFactor(0, 2)
        main.setStretchFactor(1, 3)
        self.setCentralWidget(main)

        # Status bar
        self.status = QLabel("Ready")
        self.progress = QProgressBar()
        self.progress.setRange(0, 0)
        self.progress.setMaximumWidth(160)
        self.progress.hide()
        self.statusBar().addWidget(self.status, 1)
        self.statusBar().addPermanentWidget(self.progress)

        self._build_actions()
        self._update_actions()

        if start_path:
            QTimer.singleShot(0, lambda: self.start_scan(start_path))
        else:
            QTimer.singleShot(0, self.choose_folder)

    # -- actions & menus --------------------------------------------------
    def _build_actions(self):
        st = self.style()

        def act(text, slot, shortcut=None, icon=None):
            a = QAction(text, self)
            if shortcut:
                a.setShortcut(QKeySequence(shortcut))
            if icon is not None:
                a.setIcon(st.standardIcon(icon))
            a.triggered.connect(slot)
            return a

        self.a_open_folder = act("Scan Folder…", self.choose_folder, QKeySequence.Open,
                                 QStyle.SP_DirOpenIcon)
        self.a_rescan = act("Rescan", self.rescan, "F5", QStyle.SP_BrowserReload)
        self.a_rescan.setShortcuts([QKeySequence("F5"), QKeySequence("Ctrl+Shift+R")])
        self.a_stop = act("Stop Scan", self.stop_scan, "Esc", QStyle.SP_BrowserStop)
        self.a_zoom_in = act("Zoom Into Folder", self.zoom_selected, "Ctrl++",
                             QStyle.SP_ArrowDown)
        self.a_zoom_out = act("Zoom Out", self.zoom_out, "Ctrl+-", QStyle.SP_ArrowUp)
        self.a_open = act("Open", lambda: self._do(actions.open_path), "Ctrl+Return")
        self.a_reveal = act(f"Reveal in {actions.file_manager_name()}",
                            lambda: self._do(actions.reveal_path), "Ctrl+R")
        self.a_copy = act("Copy Path", self.copy_path, "Ctrl+Shift+C")
        self.a_trash = act("Move to Trash…", lambda: self.delete_selected(permanent=False),
                           QKeySequence.Delete, QStyle.SP_TrashIcon)
        self.a_trash.setShortcuts([QKeySequence(QKeySequence.Delete), QKeySequence("Ctrl+Backspace")])
        self.a_delete = act("Delete Permanently…", lambda: self.delete_selected(permanent=True),
                            "Shift+Del")
        self.a_clear_hl = act("Clear Type Highlight", self.clear_highlight)

        self.a_one_fs = QAction("Stay on One Filesystem", self, checkable=True)
        self.a_one_fs.setChecked(self.settings.value("one_fs", True, type=bool))
        self.a_one_fs.toggled.connect(lambda v: self.settings.setValue("one_fs", v))
        self.a_alloc = QAction("Count Space Used on Disk (not file length)", self, checkable=True)
        self.a_alloc.setChecked(self.settings.value("alloc", True, type=bool))
        self.a_alloc.toggled.connect(lambda v: self.settings.setValue("alloc", v))

        mb = self.menuBar()
        m = mb.addMenu("&File")
        m.addActions([self.a_open_folder, self.a_rescan, self.a_stop])
        m.addSeparator()
        m.addAction(act("Quit", self.close, QKeySequence.Quit))
        m = mb.addMenu("&Edit")
        m.addActions([self.a_open, self.a_reveal, self.a_copy])
        m.addSeparator()
        m.addActions([self.a_trash, self.a_delete])
        m = mb.addMenu("&View")
        m.addActions([self.a_zoom_in, self.a_zoom_out, self.a_clear_hl])
        m = mb.addMenu("&Scan Options")
        m.addActions([self.a_one_fs, self.a_alloc])
        m = mb.addMenu("&Help")
        if macaccess.IS_MAC:
            m.addAction(act("Full Disk Access…", self.show_full_disk_access))
        m.addAction(act(f"About {APP_NAME}", self.about))

        tb = QToolBar("Main")
        tb.setMovable(False)
        tb.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        tb.addActions([self.a_open_folder, self.a_rescan, self.a_stop])
        tb.addSeparator()
        tb.addActions([self.a_zoom_in, self.a_zoom_out])
        tb.addSeparator()
        tb.addActions([self.a_reveal, self.a_trash])
        self.addToolBar(tb)

    def _update_actions(self):
        scanning = self.worker is not None
        node = self.selected_node()
        has = node is not None and not scanning
        self.a_rescan.setEnabled(self.scan_root is not None and not scanning)
        self.a_stop.setEnabled(scanning)
        self.a_open_folder.setEnabled(not scanning)
        for a in (self.a_open, self.a_reveal, self.a_copy):
            a.setEnabled(has)
        deletable = has and node is not self.scan_root
        self.a_trash.setEnabled(deletable)
        self.a_delete.setEnabled(deletable)
        self.a_zoom_in.setEnabled(has and node.is_dir and node is not self.zoom_root)
        self.a_zoom_out.setEnabled(self.zoom_root is not None and self.zoom_root.parent is not None)

    # -- scanning ----------------------------------------------------------
    def choose_folder(self):
        start = self.settings.value("last_folder", os.path.expanduser("~"))
        path = QFileDialog.getExistingDirectory(self, "Choose a folder to scan", start)
        if path:
            self.start_scan(path)

    def rescan(self):
        if self.scan_root is not None:
            self.start_scan(self.scan_root.path())

    def start_scan(self, path: str):
        if self.worker is not None:
            return
        path = os.path.abspath(os.path.expanduser(path))
        needs_access = self._check_full_disk_access(path)
        if needs_access is None:
            return
        self.settings.setValue("last_folder", path)
        self.skipped_for_access = len(needs_access)
        skip = DEFAULT_LINUX_SKIP if sys.platform.startswith("linux") else []
        opts = ScanOptions(one_filesystem=self.a_one_fs.isChecked(),
                           allocated_size=self.a_alloc.isChecked(), skip_paths=skip,
                           needs_access=needs_access)
        self.worker = ScanWorker(path, opts)
        self.worker.progress.connect(self._scan_progress)
        self.worker.done.connect(self._scan_done)
        self.worker.failed.connect(self._scan_failed)
        self.worker.finished.connect(self._worker_finished)
        self.progress.show()
        self.status.setText(f"Scanning {path}…")
        self.setWindowTitle(f"{APP_NAME} — scanning {path}")
        self.worker.start()
        self._update_actions()

    def stop_scan(self):
        if self.worker is not None:
            self.worker.stop()

    def _scan_progress(self, files, nbytes, folder):
        self.status.setText(f"Scanning… {files:,} files, {human_size(nbytes)}  —  {folder}")

    def _scan_done(self, root: Node):
        self.scan_root = root
        self.tree_model.set_root(root)
        self.ext_stats = extension_stats(root)
        self.ext_model.set_stats(self.ext_stats, root.size)
        self.ext_table.sortByColumn(2, Qt.DescendingOrder)
        self.treemap.highlight_ext = None
        self.zoom_to(root)
        self.tree.expand(self.tree_model.index_for(root))
        self.tree.setCurrentIndex(self.tree_model.index_for(root))
        self.setWindowTitle(f"{APP_NAME} — {root.path()}")
        self._show_totals()

    def _scan_failed(self, message: str):
        self.status.setText(message)
        if self.scan_root is None:
            self.setWindowTitle(APP_NAME)
        else:
            self.setWindowTitle(f"{APP_NAME} — {self.scan_root.path()}")

    def _worker_finished(self):
        self.worker = None
        self.progress.hide()
        self._update_actions()

    def _show_totals(self):
        r = self.scan_root
        if r is None:
            return
        try:
            du = __import__("shutil").disk_usage(r.path())
            free = f"   ·   {human_size(du.free)} free of {human_size(du.total)} on this disk"
        except OSError:
            free = ""
        skipped = ""
        if self.skipped_for_access:
            skipped = (f"   ·   {self.skipped_for_access} protected folders skipped "
                       "(Help ▸ Full Disk Access)")
        self.status.setText(f"{r.path()}: {human_size(r.size)} in {r.files:,} files and "
                            f"{r.dirs:,} folders{free}{skipped}")

    # -- selection sync ----------------------------------------------------
    def selected_node(self) -> Optional[Node]:
        idx = self.tree.currentIndex()
        return idx.data(NODE_ROLE) if idx.isValid() else None

    def _tree_current_changed(self, current, previous):
        if self._syncing:
            return
        node = current.data(NODE_ROLE) if current.isValid() else None
        self.treemap.select(node)
        self._update_actions()

    def _treemap_clicked(self, node: Node):
        self._syncing = True
        try:
            idx = self.tree_model.index_for(node)
            self.tree.setCurrentIndex(idx)
            self.tree.scrollTo(idx)
        finally:
            self._syncing = False
        self.treemap.select(node)
        self._update_actions()

    def _tree_double_clicked(self, index):
        node = index.data(NODE_ROLE)
        if node is not None and node.is_dir:
            self.zoom_to(node)

    def _hovered(self, node):
        if node is not None:
            self.statusBar().showMessage(f"{node.path()}   {human_size(node.size)}", 4000)

    def _ext_changed(self, current, previous):
        s = current.data(NODE_ROLE) if current.isValid() else None
        self.treemap.set_highlight_ext(s.ext if s is not None else None)

    def clear_highlight(self):
        self.ext_table.clearSelection()
        self.ext_table.setCurrentIndex(QModelIndex())
        self.treemap.set_highlight_ext(None)

    # -- zoom --------------------------------------------------------------
    def zoom_to(self, node: Optional[Node]):
        if node is None or not node.is_dir:
            return
        self.zoom_root = node
        self.treemap.set_data(node, color_map(self.ext_stats))
        self.crumb.setText(f"  Showing: {node.path()}   ({human_size(node.size)})")
        self._update_actions()

    def zoom_selected(self):
        node = self.selected_node()
        if node is not None:
            self.zoom_to(node if node.is_dir else node.parent)

    def zoom_out(self):
        if self.zoom_root is not None and self.zoom_root.parent is not None:
            self.zoom_to(self.zoom_root.parent)

    # -- item actions ----------------------------------------------------------
    def _tree_context(self, pos):
        idx = self.tree.indexAt(pos)
        if idx.isValid():
            self.tree.setCurrentIndex(idx)
            self._show_menu(idx.data(NODE_ROLE), self.tree.viewport().mapToGlobal(pos))

    def _show_menu(self, node: Node, global_pos):
        self._update_actions()
        menu = QMenu(self)
        menu.addActions([self.a_open, self.a_reveal, self.a_copy])
        if node.is_dir:
            menu.addAction(self.a_zoom_in)
        menu.addSeparator()
        menu.addActions([self.a_trash, self.a_delete])
        menu.exec(global_pos)

    def _do(self, fn):
        node = self.selected_node()
        if node is not None and not fn(node.path()):
            QMessageBox.warning(self, APP_NAME, f"Couldn't do that for:\n{node.path()}")

    def copy_path(self):
        node = self.selected_node()
        if node is not None:
            QGuiApplication.clipboard().setText(node.path())

    def delete_selected(self, permanent: bool):
        node = self.selected_node()
        if node is None or node is self.scan_root or self.worker is not None:
            return
        path = node.path()
        if actions.is_protected(path):
            QMessageBox.warning(self, APP_NAME, f"{APP_NAME} won't delete this folder:\n{path}")
            return
        what = (f"the folder “{node.name}” ({human_size(node.size)}, {node.files:,} files)"
                if node.is_dir else f"“{node.name}” ({human_size(node.size)})")
        box = QMessageBox(self)
        box.setWindowTitle(APP_NAME)
        if permanent:
            box.setIcon(QMessageBox.Warning)
            box.setText(f"Delete {what} permanently?")
            box.setInformativeText(f"{path}\n\nThis can't be undone.")
            ok = box.addButton("Delete Permanently", QMessageBox.DestructiveRole)
        else:
            box.setIcon(QMessageBox.Question)
            box.setText(f"Move {what} to the Trash?")
            box.setInformativeText(path)
            ok = box.addButton("Move to Trash", QMessageBox.AcceptRole)
        cancel = box.addButton(QMessageBox.Cancel)
        box.setDefaultButton(cancel)
        box.exec()
        if box.clickedButton() is not ok:
            return
        try:
            if permanent:
                actions.delete_permanently(path)
            elif not actions.move_to_trash(path):
                QMessageBox.warning(self, APP_NAME,
                                    f"Couldn't move this to the Trash:\n{path}\n\n"
                                    "Nothing was deleted.")
                return
        except OSError as exc:
            QMessageBox.warning(self, APP_NAME, f"Couldn't delete:\n{path}\n\n{exc}")
            return
        self._forget(node)

    def _forget(self, node: Node):
        parent = node.parent
        # If the treemap is zoomed inside the removed folder, step out of it.
        z = self.zoom_root
        while z is not None and z is not node:
            z = z.parent
        self.tree_model.remove(node)
        self.ext_stats = extension_stats(self.scan_root)
        self.ext_model.set_stats(self.ext_stats, self.scan_root.size)
        self.zoom_to(parent if z is node else self.zoom_root)
        idx = self.tree_model.index_for(parent)
        self.tree.setCurrentIndex(idx)
        self._show_totals()

    # -- macOS Full Disk Access ---------------------------------------------
    def _check_full_disk_access(self, path: str) -> Optional[List[str]]:
        """Folders the scan of *path* should leave alone, or None to cancel.

        On a Mac without Full Disk Access, a scan that reaches protected
        folders (Desktop, Documents, cloud storage, other apps' data...) would
        make macOS ask about each one. Ask once here instead.
        """
        protected = macaccess.protected_inside(path)
        if not protected or macaccess.has_full_disk_access():
            return []
        if self.settings.value("fda_dont_ask", False, type=bool):
            return protected
        choice = self.full_disk_access_dialog(len(protected))
        if choice == "settings":
            macaccess.open_full_disk_access_settings()
            return None
        if choice == "without":
            return protected
        return None

    def full_disk_access_dialog(self, n_protected: int = 0) -> str:
        """Explain Full Disk Access. Returns 'settings', 'without' or 'cancel'."""
        box = QMessageBox(self)
        box.setWindowTitle("Full Disk Access")
        box.setIcon(QMessageBox.Information)
        box.setText("To scan everything, DiskMosaic needs Full Disk Access.")
        where = (f"This scan reaches {n_protected} folders that macOS protects"
                 if n_protected else "Scans of your home folder or disk reach folders macOS protects")
        box.setInformativeText(
            f"{where} (Desktop, Documents, Downloads, iCloud Drive, cloud storage and "
            "other apps' data). Without Full Disk Access, macOS asks about each one "
            "separately.\n\n"
            "Turn on DiskMosaic in System Settings ▸ Privacy & Security ▸ Full Disk "
            "Access, then quit and reopen DiskMosaic when macOS offers. If DiskMosaic "
            "isn't in the list, drag it in from the Finder window that opens.\n\n"
            "Or scan without those folders: they're left alone (no prompts) and "
            "show as needing Full Disk Access.")
        b_settings = box.addButton("Open Full Disk Access Settings", QMessageBox.AcceptRole)
        b_without = box.addButton("Scan Without Them", QMessageBox.ActionRole)
        box.addButton(QMessageBox.Cancel)
        box.setDefaultButton(b_settings)
        dont_ask = QCheckBox("Don't ask again (always scan without them)")
        dont_ask.setChecked(self.settings.value("fda_dont_ask", False, type=bool))
        box.setCheckBox(dont_ask)
        box.exec()
        clicked = box.clickedButton()
        if clicked is b_without:
            self.settings.setValue("fda_dont_ask", dont_ask.isChecked())
            return "without"
        if clicked is b_settings:
            self.settings.setValue("fda_dont_ask", False)
            return "settings"
        return "cancel"

    def show_full_disk_access(self):
        if macaccess.has_full_disk_access():
            QMessageBox.information(self, "Full Disk Access",
                                    "DiskMosaic has Full Disk Access, so it can scan everything "
                                    "without macOS asking about each folder.")
            return
        if self.full_disk_access_dialog() == "settings":
            macaccess.open_full_disk_access_settings()

    def about(self):
        QMessageBox.about(self, APP_NAME,
                          f"<b>{APP_NAME}</b> {version_label()}<br><br>"
                          "See what's filling your disk: a folder tree, a tile map of every "
                          "file colored by type, and a list of file types by size.<br><br>"
                          "Open source under the MIT License: "
                          "<a href='https://github.com/christopher-maunder/diskmosaic'>"
                          "github.com/christopher-maunder/diskmosaic</a><br>"
                          "Includes Qt and Qt for Python (LGPL v3) and Python (PSF License). "
                          "Their licenses are in the app's licenses folder.")

    def closeEvent(self, event):
        if self.worker is not None:
            self.worker.stop()
            self.worker.wait(3000)
        super().closeEvent(event)


def app_icon() -> QIcon:
    """DiskMosaic's own icon: a small mosaic of colored tiles."""
    pm = QPixmap(64, 64)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    tiles = [((4, 4, 34, 34), (64, 140, 230)), ((40, 4, 20, 20), (240, 170, 50)),
             ((40, 26, 20, 12), (90, 200, 120)), ((4, 40, 20, 20), (220, 80, 110)),
             ((26, 40, 34, 20), (150, 110, 220))]
    for (x, y, w, h), rgb in tiles:
        p.fillRect(x, y, w, h, QColor(*rgb))
    p.end()
    return QIcon(pm)


def main(argv: Optional[List[str]] = None) -> int:
    argv = sys.argv if argv is None else argv
    app = QApplication(argv)
    app.setApplicationName(APP_NAME)
    app.setOrganizationName(APP_NAME)
    app.setWindowIcon(app_icon())
    path = argv[1] if len(argv) > 1 else None
    win = MainWindow(path)
    win.show()
    return app.exec()
