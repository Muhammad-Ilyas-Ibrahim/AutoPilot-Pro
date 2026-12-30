"""Visual flow canvas: nodes, connectors, interaction and auto-layout."""
from __future__ import annotations

import math
from typing import Dict, List, Optional, Tuple

from PyQt5.QtCore import QLineF, QPointF, QRectF, Qt, QTimer, pyqtSignal
from PyQt5.QtGui import (QColor, QFont, QFontMetrics, QPainter, QPainterPath, QPen,
                         QPolygonF)
from PyQt5.QtWidgets import (QGraphicsItem, QGraphicsObject, QGraphicsPathItem, QGraphicsScene,
                             QGraphicsView)

from ..core.action import get_action
from ..core.workflow import Node, Workflow, new_id
from . import icons, theme
from .theme import mix

CARD_W, CARD_H = 236, 62
PILL_W, PILL_H = 150, 46
GRID = 20
PORT_R = 6


def node_size(cls) -> Tuple[float, float]:
    return (PILL_W, PILL_H) if cls and cls.shape == "pill" else (CARD_W, CARD_H)


def port_tone(cls, port: str) -> str:
    if cls is None:
        return "neutral"
    if port in ("true", "changed") or (port == cls.success_port and port not in ("again",)):
        return "success"
    if port in ("false", "timeout", "exhausted") or port == cls.failure_port:
        return "danger"
    return "accent"


# ====================================================================== node
class NodeItem(QGraphicsObject):
    def __init__(self, node: Node, scene_ref: "FlowScene"):
        super().__init__()
        self.node = node
        self.fs = scene_ref
        self.cls = get_action(node.type)
        self.w, self.h = node_size(self.cls)
        self.state = ""
        self.hover = False
        self.hover_port: Optional[str] = None
        self.setFlags(QGraphicsItem.ItemIsMovable | QGraphicsItem.ItemIsSelectable |
                      QGraphicsItem.ItemSendsGeometryChanges)
        self.setAcceptHoverEvents(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setPos(node.x, node.y)
        self.setZValue(2)
        self._moved = False

    # ---------------------------------------------------------- geometry
    def boundingRect(self) -> QRectF:
        return QRectF(-self.w / 2 - 14, -self.h / 2 - 14, self.w + 28, self.h + 44)

    def body(self) -> QRectF:
        return QRectF(-self.w / 2, -self.h / 2, self.w, self.h)

    def shape(self) -> QPainterPath:
        p = QPainterPath()
        p.addRoundedRect(self.body().adjusted(-4, -4, 4, 10), 10, 10)
        return p

    def outputs(self):
        return self.cls.outputs if self.cls else []

    def expanded(self) -> bool:
        """Spread all outputs (with labels) or show a single centred primary output."""
        outs = self.outputs()
        if len(outs) <= 1:
            return False
        if self.cls.branching:
            return True
        primary = self.cls.success_port
        return any(self.fs.workflow.edge_from(self.node.id, p) for p, _ in outs if p != primary)

    def output_pos(self, port: str) -> QPointF:
        outs = self.outputs()
        n = len(outs)
        idx = next((i for i, (p, _) in enumerate(outs) if p == port), 0)
        span = self.w * 0.56
        if n <= 1:
            x = 0.0
        elif not self.expanded():
            x = 0.0 if port == self.cls.success_port else span / 2
        else:
            x = -span / 2 + span * idx / (n - 1)
        return self.mapToScene(QPointF(x, self.h / 2))

    def input_pos(self) -> QPointF:
        return self.mapToScene(QPointF(0, -self.h / 2))

    def port_at(self, scene_pos: QPointF) -> Optional[str]:
        for port, _ in self.outputs():
            if QLineF(self.output_pos(port), scene_pos).length() <= 13:
                return port
        return None

    # ------------------------------------------------------------ events
    def itemChange(self, change, value):
        if change == QGraphicsItem.ItemPositionHasChanged:
            self.node.x, self.node.y = self.pos().x(), self.pos().y()
            self._moved = True
            self.fs.update_edges_for(self.node.id)
        elif change == QGraphicsItem.ItemSelectedHasChanged:
            self.setZValue(3 if value else 2)
        return super().itemChange(change, value)

    def hoverEnterEvent(self, e):
        self.hover = True
        self.update()

    def hoverMoveEvent(self, e):
        hp = self.port_at(e.scenePos())
        if hp != self.hover_port:
            self.hover_port = hp
            self.setCursor(Qt.CrossCursor if hp else Qt.PointingHandCursor)
            self.update()

    def hoverLeaveEvent(self, e):
        self.hover = False
        self.hover_port = None
        self.update()

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            port = self.port_at(e.scenePos())
            if port:
                self.fs.begin_connect(self, port, e.scenePos())
                e.accept()
                return
            if self._kebab_rect().contains(e.pos()) and self.cls and self.cls.shape != "pill":
                self.setSelected(True)
                self.fs.node_menu_requested.emit(self.node.id, e.screenPos())
                e.accept()
                return
        self._moved = False
        super().mousePressEvent(e)

    def mouseReleaseEvent(self, e):
        super().mouseReleaseEvent(e)
        if self._moved:
            self._moved = False
            self.fs.snap_selected()
            self.fs.model_changed.emit("move")

    def mouseDoubleClickEvent(self, e):
        self.fs.node_rename_requested.emit(self.node.id)

    def contextMenuEvent(self, e):
        if not self.isSelected():
            self.scene().clearSelection()
            self.setSelected(True)
        self.fs.node_menu_requested.emit(self.node.id, e.screenPos())

    def _kebab_rect(self) -> QRectF:
        b = self.body()
        return QRectF(b.right() - 28, b.top() + 8, 22, b.height() - 16)

    def set_state(self, state: str):
        self.state = state
        self.update()

    # ------------------------------------------------------------- paint
    def paint(self, p: QPainter, option, widget=None):
        pal = theme.palette()
        p.setRenderHint(QPainter.Antialiasing)
        color = QColor(self.cls.color if self.cls else "#888888")
        b = self.body()
        selected = self.isSelected()
        pill = self.cls is not None and self.cls.shape == "pill"
        radius = 9

        # soft shadow
        p.setPen(Qt.NoPen)
        for i, a in enumerate((16, 10, 6)):
            c = QColor(pal.shadow)
            c.setAlpha(a if not pal.dark else a * 3)
            p.setBrush(c)
            p.drawRoundedRect(b.adjusted(-i, -i + 2, i, i + 3), radius + i, radius + i)

        # running glow
        if self.state == "running":
            phase = self.fs.phase
            g = QColor(pal.accent)
            g.setAlpha(int(70 + 60 * math.sin(phase)))
            p.setPen(QPen(g, 6))
            p.setBrush(Qt.NoBrush)
            p.drawRoundedRect(b.adjusted(-3, -3, 3, 3), radius + 3, radius + 3)

        fill = QColor(mix(color.name(), pal.surface, 0.88 if not pal.dark else 0.80))
        border = QColor(mix(color.name(), pal.surface, 0.40 if not pal.dark else 0.35))
        if self.state == "success":
            border = QColor(pal.success)
        elif self.state == "failure":
            border = QColor(pal.danger)
        pen = QPen(border, 1.4)
        if selected:
            pen = QPen(QColor(pal.accent), 2.2)
        if not self.node.enabled:
            pen.setStyle(Qt.DashLine)
            p.setOpacity(0.55)
        p.setPen(pen)
        p.setBrush(fill)
        p.drawRoundedRect(b, radius, radius)
        if selected:
            ring = QColor(pal.accent)
            ring.setAlpha(45)
            p.setPen(QPen(ring, 5))
            p.setBrush(Qt.NoBrush)
            p.drawRoundedRect(b.adjusted(-3.5, -3.5, 3.5, 3.5), radius + 3, radius + 3)

        icon_name = self.cls.icon if self.cls else "box"
        title = self.node.title or (self.cls.name if self.cls else self.node.type)
        if pill:
            f = theme.font(15, QFont.DemiBold)
            fm = QFontMetrics(f)
            tw = fm.horizontalAdvance(title)
            total = 24 + 10 + tw
            x0 = -total / 2
            icons.render(p, icon_name if icon_name != "stop" else "stop-circle",
                         QRectF(x0, -12, 24, 24), color.name(), 2.2)
            p.setFont(f)
            p.setPen(QColor(pal.text))
            p.drawText(QRectF(x0 + 34, b.top(), tw + 4, b.height()), Qt.AlignVCenter | Qt.AlignLeft, title)
        else:
            d = 36
            ir = QRectF(b.left() + 13, -d / 2, d, d)
            p.setPen(Qt.NoPen)
            p.setBrush(color)
            p.drawRoundedRect(ir, 10, 10)
            s = 20
            icons.render(p, icon_name, QRectF(ir.center().x() - s / 2, ir.center().y() - s / 2, s, s), "#FFFFFF", 2.0)
            tx = ir.right() + 12
            tw = b.right() - 30 - tx
            f = theme.font(14, QFont.DemiBold)
            p.setFont(f)
            p.setPen(QColor(pal.text))
            fm = QFontMetrics(f)
            p.drawText(QRectF(tx, b.top() + 10, tw, 20), Qt.AlignLeft | Qt.AlignVCenter,
                       fm.elidedText(title, Qt.ElideRight, int(tw)))
            sub = self.cls.summary(self.cls.with_defaults(self.node.params)) if self.cls else "Unknown action"
            f2 = theme.font(12)
            p.setFont(f2)
            p.setPen(QColor(pal.text_muted))
            p.drawText(QRectF(tx, b.top() + 31, tw, 18), Qt.AlignLeft | Qt.AlignVCenter,
                       QFontMetrics(f2).elidedText(sub, Qt.ElideRight, int(tw)))
            icons.render(p, "dots-v", self._kebab_rect().adjusted(2, 6, -2, -6), pal.text_muted)

        p.setOpacity(1.0)
        self._paint_state_badge(p, b)
        self._paint_ports(p, b)

    def _paint_state_badge(self, p, b):
        if self.state not in ("success", "failure", "running", "skipped"):
            return
        pal = theme.palette()
        r = QRectF(b.right() - 9, b.top() - 9, 18, 18)
        if self.state == "running":
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(pal.surface))
            p.drawEllipse(r)
            pen = QPen(QColor(pal.accent), 2.4)
            pen.setCapStyle(Qt.RoundCap)
            p.setPen(pen)
            start = int(-self.fs.phase * 60 * 16) % (360 * 16)
            p.drawArc(r.adjusted(2.5, 2.5, -2.5, -2.5), start, 260 * 16)
            return
        name = {"success": "check-circle", "failure": "x-circle", "skipped": "info-circle"}[self.state]
        col = {"success": pal.success, "failure": pal.danger, "skipped": pal.text_subtle}[self.state]
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(pal.surface))
        p.drawEllipse(r.adjusted(-1, -1, 1, 1))
        icons.render(p, name, r, col)

    def _paint_ports(self, p, b):
        pal = theme.palette()
        outs = self.outputs()
        show = self.hover or self.isSelected() or self.fs.connecting is not None
        # input port
        if self.cls and self.cls.type_id != "start" and (show or self.fs.connecting is not None):
            c = QPointF(0, b.top())
            p.setPen(QPen(QColor(pal.border_strong), 1.5))
            p.setBrush(QColor(pal.surface))
            p.drawEllipse(c, 4.5, 4.5)
        expanded = self.expanded()
        primary = self.cls.success_port if self.cls else ""
        for port, lab in outs:
            secondary_hidden = len(outs) > 1 and not expanded and port != primary
            if secondary_hidden and not show:
                continue
            pos = self.mapFromScene(self.output_pos(port))
            tone = port_tone(self.cls, port)
            col = {"success": pal.success, "danger": pal.danger, "accent": pal.accent}.get(tone, pal.text_muted)
            connected = self.fs.workflow.edge_from(self.node.id, port) is not None
            if lab and (expanded or secondary_hidden):
                f = theme.font(12, QFont.DemiBold)
                fm = QFontMetrics(f)
                w = fm.horizontalAdvance(lab) + 18
                pr = QRectF(pos.x() - w / 2, pos.y() + 5, w, 21)
                p.setPen(QPen(QColor(mix(col, pal.surface, 0.55)), 1))
                p.setBrush(QColor(mix(col, pal.surface, 0.86 if not pal.dark else 0.75)))
                p.drawRoundedRect(pr, 10.5, 10.5)
                p.setFont(f)
                p.setPen(QColor(mix(col, pal.text, 0.35)))
                p.drawText(pr, Qt.AlignCenter, lab)
            if show or not connected:
                hot = self.hover_port == port
                rr = PORT_R + (1.5 if hot else 0)
                p.setPen(QPen(QColor(col if (hot or show) else pal.border_strong), 1.8))
                p.setBrush(QColor(col) if hot else QColor(pal.surface))
                p.drawEllipse(pos, rr - 1.5, rr - 1.5)


# ====================================================================== edge
def rounded_path(points: List[QPointF], radius: float = 10) -> QPainterPath:
    path = QPainterPath(points[0])
    for i in range(1, len(points) - 1):
        p0, p1, p2 = points[i - 1], points[i], points[i + 1]
        d1 = QLineF(p1, p0).length()
        d2 = QLineF(p1, p2).length()
        r = min(radius, d1 / 2, d2 / 2)
        if r < 0.5:
            path.lineTo(p1)
            continue
        a = QLineF(p1, p0).pointAt(r / d1) if d1 else p1
        c = QLineF(p1, p2).pointAt(r / d2) if d2 else p1
        path.lineTo(a)
        path.quadTo(p1, c)
    path.lineTo(points[-1])
    return path


class EdgeItem(QGraphicsPathItem):
    def __init__(self, edge, src: NodeItem, dst: NodeItem, fs: "FlowScene"):
        super().__init__()
        self.edge, self.src, self.dst, self.fs = edge, src, dst, fs
        self.setFlags(QGraphicsItem.ItemIsSelectable)
        self.setAcceptHoverEvents(True)
        self.setZValue(1)
        self.hover = False
        self.active = False
        self.update_path()

    def update_path(self):
        s = self.src.output_pos(self.edge.port)
        t = self.dst.input_pos()
        multi = self.src.expanded()
        lead = 30 if multi else 14
        pts: List[QPointF]
        if t.y() - s.y() >= lead + 18:
            mid = s.y() + max(lead, (t.y() - s.y()) / 2)
            if multi:
                mid = max(mid, s.y() + lead)
            if abs(s.x() - t.x()) < 1.5:
                pts = [s, t]
            else:
                pts = [s, QPointF(s.x(), mid), QPointF(t.x(), mid), t]
        else:
            # route around the side for upward / loop-back connections
            sr, dr = self.src.sceneBoundingRect(), self.dst.sceneBoundingRect()
            go_left = s.x() < self.src.scenePos().x() - 1
            if go_left:
                side = min(sr.left(), dr.left()) - 26
            else:
                side = max(sr.right(), dr.right()) + 26
            pts = [s, QPointF(s.x(), s.y() + lead), QPointF(side, s.y() + lead),
                   QPointF(side, t.y() - 22), QPointF(t.x(), t.y() - 22), t]
        self._end_dir = QLineF(pts[-2], pts[-1])
        path = rounded_path(pts, 12)
        self.setPath(path)

    def shape(self):
        from PyQt5.QtGui import QPainterPathStroker
        st = QPainterPathStroker()
        st.setWidth(12)
        return st.createStroke(self.path())

    def boundingRect(self):
        return super().boundingRect().adjusted(-8, -8, 8, 8)

    def hoverEnterEvent(self, e):
        self.hover = True
        self.update()

    def hoverLeaveEvent(self, e):
        self.hover = False
        self.update()

    def contextMenuEvent(self, e):
        self.fs.edge_menu_requested.emit(self.edge.id, e.screenPos())

    def paint(self, p: QPainter, option, widget=None):
        pal = theme.palette()
        p.setRenderHint(QPainter.Antialiasing)
        tone = port_tone(self.src.cls, self.edge.port) if self.src.expanded() else "neutral"
        base = mix(pal.text_muted, pal.canvas, 0.25)
        if tone == "danger":
            base = mix(pal.danger, pal.text_muted, 0.45)
        col = QColor(base)
        width = 1.8
        if self.isSelected() or self.hover:
            col, width = QColor(pal.accent), 2.4
        if self.active:
            col, width = QColor(pal.accent), 2.6
        pen = QPen(col, width)
        pen.setCapStyle(Qt.RoundCap)
        pen.setJoinStyle(Qt.RoundJoin)
        if self.edge.port in ("again",):
            pen.setStyle(Qt.DashLine)
            pen.setDashPattern([4, 3])
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)
        p.drawPath(self.path())
        # arrow head
        line = self._end_dir
        if line.length() > 0.1:
            ang = math.atan2(line.dy(), line.dx())
            tip = line.p2()
            size = 7.5
            a1 = QPointF(tip.x() - size * math.cos(ang - 0.45), tip.y() - size * math.sin(ang - 0.45))
            a2 = QPointF(tip.x() - size * math.cos(ang + 0.45), tip.y() - size * math.sin(ang + 0.45))
            p.setPen(Qt.NoPen)
            p.setBrush(col)
            p.drawPolygon(QPolygonF([tip, a1, a2]))


# ===================================================================== scene
class FlowScene(QGraphicsScene):
    model_changed = pyqtSignal(str)                 # reason
    node_selected = pyqtSignal(object)              # node id or None
    node_menu_requested = pyqtSignal(str, object)   # node id, QPoint
    edge_menu_requested = pyqtSignal(str, object)
    node_rename_requested = pyqtSignal(str)
    connect_to_empty = pyqtSignal(str, str, object, object)   # src id, port, scene pos, screen pos

    def __init__(self, workflow: Workflow, settings=None):
        super().__init__()
        self.workflow = workflow
        self.settings = settings or {}
        self.items_by_id: Dict[str, NodeItem] = {}
        self.edges: List[EdgeItem] = []
        self.connecting = None       # (NodeItem, port)
        self._temp: Optional[QGraphicsPathItem] = None
        self.phase = 0.0
        self._timer = QTimer(self)
        self._timer.setInterval(45)
        self._timer.timeout.connect(self._tick)
        self.setSceneRect(-5000, -5000, 10000, 10000)
        self.selectionChanged.connect(self._on_selection)
        self.rebuild()

    # ----------------------------------------------------------- build
    def rebuild(self):
        sel = [i.node.id for i in self.selectedItems() if isinstance(i, NodeItem)]
        self.blockSignals(True)
        self.clear()
        self.items_by_id.clear()
        self.edges.clear()
        self._temp = None
        for n in self.workflow.nodes.values():
            it = NodeItem(n, self)
            self.addItem(it)
            self.items_by_id[n.id] = it
        for e in self.workflow.edges:
            self._add_edge_item(e)
        for nid in sel:
            if nid in self.items_by_id:
                self.items_by_id[nid].setSelected(True)
        self.blockSignals(False)
        self._on_selection()

    def set_workflow(self, wf: Workflow):
        self.workflow = wf
        self.rebuild()

    def _add_edge_item(self, e):
        s, t = self.items_by_id.get(e.source), self.items_by_id.get(e.target)
        if s and t:
            it = EdgeItem(e, s, t, self)
            self.addItem(it)
            self.edges.append(it)

    def update_edges_for(self, node_id: str):
        for e in self.edges:
            if e.edge.source == node_id or e.edge.target == node_id:
                e.prepareGeometryChange()
                e.update_path()

    def refresh_node(self, node_id: str):
        it = self.items_by_id.get(node_id)
        if it:
            it.update()

    # ------------------------------------------------------- background
    def drawBackground(self, p: QPainter, rect: QRectF):
        pal = theme.palette()
        p.fillRect(rect, QColor(pal.canvas))
        if not self.settings.get("show_grid", True):
            return
        minor = QColor(pal.grid)
        left = int(math.floor(rect.left() / GRID) * GRID)
        top = int(math.floor(rect.top() / GRID) * GRID)
        lines = []
        x = left
        while x < rect.right():
            lines.append(QLineF(x, rect.top(), x, rect.bottom()))
            x += GRID
        y = top
        while y < rect.bottom():
            lines.append(QLineF(rect.left(), y, rect.right(), y))
            y += GRID
        p.setPen(QPen(minor, 0))
        p.drawLines(lines)

    # ---------------------------------------------------------- selection
    def _on_selection(self):
        nodes = [i for i in self.selectedItems() if isinstance(i, NodeItem)]
        self.node_selected.emit(nodes[0].node.id if len(nodes) == 1 else None)

    def selected_node_ids(self) -> List[str]:
        return [i.node.id for i in self.selectedItems() if isinstance(i, NodeItem)]

    def select_node(self, node_id: str):
        self.clearSelection()
        it = self.items_by_id.get(node_id)
        if it:
            it.setSelected(True)

    # ------------------------------------------------------------ connect
    def begin_connect(self, item: NodeItem, port: str, pos: QPointF):
        self.connecting = (item, port)
        self._temp = QGraphicsPathItem()
        pen = QPen(QColor(theme.palette().accent), 2, Qt.DashLine)
        self._temp.setPen(pen)
        self._temp.setZValue(10)
        self.addItem(self._temp)
        self._update_temp(pos)
        for it in self.items_by_id.values():
            it.update()

    def _update_temp(self, pos: QPointF):
        item, port = self.connecting
        s = item.output_pos(port)
        path = QPainterPath(s)
        mid = (s.y() + pos.y()) / 2
        path.cubicTo(QPointF(s.x(), max(mid, s.y() + 40)), QPointF(pos.x(), min(mid, pos.y() - 40)), pos)
        self._temp.setPath(path)

    def mouseMoveEvent(self, e):
        if self.connecting:
            self._update_temp(e.scenePos())
            return
        super().mouseMoveEvent(e)

    def mouseReleaseEvent(self, e):
        if self.connecting:
            item, port = self.connecting
            target = None
            for it in self.items(e.scenePos()):
                if isinstance(it, NodeItem) and it is not item:
                    target = it
                    break
            self.connecting = None
            if self._temp:
                self.removeItem(self._temp)
                self._temp = None
            for it in self.items_by_id.values():
                it.update()
            if target and target.node.type != "start":
                self.connect_nodes(item.node.id, port, target.node.id)
            elif target is None:
                self.connect_to_empty.emit(item.node.id, port, e.scenePos(), e.screenPos())
            return
        super().mouseReleaseEvent(e)

    def connect_nodes(self, src: str, port: str, dst: str):
        if self.workflow.connect(src, port, dst):
            self._sync_edges()
            self.model_changed.emit("connect")

    def _sync_edges(self):
        for e in self.edges:
            self.removeItem(e)
        self.edges.clear()
        for e in self.workflow.edges:
            self._add_edge_item(e)
        for it in self.items_by_id.values():
            it.update()

    def delete_edge(self, edge_id: str):
        self.workflow.disconnect(edge_id)
        self._sync_edges()
        self.model_changed.emit("disconnect")

    # ---------------------------------------------------------- node ops
    def add_node(self, type_id: str, pos: QPointF = None, after: Optional[str] = None,
                 port: Optional[str] = None, params: Optional[dict] = None) -> Optional[str]:
        cls = get_action(type_id)
        if not cls:
            return None
        node = Node(id=new_id("n_"), type=type_id, title=cls.name, params=cls.defaults())
        t_eng, m_eng = self.settings.get("default_type_engine"), self.settings.get("default_mouse_engine")
        from ..services import input_control as ic
        t_eng = t_eng if t_eng and ic.available(t_eng) else None   # e.g. PyDirectInput on macOS
        m_eng = m_eng if m_eng and ic.available(m_eng) else None
        if type_id == "type_text" and t_eng:
            node.params["engine"] = t_eng
        elif type_id in ("find_widget", "mouse") and m_eng:
            node.params["engine"] = m_eng
        elif type_id == "hotkey" and t_eng in ("pyautogui", "pydirectinput"):
            node.params["engine"] = t_eng
        if params:
            node.params.update(params)
        wf = self.workflow
        if after and after in wf.nodes:
            src = wf.nodes[after]
            scls = get_action(src.type)
            port = port or (scls.success_port if scls and scls.outputs else None)
            si = self.items_by_id[after]
            if pos is None:
                p0 = si.output_pos(port) if port else si.scenePos()
                pos = QPointF(p0.x() if port else si.scenePos().x(), si.scenePos().y() + 120)
        if pos is None:
            pos = QPointF(0, 0)
        node.x, node.y = self._snap(pos.x()), self._snap(pos.y())
        wf.add_node(node)
        if after and port:
            existing = wf.edge_from(after, port)
            old_target = existing.target if existing else None
            wf.connect(after, port, node.id)
            if old_target and cls.outputs:
                wf.connect(node.id, cls.success_port, old_target)
                self._push_down(old_target, node.y, 120)
        it = NodeItem(node, self)
        self.addItem(it)
        self.items_by_id[node.id] = it
        self._sync_edges()
        self.clearSelection()
        it.setSelected(True)
        self.model_changed.emit("add")
        return node.id

    def _push_down(self, start_id: str, above_y: float, dy: float):
        """Shift nodes at/after start (reachable, lower on canvas) down to make room."""
        seen, stack = set(), [start_id]
        while stack:
            nid = stack.pop()
            if nid in seen:
                continue
            seen.add(nid)
            n = self.workflow.nodes.get(nid)
            if n is None or n.y < above_y - 1:
                continue
            for e in self.workflow.edges:
                if e.source == nid:
                    stack.append(e.target)
        for nid in seen:
            n = self.workflow.nodes.get(nid)
            if n and n.y >= above_y - 1:
                it = self.items_by_id.get(nid)
                if it:
                    it.setPos(it.pos().x(), it.pos().y() + dy)

    def delete_nodes(self, ids: List[str]):
        changed = False
        for nid in ids:
            n = self.workflow.nodes.get(nid)
            if not n or n.type == "start":
                continue
            # heal the chain: predecessor -> successor when node had one in / one primary out
            cls = get_action(n.type)
            incoming = self.workflow.incoming(nid)
            nxt = self.workflow.edge_from(nid, cls.success_port) if cls and cls.outputs else None
            self.workflow.remove_node(nid)
            if nxt and len(incoming) == 1 and nxt.target != incoming[0].source:
                self.workflow.connect(incoming[0].source, incoming[0].port, nxt.target)
            it = self.items_by_id.pop(nid, None)
            if it:
                self.removeItem(it)
            changed = True
        if changed:
            self._sync_edges()
            self.model_changed.emit("delete")

    def delete_selected(self):
        edges = [i.edge.id for i in self.selectedItems() if isinstance(i, EdgeItem)]
        nodes = self.selected_node_ids()
        for eid in edges:
            self.workflow.disconnect(eid)
        if nodes:
            self.delete_nodes(nodes)
        elif edges:
            self._sync_edges()
            self.model_changed.emit("disconnect")

    def duplicate_nodes(self, ids: List[str]):
        import copy
        new_ids = {}
        for nid in ids:
            n = self.workflow.nodes.get(nid)
            if not n or n.type == "start":
                continue
            c = Node(id=new_id("n_"), type=n.type, title=n.title, params=copy.deepcopy(n.params),
                     x=n.x + 40, y=n.y + 40, enabled=n.enabled, note=n.note)
            self.workflow.add_node(c)
            new_ids[nid] = c.id
        for e in list(self.workflow.edges):
            if e.source in new_ids and e.target in new_ids:
                self.workflow.connect(new_ids[e.source], e.port, new_ids[e.target])
        self.rebuild()
        self.clearSelection()
        for v in new_ids.values():
            self.items_by_id[v].setSelected(True)
        if new_ids:
            self.model_changed.emit("duplicate")

    # ------------------------------------------------------------ grid
    def _snap(self, v: float) -> float:
        if self.settings.get("snap_to_grid", True):
            return round(v / (GRID / 2)) * (GRID / 2)
        return v

    def snap_selected(self):
        if not self.settings.get("snap_to_grid", True):
            return
        for it in self.selectedItems():
            if isinstance(it, NodeItem):
                it.setPos(self._snap(it.pos().x()), self._snap(it.pos().y()))

    # ------------------------------------------------------------ states
    def set_node_state(self, node_id: str, state: str):
        it = self.items_by_id.get(node_id)
        if it:
            it.set_state(state)
        if state == "running":
            for e in self.edges:
                e.active = e.edge.target == node_id and self.items_by_id.get(e.edge.source) is not None \
                    and self.items_by_id[e.edge.source].state in ("success", "failure")
                e.update()
        running = any(i.state == "running" for i in self.items_by_id.values())
        if running and not self._timer.isActive():
            self._timer.start()
        elif not running:
            self._timer.stop()

    def clear_states(self):
        for it in self.items_by_id.values():
            it.state = ""
            it.update()
        for e in self.edges:
            e.active = False
            e.update()
        self._timer.stop()

    def _tick(self):
        self.phase += 0.25
        for it in self.items_by_id.values():
            if it.state == "running":
                it.update()

    # ------------------------------------------------------------ layout
    def auto_layout(self):
        wf = self.workflow
        start = wf.start_node()
        if not start:
            return
        out: Dict[str, List[Tuple[int, int, str]]] = {nid: [] for nid in wf.nodes}
        for e in wf.edges:
            cls = get_action(wf.nodes[e.source].type)
            ports = [p for p, _ in (cls.outputs if cls else [])]
            idx = ports.index(e.port) if e.port in ports else 0
            out[e.source].append((idx, len(ports), e.target))
        for k in out:
            out[k].sort()
            # spread children only across the ports that are actually connected
            used = sorted({idx for idx, _, _ in out[k]})
            out[k] = [(used.index(idx), len(used), v) for idx, _, v in out[k]]
        # DFS to find back edges + discovery order
        order, back, state = [], set(), {}

        def dfs(u):
            state[u] = 1
            order.append(u)
            for _, _, v in out[u]:
                if state.get(v) == 1:
                    back.add((u, v))
                elif v not in state:
                    dfs(v)
            state[u] = 2
        import sys
        sys.setrecursionlimit(max(1000, len(wf.nodes) * 4))
        dfs(start.id)
        # longest-path depth on forward edges (Kahn)
        indeg = {n: 0 for n in order}
        for u in order:
            for _, _, v in out[u]:
                if (u, v) not in back and v in indeg:
                    indeg[v] += 1
        depth = {n: 0 for n in order}
        queue = [n for n in order if indeg[n] == 0]
        while queue:
            u = queue.pop(0)
            for _, _, v in out[u]:
                if (u, v) in back or v not in indeg:
                    continue
                depth[v] = max(depth[v], depth[u] + 1)
                indeg[v] -= 1
                if indeg[v] == 0:
                    queue.append(v)
        xs: Dict[str, float] = {}
        H_SPACING, V_SPACING = 270, 112
        layers: Dict[int, List[str]] = {}
        for n in order:
            layers.setdefault(depth[n], []).append(n)
        parents: Dict[str, List[Tuple[str, int, int]]] = {n: [] for n in order}
        for u in order:
            for idx, cnt, v in out[u]:
                if (u, v) not in back and v in parents:
                    parents[v].append((u, idx, cnt))
        for d in sorted(layers):
            nodes = layers[d]
            pref = {}
            for n in nodes:
                ps = parents[n]
                if not ps:
                    pref[n] = 0.0
                    continue
                vals = []
                for u, idx, cnt in ps:
                    off = (idx - (cnt - 1) / 2) * H_SPACING if cnt > 1 else 0
                    vals.append(xs.get(u, 0) + off)
                pref[n] = sum(vals) / len(vals)
            nodes.sort(key=lambda n: pref[n])
            placed = []
            for n in nodes:
                x = pref[n]
                if placed and x < placed[-1] + H_SPACING:
                    x = placed[-1] + H_SPACING
                placed.append(x)
                xs[n] = x
            # recentre the layer around its preferred mean
            if len(nodes) > 1:
                shift = (sum(pref[n] for n in nodes) - sum(xs[n] for n in nodes)) / len(nodes)
                for n in nodes:
                    xs[n] += shift
        stray = [n for n in wf.nodes if n not in depth]
        right = max(xs.values()) if xs else 0
        for i, n in enumerate(stray):
            xs[n] = right + H_SPACING * 1.4
            depth[n] = i
        for nid, it in self.items_by_id.items():
            it.setPos(self._snap(xs.get(nid, 0)), self._snap(depth.get(nid, 0) * V_SPACING))
        self.model_changed.emit("layout")


# ====================================================================== view
class FlowView(QGraphicsView):
    zoom_changed = pyqtSignal(int)
    image_dropped = pyqtSignal(str, object)     # file path, scene pos

    def __init__(self, scene: FlowScene):
        super().__init__(scene)
        self.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing | QPainter.SmoothPixmapTransform)
        self.setViewportUpdateMode(QGraphicsView.SmartViewportUpdate)
        self.setTransformationAnchor(QGraphicsView.AnchorUnderMouse)
        self.setResizeAnchor(QGraphicsView.AnchorViewCenter)
        self.setDragMode(QGraphicsView.RubberBandDrag)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setFrameShape(QGraphicsView.NoFrame)
        self.setAcceptDrops(True)
        self._pan = None
        self._space = False
        self.pan_mode = False
        self._zoom = 1.0

    @property
    def zoom(self) -> float:
        return self._zoom

    def set_zoom(self, z: float, anchor_center: bool = False):
        z = max(0.25, min(2.5, z))
        factor = z / self._zoom
        if anchor_center:
            old = self.transformationAnchor()
            self.setTransformationAnchor(QGraphicsView.AnchorViewCenter)
            self.scale(factor, factor)
            self.setTransformationAnchor(old)
        else:
            self.scale(factor, factor)
        self._zoom = z
        self.zoom_changed.emit(int(round(z * 100)))

    def wheelEvent(self, e):
        # Wheel zooms around the cursor (node-editor convention); Shift+wheel pans sideways.
        if e.modifiers() & Qt.ShiftModifier:
            d = e.angleDelta().y() or e.angleDelta().x()
            self.horizontalScrollBar().setValue(self.horizontalScrollBar().value() - d)
            return
        steps = e.angleDelta().y() / 120
        self.set_zoom(self._zoom * (1.12 ** steps))

    def fit_all(self):
        sc: FlowScene = self.scene()
        items = list(sc.items_by_id.values())
        if not items:
            return
        r = items[0].sceneBoundingRect()
        for it in items[1:]:
            r = r.united(it.sceneBoundingRect())
        r = r.adjusted(-60, -50, 60, 60)
        vw, vh = self.viewport().width(), self.viewport().height()
        z = min(vw / max(1, r.width()), vh / max(1, r.height()), 1.0)
        self.resetTransform()
        self._zoom = 1.0
        self.set_zoom(max(0.35, z), anchor_center=True)
        self.centerOn(r.center())

    def set_pan_mode(self, on: bool):
        self.pan_mode = on
        self.setDragMode(QGraphicsView.ScrollHandDrag if on else QGraphicsView.RubberBandDrag)

    def mousePressEvent(self, e):
        if e.button() == Qt.MiddleButton or (e.button() == Qt.LeftButton and (self._space or self.pan_mode)
                                            and not self.itemAt(e.pos())):
            self._pan = e.pos()
            self.viewport().setCursor(Qt.ClosedHandCursor)
            e.accept()
            return
        super().mousePressEvent(e)

    def mouseMoveEvent(self, e):
        if self._pan is not None:
            d = e.pos() - self._pan
            self._pan = e.pos()
            self.horizontalScrollBar().setValue(self.horizontalScrollBar().value() - d.x())
            self.verticalScrollBar().setValue(self.verticalScrollBar().value() - d.y())
            return
        super().mouseMoveEvent(e)

    def mouseReleaseEvent(self, e):
        if self._pan is not None:
            self._pan = None
            self.viewport().setCursor(Qt.OpenHandCursor if self.pan_mode else Qt.ArrowCursor)
            return
        super().mouseReleaseEvent(e)

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Space and not e.isAutoRepeat():
            self._space = True
            self.viewport().setCursor(Qt.OpenHandCursor)
        elif e.key() in (Qt.Key_Delete, Qt.Key_Backspace):
            self.scene().delete_selected()
        else:
            super().keyPressEvent(e)

    def keyReleaseEvent(self, e):
        if e.key() == Qt.Key_Space and not e.isAutoRepeat():
            self._space = False
            self.viewport().setCursor(Qt.ArrowCursor)
        super().keyReleaseEvent(e)

    # drag & drop image files → Find Widget nodes
    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dragMoveEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dropEvent(self, e):
        for url in e.mimeData().urls():
            f = url.toLocalFile()
            if f.lower().endswith((".png", ".jpg", ".jpeg", ".bmp")):
                self.image_dropped.emit(f, self.mapToScene(e.pos()))
        e.acceptProposedAction()
