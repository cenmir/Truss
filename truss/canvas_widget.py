"""
Canvas widget for drawing and manipulating nodes
"""

import math
from enum import Enum, auto
from PyQt6.QtWidgets import QWidget
from PyQt6.QtCore import Qt, QPointF, pyqtSignal
from PyQt6.QtGui import QPainter, QPen, QBrush, QColor, QMouseEvent, QWheelEvent, QTransform


class Mode(Enum):
    NORMAL = auto()
    DRAW = auto()
    CONNECT = auto()


class Node:
    def __init__(self, x: float, y: float, node_id: int):
        self.x = x
        self.y = y
        self.node_id = node_id
        self.radius = 6
        self.selected = False
        self.marked_for_connect = False  # Cyan marking in connectivity mode

    def contains_point(self, x: float, y: float, extra_margin: float = 5) -> bool:
        return ((x - self.x) ** 2 + (y - self.y) ** 2) <= (self.radius + extra_margin) ** 2

    def move_to(self, x: float, y: float):
        self.x = x
        self.y = y


class CanvasWidget(QWidget):
    # Signals
    node_count_changed = pyqtSignal(int)
    connection_count_changed = pyqtSignal(int)
    selection_changed = pyqtSignal(bool)  # True if a node is selected
    mode_changed = pyqtSignal(Mode)
    grid_toggled = pyqtSignal(bool)  # Emitted when grid visibility changes
    displacements_changed = pyqtSignal(bool)  # True if displacements available

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(400, 300)
        self.setMouseTracking(True)

        # State
        self.nodes: list[Node] = []
        self.connections: list[tuple[int, int]] = []
        self.mode = Mode.NORMAL
        self.selected_nodes: set[int] = set()  # Multi-selection
        self.dragging = False
        self.drag_start_positions: dict[int, tuple[float, float]] = {}  # For group drag

        # Selection box state
        self.selection_box_start: QPointF | None = None
        self.selection_box_end: QPointF | None = None
        self.nodes_in_selection_box: set[int] = set()  # Preview of nodes in box

        # Connectivity mode state
        self.connect_first_node: int | None = None
        self.hovered_edge: tuple[int, int] | None = None
        self.hovered_node: int | None = None

        # Draw mode state
        self.draw_source_node: int | None = None  # Node to draw from
        self.mouse_pos: QPointF | None = None  # Current mouse position for preview

        # Grid settings
        self.show_grid = False
        self.snap_to_grid = False
        self.grid_size = 20  # pixels

        # Displacement field
        self.displacements: list[tuple[float, float]] | None = None  # (dx, dy) per node
        self.original_positions: list[tuple[float, float]] | None = None  # Store original positions
        self.displacement_scale = 0.0  # Current scale factor
        self.show_undeformed = False  # Show original structure

        # View transformation (zoom and pan)
        self.zoom_level = 1.0
        self.pan_offset = QPointF(0, 0)
        self.panning = False
        self.pan_start: QPointF | None = None
        self.pan_start_offset: QPointF | None = None

        # Make canvas focusable
        self.setFocusPolicy(Qt.FocusPolicy.ClickFocus)

        # Appearance
        self.setStyleSheet("background-color: white;")

    def set_mode(self, mode: Mode):
        # Clear previous state
        for idx in self.selected_nodes:
            if idx < len(self.nodes):
                self.nodes[idx].selected = False
        self.selected_nodes.clear()
        self.selection_changed.emit(False)

        if self.connect_first_node is not None:
            self.nodes[self.connect_first_node].marked_for_connect = False
            self.connect_first_node = None

        # Clear draw mode state
        self.draw_source_node = None
        self.mouse_pos = None

        # Clear selection box state
        self.selection_box_start = None
        self.selection_box_end = None
        self.nodes_in_selection_box.clear()

        self.hovered_edge = None
        self.hovered_node = None
        self.mode = mode

        if mode == Mode.DRAW:
            self.setCursor(Qt.CursorShape.CrossCursor)
        elif mode == Mode.CONNECT:
            self.setCursor(Qt.CursorShape.PointingHandCursor)
        else:
            self.setCursor(Qt.CursorShape.ArrowCursor)

        self.mode_changed.emit(mode)
        self.update()

    # Legacy methods for compatibility
    @property
    def draw_mode(self) -> bool:
        return self.mode == Mode.DRAW

    def set_draw_mode(self, enabled: bool):
        self.set_mode(Mode.DRAW if enabled else Mode.NORMAL)

    @property
    def connect_mode(self) -> bool:
        return self.mode == Mode.CONNECT

    def set_connect_mode(self, enabled: bool):
        self.set_mode(Mode.CONNECT if enabled else Mode.NORMAL)

    def toggle_grid(self):
        self.show_grid = not self.show_grid
        self.grid_toggled.emit(self.show_grid)
        self.update()

    def set_grid_visible(self, visible: bool):
        if self.show_grid != visible:
            self.show_grid = visible
            self.grid_toggled.emit(self.show_grid)
            self.update()

    def set_snap_to_grid(self, enabled: bool):
        self.snap_to_grid = enabled

    def has_displacements(self) -> bool:
        return self.displacements is not None and len(self.displacements) == len(self.nodes)

    def set_displacement_scale(self, scale: float):
        """Set the displacement scale factor and update node positions"""
        if not self.has_displacements() or self.original_positions is None:
            return
        self.displacement_scale = scale
        # Update node positions: original + scale * displacement
        for i, node in enumerate(self.nodes):
            if i < len(self.original_positions) and i < len(self.displacements):
                ox, oy = self.original_positions[i]
                dx, dy = self.displacements[i]
                node.x = ox + scale * dx
                node.y = oy + scale * dy
        self.update()

    def set_show_undeformed(self, show: bool):
        """Toggle showing the undeformed structure"""
        self.show_undeformed = show
        self.update()

    def snap_point(self, x: float, y: float) -> tuple[float, float]:
        """Snap a point to the nearest grid intersection"""
        if self.snap_to_grid:
            x = round(x / self.grid_size) * self.grid_size
            y = round(y / self.grid_size) * self.grid_size
        return x, y

    def screen_to_world(self, screen_x: float, screen_y: float) -> tuple[float, float]:
        """Convert screen coordinates to world coordinates"""
        world_x = (screen_x - self.pan_offset.x()) / self.zoom_level
        world_y = (screen_y - self.pan_offset.y()) / self.zoom_level
        return world_x, world_y

    def world_to_screen(self, world_x: float, world_y: float) -> tuple[float, float]:
        """Convert world coordinates to screen coordinates"""
        screen_x = world_x * self.zoom_level + self.pan_offset.x()
        screen_y = world_y * self.zoom_level + self.pan_offset.y()
        return screen_x, screen_y

    def get_view_transform(self) -> QTransform:
        """Get the current view transformation matrix"""
        transform = QTransform()
        transform.translate(self.pan_offset.x(), self.pan_offset.y())
        transform.scale(self.zoom_level, self.zoom_level)
        return transform

    def reset_view(self):
        """Reset zoom and pan to default"""
        self.zoom_level = 1.0
        self.pan_offset = QPointF(0, 0)
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        # Apply view transformation for world-space drawing
        painter.setTransform(self.get_view_transform())

        # Draw grid in world space (moves with zoom/pan)
        if self.show_grid:
            grid_color = QColor(200, 200, 255, 80)  # Light blue, transparent
            # Scale pen width inversely to zoom so it stays thin
            pen = QPen(grid_color, 0.5 / self.zoom_level)
            painter.setPen(pen)

            # Calculate visible world bounds
            world_x1, world_y1 = self.screen_to_world(0, 0)
            world_x2, world_y2 = self.screen_to_world(self.width(), self.height())

            # Snap to grid lines
            start_x = int(world_x1 // self.grid_size) * self.grid_size
            end_x = int(world_x2 // self.grid_size + 1) * self.grid_size
            start_y = int(world_y1 // self.grid_size) * self.grid_size
            end_y = int(world_y2 // self.grid_size + 1) * self.grid_size

            # Vertical lines
            for x in range(start_x, end_x + 1, self.grid_size):
                painter.drawLine(x, start_y, x, end_y)
            # Horizontal lines
            for y in range(start_y, end_y + 1, self.grid_size):
                painter.drawLine(start_x, y, end_x, y)

        # Draw undeformed structure (ghost) if enabled
        if self.show_undeformed and self.original_positions is not None:
            pen = QPen(QColor(200, 200, 200), 1, Qt.PenStyle.DashLine)
            painter.setPen(pen)
            # Draw undeformed connections
            for idx1, idx2 in self.connections:
                if idx1 < len(self.original_positions) and idx2 < len(self.original_positions):
                    x1, y1 = self.original_positions[idx1]
                    x2, y2 = self.original_positions[idx2]
                    painter.drawLine(int(x1), int(y1), int(x2), int(y2))
            # Draw undeformed nodes
            brush = QBrush(QColor(220, 220, 220))
            painter.setBrush(brush)
            for x, y in self.original_positions:
                painter.drawEllipse(QPointF(x, y), 4, 4)

        # Draw connections
        for idx1, idx2 in self.connections:
            if idx1 < len(self.nodes) and idx2 < len(self.nodes):
                node1 = self.nodes[idx1]
                node2 = self.nodes[idx2]

                # Highlight hovered edge in connect mode
                if self.mode == Mode.CONNECT and self.hovered_edge == (idx1, idx2):
                    pen = QPen(QColor(255, 0, 0), 4)  # Red, thicker
                else:
                    pen = QPen(QColor(128, 128, 128), 2)

                painter.setPen(pen)
                painter.drawLine(
                    int(node1.x), int(node1.y),
                    int(node2.x), int(node2.y)
                )

        # Draw preview line in draw mode (mouse_pos is already in world coords)
        if self.mode == Mode.DRAW and self.draw_source_node is not None and self.mouse_pos is not None:
            source = self.nodes[self.draw_source_node]
            pen = QPen(QColor(255, 220, 100), 2, Qt.PenStyle.DashLine)  # Yellowish dashed line
            painter.setPen(pen)
            painter.drawLine(
                int(source.x), int(source.y),
                int(self.mouse_pos.x()), int(self.mouse_pos.y())
            )

        # Reset transform for selection box (screen space)
        painter.resetTransform()

        # Draw selection box (in screen space)
        if self.selection_box_start is not None and self.selection_box_end is not None:
            pen = QPen(QColor(100, 100, 255), 1, Qt.PenStyle.DashLine)
            brush = QBrush(QColor(100, 100, 255, 30))  # Semi-transparent fill
            painter.setPen(pen)
            painter.setBrush(brush)
            x1, y1 = self.selection_box_start.x(), self.selection_box_start.y()
            x2, y2 = self.selection_box_end.x(), self.selection_box_end.y()
            painter.drawRect(int(min(x1, x2)), int(min(y1, y2)),
                           int(abs(x2 - x1)), int(abs(y2 - y1)))

        # Restore transform for nodes
        painter.setTransform(self.get_view_transform())

        # Draw nodes
        for i, node in enumerate(self.nodes):
            if node.marked_for_connect:
                # Cyan for first node in connectivity mode
                pen = QPen(QColor(0, 0, 0), 3)
                brush = QBrush(QColor(0, 255, 255))  # Cyan
            elif i in self.nodes_in_selection_box:
                # Light green for nodes in selection box preview
                pen = QPen(QColor(0, 100, 0), 3)
                brush = QBrush(QColor(144, 238, 144))  # Light green
            elif node.selected:
                pen = QPen(QColor(0, 0, 0), 3)
                brush = QBrush(QColor(255, 255, 0))  # Yellow
            elif self.mode == Mode.DRAW and self.draw_source_node == i:
                # Yellow for source node in draw mode
                pen = QPen(QColor(0, 0, 0), 3)
                brush = QBrush(QColor(255, 255, 0))  # Yellow
            elif self.mode == Mode.DRAW and self.hovered_node == i:
                # Slightly yellow for hovered node in draw mode
                pen = QPen(QColor(0, 0, 139), 2)
                brush = QBrush(QColor(180, 180, 100))  # Muted yellow
            elif self.mode == Mode.CONNECT and self.hovered_node == i:
                # Orange highlight for hovered node in connect mode
                pen = QPen(QColor(0, 0, 0), 3)
                brush = QBrush(QColor(255, 165, 0))  # Orange
            else:
                pen = QPen(QColor(0, 0, 139), 2)
                brush = QBrush(QColor(65, 105, 225))  # Royal blue

            painter.setPen(pen)
            painter.setBrush(brush)
            painter.drawEllipse(
                QPointF(node.x, node.y),
                node.radius, node.radius
            )

    def mousePressEvent(self, event: QMouseEvent):
        screen_x, screen_y = event.position().x(), event.position().y()

        # Middle mouse button for panning
        if event.button() == Qt.MouseButton.MiddleButton:
            self.panning = True
            self.pan_start = QPointF(screen_x, screen_y)
            self.pan_start_offset = QPointF(self.pan_offset)
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
            return

        if event.button() != Qt.MouseButton.LeftButton:
            return

        # Convert screen to world coordinates for interactions
        x, y = self.screen_to_world(screen_x, screen_y)
        ctrl_held = event.modifiers() & Qt.KeyboardModifier.ControlModifier

        if self.mode == Mode.DRAW:
            self._handle_draw_click(x, y)
        elif self.mode == Mode.CONNECT:
            self._handle_connect_click(x, y)
        else:
            self._handle_normal_click(x, y, ctrl_held, screen_x, screen_y)

    def mouseMoveEvent(self, event: QMouseEvent):
        screen_x, screen_y = event.position().x(), event.position().y()

        # Handle panning
        if self.panning and self.pan_start is not None and self.pan_start_offset is not None:
            dx = screen_x - self.pan_start.x()
            dy = screen_y - self.pan_start.y()
            self.pan_offset = QPointF(
                self.pan_start_offset.x() + dx,
                self.pan_start_offset.y() + dy
            )
            self.update()
            return

        # Convert to world coordinates
        x, y = self.screen_to_world(screen_x, screen_y)

        if self.mode == Mode.NORMAL:
            if self.dragging and self.selected_nodes:
                # Group drag (in world coordinates)
                sx, sy = self.snap_point(x, y)
                # Calculate offset from first selected node's start position
                if self.drag_start_positions:
                    first_idx = next(iter(self.selected_nodes))
                    start_x, start_y = self.drag_start_positions[first_idx]
                    dx = sx - start_x
                    dy = sy - start_y
                    # Move all selected nodes by the same offset
                    for idx in self.selected_nodes:
                        if idx in self.drag_start_positions:
                            orig_x, orig_y = self.drag_start_positions[idx]
                            self.nodes[idx].move_to(orig_x + dx, orig_y + dy)
                self.update()
            elif self.selection_box_start is not None:
                # Update selection box (keep in screen coords)
                self.selection_box_end = QPointF(screen_x, screen_y)
                self._update_nodes_in_selection_box()
                self.update()
        elif self.mode == Mode.DRAW:
            # Track mouse position for preview line (world coordinates)
            self.mouse_pos = QPointF(x, y)
            self._update_hovered_node(x, y)
            self.update()
        elif self.mode == Mode.CONNECT:
            # Check if hovering over a node or edge
            self._update_hovered_node(x, y)
            self._update_hovered_edge(x, y)

    def mouseReleaseEvent(self, event: QMouseEvent):
        # Handle end of panning
        if event.button() == Qt.MouseButton.MiddleButton:
            self.panning = False
            self.pan_start = None
            self.pan_start_offset = None
            # Restore cursor based on mode
            if self.mode == Mode.DRAW:
                self.setCursor(Qt.CursorShape.CrossCursor)
            elif self.mode == Mode.CONNECT:
                self.setCursor(Qt.CursorShape.PointingHandCursor)
            else:
                self.setCursor(Qt.CursorShape.ArrowCursor)
            return

        if self.selection_box_start is not None:
            # Finalize selection box
            ctrl_held = event.modifiers() & Qt.KeyboardModifier.ControlModifier
            if not ctrl_held:
                # Clear previous selection unless Ctrl held
                for idx in self.selected_nodes:
                    if idx < len(self.nodes):
                        self.nodes[idx].selected = False
                self.selected_nodes.clear()

            # Add nodes in box to selection
            for idx in self.nodes_in_selection_box:
                self.selected_nodes.add(idx)
                self.nodes[idx].selected = True

            self.selection_box_start = None
            self.selection_box_end = None
            self.nodes_in_selection_box.clear()
            self.selection_changed.emit(len(self.selected_nodes) > 0)
            self.update()

        self.dragging = False
        self.drag_start_positions.clear()

    def wheelEvent(self, event: QWheelEvent):
        """Handle mouse wheel for zooming"""
        # Get mouse position for zoom center
        mouse_pos = event.position()
        screen_x, screen_y = mouse_pos.x(), mouse_pos.y()

        # Get world position before zoom
        world_x, world_y = self.screen_to_world(screen_x, screen_y)

        # Calculate zoom factor
        delta = event.angleDelta().y()
        zoom_factor = 1.1 if delta > 0 else 1 / 1.1

        # Apply zoom limits
        new_zoom = self.zoom_level * zoom_factor
        new_zoom = max(0.1, min(10.0, new_zoom))  # Limit zoom range

        if new_zoom != self.zoom_level:
            self.zoom_level = new_zoom

            # Adjust pan to keep mouse position fixed in world space
            new_screen_x, new_screen_y = self.world_to_screen(world_x, world_y)
            self.pan_offset = QPointF(
                self.pan_offset.x() + (screen_x - new_screen_x),
                self.pan_offset.y() + (screen_y - new_screen_y)
            )
            self.update()

    def _handle_normal_click(self, x: float, y: float, ctrl_held: bool, screen_x: float, screen_y: float):
        """Handle click in normal mode with multi-selection support"""
        # Find clicked node
        clicked_node = None
        for i in range(len(self.nodes) - 1, -1, -1):
            if self.nodes[i].contains_point(x, y):
                clicked_node = i
                break

        if clicked_node is not None:
            if ctrl_held:
                # Toggle selection of clicked node
                if clicked_node in self.selected_nodes:
                    self.selected_nodes.remove(clicked_node)
                    self.nodes[clicked_node].selected = False
                else:
                    self.selected_nodes.add(clicked_node)
                    self.nodes[clicked_node].selected = True
            else:
                # If clicking on already selected node, start drag
                if clicked_node in self.selected_nodes:
                    pass  # Keep current selection, will drag
                else:
                    # Clear selection and select only this node
                    for idx in self.selected_nodes:
                        if idx < len(self.nodes):
                            self.nodes[idx].selected = False
                    self.selected_nodes.clear()
                    self.selected_nodes.add(clicked_node)
                    self.nodes[clicked_node].selected = True

            # Start dragging
            self.dragging = True
            self.drag_start_positions = {
                idx: (self.nodes[idx].x, self.nodes[idx].y)
                for idx in self.selected_nodes
            }
        else:
            # Clicked on empty space
            if not ctrl_held:
                # Clear selection and start selection box
                for idx in self.selected_nodes:
                    if idx < len(self.nodes):
                        self.nodes[idx].selected = False
                self.selected_nodes.clear()

            # Start selection box (in screen coordinates)
            self.selection_box_start = QPointF(screen_x, screen_y)
            self.selection_box_end = QPointF(screen_x, screen_y)

        self.selection_changed.emit(len(self.selected_nodes) > 0)
        self.update()

    def _update_nodes_in_selection_box(self):
        """Update which nodes are inside the selection box"""
        self.nodes_in_selection_box.clear()
        if self.selection_box_start is None or self.selection_box_end is None:
            return

        # Selection box is in screen coordinates, convert to world
        wx1, wy1 = self.screen_to_world(self.selection_box_start.x(), self.selection_box_start.y())
        wx2, wy2 = self.screen_to_world(self.selection_box_end.x(), self.selection_box_end.y())

        x1 = min(wx1, wx2)
        x2 = max(wx1, wx2)
        y1 = min(wy1, wy2)
        y2 = max(wy1, wy2)

        for i, node in enumerate(self.nodes):
            if x1 <= node.x <= x2 and y1 <= node.y <= y2:
                self.nodes_in_selection_box.add(i)

    def _point_to_line_distance(self, px: float, py: float,
                                 x1: float, y1: float,
                                 x2: float, y2: float) -> float:
        """Calculate distance from point (px, py) to line segment (x1,y1)-(x2,y2)"""
        line_len_sq = (x2 - x1) ** 2 + (y2 - y1) ** 2
        if line_len_sq == 0:
            return math.sqrt((px - x1) ** 2 + (py - y1) ** 2)

        t = max(0, min(1, ((px - x1) * (x2 - x1) + (py - y1) * (y2 - y1)) / line_len_sq))
        proj_x = x1 + t * (x2 - x1)
        proj_y = y1 + t * (y2 - y1)

        return math.sqrt((px - proj_x) ** 2 + (py - proj_y) ** 2)

    def _update_hovered_node(self, x: float, y: float):
        """Update which node is being hovered over in connect mode"""
        old_hovered = self.hovered_node
        self.hovered_node = None

        # Use larger margin (10) for easier hover detection
        for i in range(len(self.nodes) - 1, -1, -1):
            if self.nodes[i].contains_point(x, y, extra_margin=10):
                self.hovered_node = i
                break

        if old_hovered != self.hovered_node:
            self.update()

    def _update_hovered_edge(self, x: float, y: float):
        """Update which edge is being hovered over"""
        old_hovered = self.hovered_edge
        self.hovered_edge = None

        min_dist = 5  # Threshold for edge selection
        for idx1, idx2 in self.connections:
            if idx1 < len(self.nodes) and idx2 < len(self.nodes):
                node1 = self.nodes[idx1]
                node2 = self.nodes[idx2]
                dist = self._point_to_line_distance(x, y, node1.x, node1.y, node2.x, node2.y)
                if dist < min_dist:
                    min_dist = dist
                    self.hovered_edge = (idx1, idx2)

        if old_hovered != self.hovered_edge:
            self.update()

    def _handle_connect_click(self, x: float, y: float):
        """Handle click in connectivity mode"""
        # First check if clicking on a node (priority over edges)
        # Use larger margin (10) to match hover detection
        clicked_node = None
        for i in range(len(self.nodes) - 1, -1, -1):
            if self.nodes[i].contains_point(x, y, extra_margin=10):
                clicked_node = i
                break

        # If not clicking a node, check if clicking on an edge to delete it
        if clicked_node is None and self.hovered_edge is not None:
            self._delete_edge(self.hovered_edge)
            return

        if clicked_node is None:
            # Clicked whitespace - deselect
            if self.connect_first_node is not None:
                self.nodes[self.connect_first_node].marked_for_connect = False
                self.connect_first_node = None
            self.update()
            return

        if self.connect_first_node is None:
            # First node selection
            self.connect_first_node = clicked_node
            self.nodes[clicked_node].marked_for_connect = True
        else:
            # Second node selection - create connection
            if clicked_node != self.connect_first_node:
                self._add_connection(self.connect_first_node, clicked_node)

            # Clear first node
            self.nodes[self.connect_first_node].marked_for_connect = False
            self.connect_first_node = None

        self.update()

    def _add_connection(self, idx1: int, idx2: int):
        """Add a connection between two nodes if it doesn't exist"""
        conn = (idx1, idx2)
        rev_conn = (idx2, idx1)
        if conn not in self.connections and rev_conn not in self.connections:
            self.connections.append(conn)
            self.connection_count_changed.emit(len(self.connections))

    def _delete_edge(self, edge: tuple[int, int]):
        """Delete an edge"""
        if edge in self.connections:
            self.connections.remove(edge)
        else:
            rev_edge = (edge[1], edge[0])
            if rev_edge in self.connections:
                self.connections.remove(rev_edge)

        self.hovered_edge = None
        self.connection_count_changed.emit(len(self.connections))
        self.update()

    def _handle_draw_click(self, x: float, y: float):
        """Handle click in draw mode"""
        # Check if clicking on an existing node
        clicked_node = None
        for i in range(len(self.nodes) - 1, -1, -1):
            if self.nodes[i].contains_point(x, y, extra_margin=10):
                clicked_node = i
                break

        # Special case: no nodes exist yet - create first node
        if len(self.nodes) == 0:
            sx, sy = self.snap_point(x, y)
            node = Node(sx, sy, 0)
            self.nodes.append(node)
            self.draw_source_node = 0
            self.node_count_changed.emit(len(self.nodes))
            self.update()
            return

        if self.draw_source_node is None:
            # First click - must select an existing node as source
            if clicked_node is not None:
                self.draw_source_node = clicked_node
            # If no node clicked, do nothing (need to click existing node first)
        else:
            # Second click - either connect to existing or create new node
            if clicked_node is not None and clicked_node != self.draw_source_node:
                # Connect to existing node (if connection doesn't exist)
                self._add_connection(self.draw_source_node, clicked_node)
                # Move source to clicked node for chaining
                self.draw_source_node = clicked_node
            elif clicked_node is None:
                # Create new node and connect
                self._add_node_from_source(x, y)

        self.update()

    def _add_node_from_source(self, x: float, y: float):
        """Add a new node connected to draw_source_node"""
        sx, sy = self.snap_point(x, y)
        node_id = len(self.nodes)
        node = Node(sx, sy, node_id)
        self.nodes.append(node)

        # Connect to source node
        if self.draw_source_node is not None:
            self._add_connection(self.draw_source_node, node_id)

        # Move source to new node for chaining
        self.draw_source_node = node_id

        self.node_count_changed.emit(len(self.nodes))

    def _add_node(self, x: float, y: float):
        """Add a standalone node (used by import)"""
        node_id = len(self.nodes)
        node = Node(x, y, node_id)
        self.nodes.append(node)
        self.node_count_changed.emit(len(self.nodes))
        self.update()

    def delete_selected_node(self):
        """Delete all selected nodes"""
        if not self.selected_nodes:
            return

        # Sort indices in descending order so we can delete without index shifting issues
        indices_to_remove = sorted(self.selected_nodes, reverse=True)

        for idx_to_remove in indices_to_remove:
            # Find connections to this node
            connections_to_node = [c for c in self.connections if idx_to_remove in c]

            # Find neighbors (nodes connected to this one that aren't also being deleted)
            neighbors = set()
            for conn in connections_to_node:
                other = conn[1] if conn[0] == idx_to_remove else conn[0]
                if other not in self.selected_nodes:
                    neighbors.add(other)

            # Remove old connections
            for conn in connections_to_node:
                if conn in self.connections:
                    self.connections.remove(conn)

            # Reconnect neighbors (only if single node deleted, skip for multi-delete)
            if len(indices_to_remove) == 1:
                neighbors = sorted(list(neighbors))
                for i in range(len(neighbors) - 1):
                    new_conn = (neighbors[i], neighbors[i + 1])
                    rev_conn = (neighbors[i + 1], neighbors[i])
                    if new_conn not in self.connections and rev_conn not in self.connections:
                        self.connections.append(new_conn)

            # Remove node
            del self.nodes[idx_to_remove]

            # Update connection indices for this removal
            new_connections = []
            for conn in self.connections:
                new_idx1 = conn[0] if conn[0] < idx_to_remove else conn[0] - 1
                new_idx2 = conn[1] if conn[1] < idx_to_remove else conn[1] - 1
                new_connections.append((new_idx1, new_idx2))
            self.connections = new_connections

        # Update node IDs
        for i, node in enumerate(self.nodes):
            node.node_id = i

        self.selected_nodes.clear()
        self.selection_changed.emit(False)
        self.node_count_changed.emit(len(self.nodes))
        self.connection_count_changed.emit(len(self.connections))
        self.update()

    def clear_all(self):
        self.nodes.clear()
        self.connections.clear()
        self.selected_nodes.clear()
        self.connect_first_node = None
        self.hovered_edge = None
        self.hovered_node = None
        self.draw_source_node = None
        self.mouse_pos = None
        self.selection_box_start = None
        self.selection_box_end = None
        self.nodes_in_selection_box.clear()
        self.displacements = None
        self.original_positions = None
        self.displacement_scale = 0.0
        self.show_undeformed = False
        # Reset view
        self.zoom_level = 1.0
        self.pan_offset = QPointF(0, 0)
        self.panning = False
        self.pan_start = None
        self.pan_start_offset = None
        self.selection_changed.emit(False)
        self.node_count_changed.emit(0)
        self.connection_count_changed.emit(0)
        self.displacements_changed.emit(False)
        self.update()

    def get_export_data(self) -> dict | None:
        if len(self.nodes) == 0:
            return None

        import numpy as np

        coordinates = np.array([[node.x, node.y] for node in self.nodes])
        connections = np.array(self.connections) if self.connections else np.array([]).reshape(0, 2)

        return {
            "coordinates": coordinates,
            "connections": connections,
        }

    def export_to_text(self) -> str | None:
        """Export data as text for copy-pasting into code"""
        if len(self.nodes) == 0:
            return None

        lines = []

        # Coordinates
        coords = [[node.x, node.y] for node in self.nodes]
        lines.append("# Node coordinates (x, y)")
        lines.append("coordinates = [")
        for i, (x, y) in enumerate(coords):
            comma = "," if i < len(coords) - 1 else ""
            lines.append(f"    [{x:.1f}, {y:.1f}]{comma}")
        lines.append("]")
        lines.append("")

        # Connections list (element definitions)
        lines.append("# Connections / elements (node_i, node_j)")
        lines.append("connections = [")
        for i, (a, b) in enumerate(self.connections):
            comma = "," if i < len(self.connections) - 1 else ""
            lines.append(f"    [{a}, {b}]{comma}")
        lines.append("]")

        return "\n".join(lines)

    def import_from_text(self, text: str) -> bool:
        """Import data from text file"""
        import re

        try:
            # Find all [x, y] pairs in coordinates section
            coord_start = text.find("coordinates")
            if coord_start == -1:
                return False

            # Find the section between coordinates = [ and the matching ]
            coord_section = text[coord_start:]
            coord_rows = re.findall(r'\[([\d.,\s-]+)\]', coord_section.split("connections")[0])
            coordinates = []
            for row in coord_rows:
                values = [float(v.strip()) for v in row.split(',')]
                if len(values) >= 2:
                    coordinates.append(values[:2])

            if not coordinates:
                return False

            # Find all [i, j] pairs in connections section
            conn_start = text.find("connections")
            connections = []
            if conn_start != -1:
                # Get text after "connections" but before "displacements" if it exists
                conn_section = text[conn_start:]
                disp_idx = conn_section.find("displacements")
                if disp_idx != -1:
                    conn_section = conn_section[:disp_idx]
                conn_rows = re.findall(r'\[([\d,\s]+)\]', conn_section)
                for row in conn_rows:
                    values = [int(v.strip()) for v in row.split(',')]
                    if len(values) >= 2:
                        connections.append((values[0], values[1]))

            # Find displacements section (optional)
            displacements = None
            disp_start = text.find("displacements")
            if disp_start != -1:
                disp_section = text[disp_start:]
                disp_rows = re.findall(r'\[([\d.,\s-]+)\]', disp_section)
                displacements = []
                for row in disp_rows:
                    values = [float(v.strip()) for v in row.split(',')]
                    if len(values) >= 2:
                        displacements.append((values[0], values[1]))

            # Clear and rebuild
            self.clear_all()

            for i, (x, y) in enumerate(coordinates):
                node = Node(x, y, i)
                self.nodes.append(node)

            for conn in connections:
                if conn[0] < len(self.nodes) and conn[1] < len(self.nodes):
                    self.connections.append(conn)

            # Store displacements if available
            if displacements and len(displacements) == len(self.nodes):
                self.displacements = displacements
                self.original_positions = [(node.x, node.y) for node in self.nodes]
                self.displacement_scale = 0.0
            else:
                self.displacements = None
                self.original_positions = None

            self.node_count_changed.emit(len(self.nodes))
            self.connection_count_changed.emit(len(self.connections))
            self.displacements_changed.emit(self.has_displacements())
            self.update()
            return True

        except Exception:
            return False
