"""
Canvas widget for drawing and manipulating nodes
"""

import math
from collections import deque
from enum import Enum, auto
from PyQt6.QtWidgets import QWidget
from PyQt6.QtCore import Qt, QPointF, pyqtSignal
from PyQt6.QtGui import QPainter, QPen, QBrush, QColor, QMouseEvent, QWheelEvent, QTransform, QFont, QFontMetrics


def jet_colormap(value: float, vmin: float, vmax: float) -> QColor:
    """
    Map a value to a color using the jet colormap.

    Args:
        value: The value to map
        vmin: Minimum value (maps to blue)
        vmax: Maximum value (maps to red)

    Returns:
        QColor with the mapped color
    """
    if vmax == vmin:
        t = 0.5
    else:
        t = max(0.0, min(1.0, (value - vmin) / (vmax - vmin)))

    # Jet colormap: blue -> cyan -> green -> yellow -> red
    if t < 0.25:
        r = 0
        g = int(255 * (t / 0.25))
        b = 255
    elif t < 0.5:
        r = 0
        g = 255
        b = int(255 * (1 - (t - 0.25) / 0.25))
    elif t < 0.75:
        r = int(255 * ((t - 0.5) / 0.25))
        g = 255
        b = 0
    else:
        r = 255
        g = int(255 * (1 - (t - 0.75) / 0.25))
        b = 0

    return QColor(r, g, b)


class HistoryManager:
    """Manages undo/redo history with a maximum size"""

    def __init__(self, max_size: int = 20):
        self.max_size = max_size
        self.undo_stack: deque[dict] = deque(maxlen=max_size)
        self.redo_stack: list[dict] = []

    def save_state(self, snapshot: dict):
        """Save a state snapshot, clearing redo stack"""
        self.undo_stack.append(snapshot)
        self.redo_stack.clear()

    def can_undo(self) -> bool:
        """Check if undo is available (need at least 2 states)"""
        return len(self.undo_stack) > 1

    def can_redo(self) -> bool:
        """Check if redo is available"""
        return len(self.redo_stack) > 0

    def undo(self) -> dict | None:
        """Undo to previous state, returns the state to restore"""
        if not self.can_undo():
            return None
        # Move current state to redo stack
        current = self.undo_stack.pop()
        self.redo_stack.append(current)
        # Return previous state (don't pop it, it becomes current)
        return self.undo_stack[-1]

    def redo(self) -> dict | None:
        """Redo to next state, returns the state to restore"""
        if not self.can_redo():
            return None
        state = self.redo_stack.pop()
        self.undo_stack.append(state)
        return state

    def clear(self):
        """Clear all history"""
        self.undo_stack.clear()
        self.redo_stack.clear()

    def initialize(self, snapshot: dict):
        """Initialize history with an initial state"""
        self.clear()
        self.undo_stack.append(snapshot)


class Mode(Enum):
    NORMAL = auto()
    DRAW = auto()
    CONNECT = auto()
    MANUAL_DISP = auto()  # Mode for editing displacements manually
    BC_MODE = auto()  # Mode for setting boundary conditions
    LOAD_MODE = auto()  # Mode for setting point loads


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
    history_changed = pyqtSignal(bool, bool)  # (can_undo, can_redo)
    node_moved = pyqtSignal()  # Emitted when nodes are being dragged

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(400, 300)
        self.setMouseTracking(True)

        # History manager for undo/redo
        self.history = HistoryManager(max_size=20)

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

        # Manual displacement mode state
        self._pre_manual_positions: list[tuple[float, float]] | None = None  # Positions before entering manual mode

        # View transformation (zoom and pan)
        self.zoom_level = 1.0
        self.pan_offset = QPointF(0, 0)
        self.panning = False
        self.pan_start: QPointF | None = None
        self.pan_start_offset: QPointF | None = None
        self._initial_center_done = False  # Track if we've centered the view on first show

        # Number display settings
        self.show_node_numbers = False
        self.show_element_numbers = False

        # Field visualization settings
        self.show_displacement_field = False
        self.show_force_field = False
        self.show_stress_field = False
        self.show_strain_field = False

        # Element results from solver (populated after solution)
        self.element_forces: list[float] | None = None
        self.element_stresses: list[float] | None = None
        self.element_strains: list[float] | None = None
        self.element_deformations: list[float] | None = None
        self.nodal_reactions: list[tuple[float, float]] | None = None

        # Boundary conditions: dict of node_idx -> (bc_x, bc_y)
        # None = free, 0.0 = fixed, other float = prescribed displacement
        self.boundary_conditions: dict[int, tuple[float | None, float | None]] = {}

        # Point loads: dict of node_idx -> (fx, fy)
        # Stores force components in x and y directions
        self.point_loads: dict[int, tuple[float, float]] = {}

        # Make canvas focusable
        self.setFocusPolicy(Qt.FocusPolicy.ClickFocus)

        # Appearance
        self.setStyleSheet("background-color: white;")

    def set_mode(self, mode: Mode):
        old_mode = self.mode

        # If exiting manual displacement mode, restore original positions
        if old_mode == Mode.MANUAL_DISP and mode != Mode.MANUAL_DISP:
            self._exit_manual_disp_mode()

        # Clear previous state (but keep selection in MANUAL_DISP, BC, and LOAD modes)
        if mode not in (Mode.MANUAL_DISP, Mode.BC_MODE, Mode.LOAD_MODE):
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
        elif mode == Mode.MANUAL_DISP:
            self.setCursor(Qt.CursorShape.PointingHandCursor)
            self._enter_manual_disp_mode()
        elif mode == Mode.BC_MODE:
            self.setCursor(Qt.CursorShape.PointingHandCursor)
        elif mode == Mode.LOAD_MODE:
            self.setCursor(Qt.CursorShape.PointingHandCursor)
        else:
            self.setCursor(Qt.CursorShape.ArrowCursor)

        self.mode_changed.emit(mode)
        self.update()

    def _enter_manual_disp_mode(self):
        """Save current positions and setup for manual displacement editing"""
        # Save current node positions so we can restore them on exit
        self._pre_manual_positions = [(n.x, n.y) for n in self.nodes]
        # Ensure displacements exist
        self.ensure_displacements()
        # Apply current displacement scale to show deformed shape
        if self.displacement_scale > 0:
            self.set_displacement_scale(self.displacement_scale)

    def _exit_manual_disp_mode(self):
        """Restore nodes to their original (undeformed) positions"""
        if self._pre_manual_positions:
            for i, (x, y) in enumerate(self._pre_manual_positions):
                if i < len(self.nodes):
                    self.nodes[i].x = x
                    self.nodes[i].y = y
            self._pre_manual_positions = None
        # Reset displacement scale to 0 (show undeformed)
        self.displacement_scale = 0.0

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

    def ensure_displacements(self):
        """Ensure displacement arrays exist, initializing with zeros if needed"""
        if self.displacements is None or len(self.displacements) != len(self.nodes):
            self.displacements = [(0.0, 0.0) for _ in self.nodes]
            self.original_positions = [(n.x, n.y) for n in self.nodes]
            self.displacement_scale = 1.0  # Default to scale 1 for manual mode
            self.displacements_changed.emit(True)

    def set_node_displacement(self, node_idx: int, dx: float, dy: float):
        """Set displacement for a specific node"""
        self.ensure_displacements()
        if 0 <= node_idx < len(self.displacements):
            self.displacements[node_idx] = (dx, dy)
            # Update node position based on current scale
            if self.original_positions and node_idx < len(self.original_positions):
                ox, oy = self.original_positions[node_idx]
                self.nodes[node_idx].x = ox + self.displacement_scale * dx
                self.nodes[node_idx].y = oy + self.displacement_scale * dy
            self.update()

    def get_node_displacement(self, node_idx: int) -> tuple[float, float] | None:
        """Get displacement for a specific node"""
        if self.displacements and 0 <= node_idx < len(self.displacements):
            return self.displacements[node_idx]
        return None

    def get_selected_node_info(self) -> dict | None:
        """Get info for single selected node, or None if 0 or multiple selected"""
        if len(self.selected_nodes) != 1:
            return None
        idx = next(iter(self.selected_nodes))
        if idx >= len(self.nodes):
            return None
        node = self.nodes[idx]
        info = {
            'index': idx,
            'x': node.x,
            'y': node.y,
        }
        if self.displacements and idx < len(self.displacements):
            dx, dy = self.displacements[idx]
            info['dx'] = dx
            info['dy'] = dy
        return info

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

    def set_boundary_condition(self, node_idx: int, bc_x: float | None, bc_y: float | None):
        """Set boundary condition for a node. None=free, 0=fixed, other=prescribed"""
        if 0 <= node_idx < len(self.nodes):
            self.boundary_conditions[node_idx] = (bc_x, bc_y)
            self.update()

    def get_boundary_condition(self, node_idx: int) -> tuple[float | None, float | None] | None:
        """Get boundary condition for a node"""
        return self.boundary_conditions.get(node_idx)

    def clear_boundary_condition(self, node_idx: int):
        """Remove boundary condition from a node"""
        if node_idx in self.boundary_conditions:
            del self.boundary_conditions[node_idx]
            self.update()

    def get_selected_nodes_bc_info(self) -> list[dict]:
        """Get info for all selected nodes including their boundary conditions"""
        result = []
        for idx in sorted(self.selected_nodes):
            if idx < len(self.nodes):
                node = self.nodes[idx]
                info = {'index': idx, 'x': node.x, 'y': node.y}
                if idx in self.boundary_conditions:
                    bc_x, bc_y = self.boundary_conditions[idx]
                    info['bc_x'] = bc_x
                    info['bc_y'] = bc_y
                result.append(info)
        return result

    def set_point_load(self, node_idx: int, fx: float, fy: float):
        """Set point load for a node"""
        if 0 <= node_idx < len(self.nodes):
            # Only store if at least one component is non-zero
            if fx != 0.0 or fy != 0.0:
                self.point_loads[node_idx] = (fx, fy)
            elif node_idx in self.point_loads:
                del self.point_loads[node_idx]
            self.update()

    def get_point_load(self, node_idx: int) -> tuple[float, float] | None:
        """Get point load for a node"""
        return self.point_loads.get(node_idx)

    def clear_point_load(self, node_idx: int):
        """Remove point load from a node"""
        if node_idx in self.point_loads:
            del self.point_loads[node_idx]
            self.update()

    def set_show_node_numbers(self, show: bool):
        """Toggle showing node numbers"""
        self.show_node_numbers = show
        self.update()

    def set_show_displacement_field(self, show: bool):
        """Toggle showing displacement arrows at nodes"""
        self.show_displacement_field = show
        self.update()

    def set_show_force_field(self, show: bool):
        """Toggle showing force values on elements"""
        self.show_force_field = show
        self.update()

    def set_show_stress_field(self, show: bool):
        """Toggle showing stress values on elements"""
        self.show_stress_field = show
        self.update()

    def set_show_strain_field(self, show: bool):
        """Toggle showing strain values on elements"""
        self.show_strain_field = show
        self.update()

    def set_solver_results(self,
                           element_forces: list,
                           element_stresses: list,
                           element_strains: list,
                           element_deformations: list,
                           nodal_reactions: list):
        """Store solver results for visualization"""
        self.element_forces = list(element_forces)
        self.element_stresses = list(element_stresses)
        self.element_strains = list(element_strains)
        self.element_deformations = list(element_deformations)
        self.nodal_reactions = [(r[0], r[1]) for r in nodal_reactions]
        self.update()

    def clear_solver_results(self):
        """Clear stored solver results"""
        self.element_forces = None
        self.element_stresses = None
        self.element_strains = None
        self.element_deformations = None
        self.nodal_reactions = None
        self.update()

    def set_show_element_numbers(self, show: bool):
        """Toggle showing element numbers"""
        self.show_element_numbers = show
        self.update()

    def snap_point(self, x: float, y: float) -> tuple[float, float]:
        """Snap a point to the nearest grid intersection"""
        if self.snap_to_grid:
            x = round(x / self.grid_size) * self.grid_size
            y = round(y / self.grid_size) * self.grid_size
        return x, y

    def screen_to_world(self, screen_x: float, screen_y: float) -> tuple[float, float]:
        """Convert screen coordinates to world coordinates (Y-axis flipped: positive Y is up)"""
        world_x = (screen_x - self.pan_offset.x()) / self.zoom_level
        # Flip Y: screen Y increases downward, world Y increases upward
        world_y = -(screen_y - self.pan_offset.y()) / self.zoom_level
        return world_x, world_y

    def world_to_screen(self, world_x: float, world_y: float) -> tuple[float, float]:
        """Convert world coordinates to screen coordinates (Y-axis flipped: positive Y is up)"""
        screen_x = world_x * self.zoom_level + self.pan_offset.x()
        # Flip Y: world Y increases upward, screen Y increases downward
        screen_y = -world_y * self.zoom_level + self.pan_offset.y()
        return screen_x, screen_y

    def get_view_transform(self) -> QTransform:
        """Get the current view transformation matrix (Y-axis flipped)"""
        transform = QTransform()
        transform.translate(self.pan_offset.x(), self.pan_offset.y())
        transform.scale(self.zoom_level, -self.zoom_level)  # Negative Y scale flips the axis
        return transform

    def reset_view(self):
        """Reset zoom and pan to default (origin centered)"""
        self.zoom_level = 1.0
        self.pan_offset = QPointF(self.width() / 2, self.height() / 2)
        self.update()

    def showEvent(self, event):
        """Handle widget being shown - center origin on first show"""
        super().showEvent(event)
        if not self._initial_center_done:
            # Center the origin in the canvas
            self.pan_offset = QPointF(self.width() / 2, self.height() / 2)
            self._initial_center_done = True

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        # Apply view transformation for world-space drawing
        painter.setTransform(self.get_view_transform())

        # Draw origin axes
        self._draw_origin_axes(painter)

        # Draw grid in world space (moves with zoom/pan)
        if self.show_grid:
            grid_color = QColor(200, 200, 255, 80)  # Light blue, transparent
            # Scale pen width inversely to zoom so it stays thin
            pen = QPen(grid_color, 0.5 / self.zoom_level)
            painter.setPen(pen)

            # Calculate visible world bounds
            world_x1, world_y1 = self.screen_to_world(0, 0)
            world_x2, world_y2 = self.screen_to_world(self.width(), self.height())

            # Ensure correct ordering (Y is flipped, so y1 > y2)
            min_x, max_x = min(world_x1, world_x2), max(world_x1, world_x2)
            min_y, max_y = min(world_y1, world_y2), max(world_y1, world_y2)

            # Snap to grid lines
            start_x = int(min_x // self.grid_size) * self.grid_size
            end_x = int(max_x // self.grid_size + 1) * self.grid_size
            start_y = int(min_y // self.grid_size) * self.grid_size
            end_y = int(max_y // self.grid_size + 1) * self.grid_size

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

        # Determine if we should color elements by stress/force
        use_stress_coloring = self.show_stress_field and self.element_stresses is not None
        use_force_coloring = self.show_force_field and self.element_forces is not None
        use_strain_coloring = self.show_strain_field and self.element_strains is not None

        # Get value range for coloring
        if use_stress_coloring:
            values = self.element_stresses
            vmin, vmax = min(values), max(values)
        elif use_force_coloring:
            values = self.element_forces
            vmin, vmax = min(values), max(values)
        elif use_strain_coloring:
            values = self.element_strains
            vmin, vmax = min(values), max(values)
        else:
            values = None
            vmin, vmax = 0, 1

        # Draw connections
        for iel, (idx1, idx2) in enumerate(self.connections):
            if idx1 < len(self.nodes) and idx2 < len(self.nodes):
                node1 = self.nodes[idx1]
                node2 = self.nodes[idx2]

                # Highlight hovered edge in connect mode
                if self.mode == Mode.CONNECT and self.hovered_edge == (idx1, idx2):
                    pen = QPen(QColor(255, 0, 0), 4)  # Red, thicker
                elif values is not None and iel < len(values):
                    # Use colormap for stress/force/strain
                    color = jet_colormap(values[iel], vmin, vmax)
                    pen = QPen(color, 4)  # Thicker for visibility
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

        # Draw boundary condition symbols
        if self.boundary_conditions:
            self._draw_boundary_conditions(painter)

        # Draw point load arrows
        if self.point_loads:
            self._draw_point_loads(painter)

        # Draw node numbers (centered on nodes with rounded rectangle background)
        if self.show_node_numbers:
            self._draw_node_numbers(painter)

        # Draw element numbers (at midpoints with rounded rectangle background)
        if self.show_element_numbers:
            self._draw_element_numbers(painter)

        # Draw displacement field (arrows showing displacement at each node)
        if self.show_displacement_field and self.has_displacements():
            self._draw_displacement_field(painter)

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

        if self.mode in (Mode.NORMAL, Mode.MANUAL_DISP, Mode.BC_MODE, Mode.LOAD_MODE):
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
                self.node_moved.emit()  # Notify that nodes have moved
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

        # Save history and update base positions for dragged nodes
        if self.dragging and self.drag_start_positions:
            # Check if any node actually moved
            nodes_moved = False
            for idx, (start_x, start_y) in self.drag_start_positions.items():
                if idx < len(self.nodes):
                    node = self.nodes[idx]
                    if abs(node.x - start_x) > 0.001 or abs(node.y - start_y) > 0.001:
                        nodes_moved = True
                        break

            if nodes_moved:
                self._save_to_history()  # Save state after drag completes

            # Update base positions for displacement calculations
            if self.original_positions is not None:
                for idx in self.drag_start_positions:
                    if idx < len(self.original_positions) and idx < len(self.nodes):
                        node = self.nodes[idx]
                        # New base position = current position - scaled displacement
                        if self.displacements and idx < len(self.displacements):
                            dx, dy = self.displacements[idx]
                            scale = self.displacement_scale
                            self.original_positions[idx] = (
                                node.x - scale * dx,
                                node.y - scale * dy
                            )
                        else:
                            self.original_positions[idx] = (node.x, node.y)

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

    def _draw_origin_axes(self, painter: QPainter):
        """Draw origin with X and Y axis arrows (Y-axis points up in world coords)"""
        axis_length = 50  # Length of each axis in world units
        arrow_size = 8  # Size of arrowhead
        pen_width = 2 / self.zoom_level  # Keep consistent screen width

        # X-axis (pointing right) - Red
        x_color = QColor(200, 50, 50)
        pen = QPen(x_color, pen_width)
        painter.setPen(pen)
        painter.setBrush(QBrush(x_color))

        # Draw X axis line
        painter.drawLine(0, 0, axis_length, 0)

        # Draw X arrowhead (triangle pointing right)
        arrow_points = [
            QPointF(axis_length, 0),
            QPointF(axis_length - arrow_size, -arrow_size / 2),
            QPointF(axis_length - arrow_size, arrow_size / 2),
        ]
        painter.drawPolygon(arrow_points)

        # Y-axis (pointing up in world coordinates = positive Y)
        # With flipped Y transform, positive Y in world coords appears up on screen
        y_color = QColor(50, 150, 50)
        pen = QPen(y_color, pen_width)
        painter.setPen(pen)
        painter.setBrush(QBrush(y_color))

        # Draw Y axis line (positive Y direction)
        painter.drawLine(0, 0, 0, axis_length)

        # Draw Y arrowhead (triangle pointing up in world coords)
        arrow_points = [
            QPointF(0, axis_length),
            QPointF(-arrow_size / 2, axis_length - arrow_size),
            QPointF(arrow_size / 2, axis_length - arrow_size),
        ]
        painter.drawPolygon(arrow_points)

        # Draw origin point
        origin_color = QColor(100, 100, 100)
        painter.setPen(QPen(origin_color, pen_width))
        painter.setBrush(QBrush(origin_color))
        painter.drawEllipse(QPointF(0, 0), 3, 3)

        # Draw axis labels in screen space for consistent text size
        painter.resetTransform()
        font = QFont("Arial", 10, QFont.Weight.Bold)
        painter.setFont(font)

        # X label
        painter.setPen(QPen(x_color))
        x_label_x, x_label_y = self.world_to_screen(axis_length + 12, 0)
        painter.drawText(int(x_label_x), int(x_label_y + 4), "X")

        # Y label (positive Y direction)
        painter.setPen(QPen(y_color))
        y_label_x, y_label_y = self.world_to_screen(0, axis_length + 12)
        painter.drawText(int(y_label_x - 4), int(y_label_y + 4), "Y")

        # Restore transform
        painter.setTransform(self.get_view_transform())

    def _draw_node_numbers(self, painter: QPainter):
        """Draw node numbers centered on nodes with rounded rectangle backgrounds"""
        # Reset transform to draw in screen space for consistent text size
        painter.resetTransform()

        font = QFont("Arial", 9, QFont.Weight.Bold)
        painter.setFont(font)
        metrics = QFontMetrics(font)

        for i, node in enumerate(self.nodes):
            # Convert node position to screen coordinates
            screen_x, screen_y = self.world_to_screen(node.x, node.y)

            text = str(i)
            text_width = metrics.horizontalAdvance(text)
            text_height = metrics.height()

            # Padding around text
            padding_x = 4
            padding_y = 2
            rect_width = text_width + padding_x * 2
            rect_height = text_height + padding_y * 2

            # Center the rectangle on the node
            rect_x = screen_x - rect_width / 2
            rect_y = screen_y - rect_height / 2

            # Get node color for background (use same logic as node drawing)
            if node.marked_for_connect:
                bg_color = QColor(0, 255, 255)  # Cyan
            elif i in self.nodes_in_selection_box:
                bg_color = QColor(144, 238, 144)  # Light green
            elif node.selected:
                bg_color = QColor(255, 255, 0)  # Yellow
            elif self.mode == Mode.DRAW and self.draw_source_node == i:
                bg_color = QColor(255, 255, 0)  # Yellow
            elif self.mode == Mode.DRAW and self.hovered_node == i:
                bg_color = QColor(180, 180, 100)  # Muted yellow
            elif self.mode == Mode.CONNECT and self.hovered_node == i:
                bg_color = QColor(255, 165, 0)  # Orange
            else:
                bg_color = QColor(65, 105, 225)  # Royal blue

            # Draw rounded rectangle background
            painter.setPen(QPen(QColor(0, 0, 0), 1))
            painter.setBrush(QBrush(bg_color))
            painter.drawRoundedRect(int(rect_x), int(rect_y), int(rect_width), int(rect_height), 4, 4)

            # Draw text centered
            painter.setPen(QPen(QColor(255, 255, 255)))  # White text
            text_x = screen_x - text_width / 2
            text_y = screen_y + metrics.ascent() / 2 - 1
            painter.drawText(int(text_x), int(text_y), text)

        # Restore transform
        painter.setTransform(self.get_view_transform())

    def _draw_element_numbers(self, painter: QPainter):
        """Draw element numbers at midpoints with rounded rectangle backgrounds"""
        # Reset transform to draw in screen space for consistent text size
        painter.resetTransform()

        font = QFont("Arial", 9, QFont.Weight.Bold)
        painter.setFont(font)
        metrics = QFontMetrics(font)

        # Element color (gray, matching connection lines)
        bg_color = QColor(128, 128, 128)

        for elem_idx, (idx1, idx2) in enumerate(self.connections):
            if idx1 >= len(self.nodes) or idx2 >= len(self.nodes):
                continue

            node1 = self.nodes[idx1]
            node2 = self.nodes[idx2]

            # Calculate midpoint in world coordinates
            mid_x = (node1.x + node2.x) / 2
            mid_y = (node1.y + node2.y) / 2

            # Convert to screen coordinates
            screen_x, screen_y = self.world_to_screen(mid_x, mid_y)

            text = str(elem_idx)
            text_width = metrics.horizontalAdvance(text)
            text_height = metrics.height()

            # Padding around text
            padding_x = 4
            padding_y = 2
            rect_width = text_width + padding_x * 2
            rect_height = text_height + padding_y * 2

            # Center the rectangle on the midpoint
            rect_x = screen_x - rect_width / 2
            rect_y = screen_y - rect_height / 2

            # Draw rounded rectangle background
            painter.setPen(QPen(QColor(0, 0, 0), 1))
            painter.setBrush(QBrush(bg_color))
            painter.drawRoundedRect(int(rect_x), int(rect_y), int(rect_width), int(rect_height), 4, 4)

            # Draw text centered
            painter.setPen(QPen(QColor(255, 255, 255)))  # White text
            text_x = screen_x - text_width / 2
            text_y = screen_y + metrics.ascent() / 2 - 1
            painter.drawText(int(text_x), int(text_y), text)

        # Restore transform
        painter.setTransform(self.get_view_transform())

    def _draw_boundary_conditions(self, painter: QPainter):
        """Draw boundary condition symbols at nodes"""
        bc_color = QColor(0, 150, 0)  # Green for BC symbols
        pen_width = 2 / self.zoom_level
        symbol_size = 12 / self.zoom_level  # Size of BC symbol

        for node_idx, (bc_x, bc_y) in self.boundary_conditions.items():
            if node_idx >= len(self.nodes):
                continue

            node = self.nodes[node_idx]
            x, y = node.x, node.y

            # Draw X constraint (vertical hatching / roller)
            if bc_x is not None:
                painter.setPen(QPen(bc_color, pen_width))
                painter.setBrush(Qt.BrushStyle.NoBrush)
                # Draw triangle pointing left (X constraint)
                tri_points = [
                    QPointF(x - node.radius - 2, y),
                    QPointF(x - node.radius - 2 - symbol_size, y - symbol_size / 2),
                    QPointF(x - node.radius - 2 - symbol_size, y + symbol_size / 2),
                ]
                painter.drawPolygon(tri_points)
                # Draw ground line
                painter.drawLine(
                    QPointF(x - node.radius - 2 - symbol_size, y - symbol_size / 2),
                    QPointF(x - node.radius - 2 - symbol_size, y + symbol_size / 2)
                )
                # If prescribed (non-zero), draw small arrow
                if bc_x != 0.0:
                    painter.setPen(QPen(QColor(200, 0, 200), pen_width))  # Magenta for prescribed
                    arrow_len = symbol_size * 0.8
                    painter.drawLine(
                        QPointF(x - node.radius - symbol_size - 8, y),
                        QPointF(x - node.radius - symbol_size - 8 - arrow_len, y)
                    )

            # Draw Y constraint (horizontal hatching / pin)
            if bc_y is not None:
                painter.setPen(QPen(bc_color, pen_width))
                painter.setBrush(Qt.BrushStyle.NoBrush)
                # Draw triangle pointing down (Y constraint)
                tri_points = [
                    QPointF(x, y - node.radius - 2),
                    QPointF(x - symbol_size / 2, y - node.radius - 2 - symbol_size),
                    QPointF(x + symbol_size / 2, y - node.radius - 2 - symbol_size),
                ]
                painter.drawPolygon(tri_points)
                # Draw ground line
                painter.drawLine(
                    QPointF(x - symbol_size / 2, y - node.radius - 2 - symbol_size),
                    QPointF(x + symbol_size / 2, y - node.radius - 2 - symbol_size)
                )
                # If prescribed (non-zero), draw small arrow
                if bc_y != 0.0:
                    painter.setPen(QPen(QColor(200, 0, 200), pen_width))  # Magenta for prescribed
                    arrow_len = symbol_size * 0.8
                    painter.drawLine(
                        QPointF(x, y - node.radius - symbol_size - 8),
                        QPointF(x, y - node.radius - symbol_size - 8 - arrow_len)
                    )

    def _draw_point_loads(self, painter: QPainter):
        """Draw point load arrows at nodes"""
        load_color = QColor(200, 50, 50)  # Red for loads
        pen_width = 2 / self.zoom_level
        arrow_length = 40 / self.zoom_level  # Length of load arrow
        arrow_head_size = 10 / self.zoom_level

        for node_idx, (fx, fy) in self.point_loads.items():
            if node_idx >= len(self.nodes):
                continue

            node = self.nodes[node_idx]
            x, y = node.x, node.y

            # Calculate arrow direction and magnitude
            mag = math.sqrt(fx * fx + fy * fy)
            if mag < 1e-10:
                continue

            # Normalize direction
            dx = fx / mag
            dy = fy / mag

            # Arrow starts away from node and points toward it
            start_x = x - dx * (arrow_length + node.radius)
            start_y = y - dy * (arrow_length + node.radius)
            end_x = x - dx * node.radius
            end_y = y - dy * node.radius

            painter.setPen(QPen(load_color, pen_width))
            painter.setBrush(QBrush(load_color))

            # Draw arrow shaft
            painter.drawLine(QPointF(start_x, start_y), QPointF(end_x, end_y))

            # Draw arrowhead
            angle = math.atan2(dy, dx)
            arrow_angle = 0.5  # ~30 degrees

            p1_x = end_x - arrow_head_size * math.cos(angle - arrow_angle)
            p1_y = end_y - arrow_head_size * math.sin(angle - arrow_angle)
            p2_x = end_x - arrow_head_size * math.cos(angle + arrow_angle)
            p2_y = end_y - arrow_head_size * math.sin(angle + arrow_angle)

            arrow_points = [
                QPointF(end_x, end_y),
                QPointF(p1_x, p1_y),
                QPointF(p2_x, p2_y),
            ]
            painter.drawPolygon(arrow_points)

            # Draw magnitude label
            painter.resetTransform()
            label_screen_x, label_screen_y = self.world_to_screen(start_x, start_y)
            font = QFont("Arial", 9)
            painter.setFont(font)
            painter.setPen(QPen(load_color))
            label_text = f"{mag:.1f}"
            painter.drawText(int(label_screen_x - 15), int(label_screen_y - 5), label_text)
            painter.setTransform(self.get_view_transform())

    def _draw_displacement_field(self, painter: QPainter):
        """Draw displacement arrows at each node showing displacement direction and magnitude"""
        if not self.displacements or not self.original_positions:
            return

        # Draw in world space
        arrow_scale = 20.0  # Scale factor for visualization (pixels per unit displacement)
        arrow_color = QColor(255, 100, 50)  # Orange-red for displacement
        pen_width = 2 / self.zoom_level

        painter.setPen(QPen(arrow_color, pen_width))
        painter.setBrush(QBrush(arrow_color))

        for i, node in enumerate(self.nodes):
            if i >= len(self.displacements) or i >= len(self.original_positions):
                continue

            dx, dy = self.displacements[i]
            ox, oy = self.original_positions[i]

            # Skip if no displacement
            mag = math.sqrt(dx * dx + dy * dy)
            if mag < 1e-10:
                continue

            # Arrow from original position showing displacement direction
            # Scale the arrow for visibility
            arrow_dx = dx * arrow_scale
            arrow_dy = dy * arrow_scale

            # Draw from original position
            start_x, start_y = ox, oy
            end_x = start_x + arrow_dx
            end_y = start_y + arrow_dy

            # Draw arrow line
            painter.drawLine(int(start_x), int(start_y), int(end_x), int(end_y))

            # Draw arrowhead
            arrow_size = 6 / self.zoom_level
            angle = math.atan2(arrow_dy, arrow_dx)
            arrow_angle = 0.5  # radians, about 30 degrees

            # Arrowhead points
            p1_x = end_x - arrow_size * math.cos(angle - arrow_angle)
            p1_y = end_y - arrow_size * math.sin(angle - arrow_angle)
            p2_x = end_x - arrow_size * math.cos(angle + arrow_angle)
            p2_y = end_y - arrow_size * math.sin(angle + arrow_angle)

            arrow_points = [
                QPointF(end_x, end_y),
                QPointF(p1_x, p1_y),
                QPointF(p2_x, p2_y),
            ]
            painter.drawPolygon(arrow_points)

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

    def _add_connection_internal(self, idx1: int, idx2: int) -> bool:
        """Add a connection between two nodes if it doesn't exist (no history save)"""
        conn = (idx1, idx2)
        rev_conn = (idx2, idx1)
        if conn not in self.connections and rev_conn not in self.connections:
            self.connections.append(conn)
            self.connection_count_changed.emit(len(self.connections))
            return True
        return False

    def _add_connection(self, idx1: int, idx2: int):
        """Add a connection between two nodes if it doesn't exist (with history)"""
        conn = (idx1, idx2)
        rev_conn = (idx2, idx1)
        if conn not in self.connections and rev_conn not in self.connections:
            self._save_to_history()  # Save state before modification
            self.connections.append(conn)
            self.connection_count_changed.emit(len(self.connections))

    def _delete_edge(self, edge: tuple[int, int]):
        """Delete an edge"""
        self._save_to_history()  # Save state before modification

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
            self._save_to_history()  # Save state before modification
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
        self._save_to_history()  # Save state before modification

        sx, sy = self.snap_point(x, y)
        node_id = len(self.nodes)
        node = Node(sx, sy, node_id)
        self.nodes.append(node)

        # Connect to source node
        if self.draw_source_node is not None:
            self._add_connection_internal(self.draw_source_node, node_id)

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

        self._save_to_history()  # Save state before modification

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
        self.boundary_conditions.clear()
        self.point_loads.clear()
        # Clear solver results
        self.element_forces = None
        self.element_stresses = None
        self.element_strains = None
        self.element_deformations = None
        self.nodal_reactions = None
        # Reset view (keep origin centered)
        self.zoom_level = 1.0
        self.pan_offset = QPointF(self.width() / 2, self.height() / 2)
        self.panning = False
        self.pan_start = None
        self.pan_start_offset = None
        self.selection_changed.emit(False)
        self.node_count_changed.emit(0)
        self.connection_count_changed.emit(0)
        self.displacements_changed.emit(False)
        # Reset history
        self.init_history()
        self.update()

    def save_state_snapshot(self) -> dict:
        """Create a deep copy of current structure state for undo/reset"""
        return {
            'nodes': [(n.x, n.y) for n in self.nodes],
            'connections': list(self.connections),
            'displacements': list(self.displacements) if self.displacements else None,
            'original_positions': list(self.original_positions) if self.original_positions else None,
            'boundary_conditions': dict(self.boundary_conditions),
            'point_loads': dict(self.point_loads),
        }

    def restore_state_snapshot(self, snapshot: dict):
        """Restore structure from a snapshot"""
        # Clear current state (but preserve view settings)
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

        # Restore nodes
        for i, (x, y) in enumerate(snapshot['nodes']):
            node = Node(x, y, i)
            self.nodes.append(node)

        # Restore connections
        self.connections = list(snapshot['connections'])

        # Restore displacements
        if snapshot['displacements']:
            self.displacements = list(snapshot['displacements'])
            self.original_positions = list(snapshot['original_positions']) if snapshot['original_positions'] else [(n.x, n.y) for n in self.nodes]
            self.displacement_scale = 0.0
        else:
            self.displacements = None
            self.original_positions = None
            self.displacement_scale = 0.0

        # Restore boundary conditions
        self.boundary_conditions = dict(snapshot.get('boundary_conditions', {}))

        # Restore point loads
        self.point_loads = dict(snapshot.get('point_loads', {}))

        # Emit signals
        self.selection_changed.emit(False)
        self.node_count_changed.emit(len(self.nodes))
        self.connection_count_changed.emit(len(self.connections))
        self.displacements_changed.emit(self.has_displacements())
        self.update()

    def _save_to_history(self):
        """Save current state to history for undo/redo"""
        snapshot = self.save_state_snapshot()
        self.history.save_state(snapshot)
        self._emit_history_changed()

    def _emit_history_changed(self):
        """Emit signal with current undo/redo availability"""
        self.history_changed.emit(self.history.can_undo(), self.history.can_redo())

    def undo(self) -> bool:
        """Undo the last action, returns True if successful"""
        state = self.history.undo()
        if state:
            self.restore_state_snapshot(state)
            self._emit_history_changed()
            return True
        return False

    def redo(self) -> bool:
        """Redo the last undone action, returns True if successful"""
        state = self.history.redo()
        if state:
            self.restore_state_snapshot(state)
            self._emit_history_changed()
            return True
        return False

    def init_history(self):
        """Initialize history with current state (call after import or clear)"""
        snapshot = self.save_state_snapshot()
        self.history.initialize(snapshot)
        self._emit_history_changed()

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

        # Displacements (if available)
        if self.displacements and len(self.displacements) == len(self.nodes):
            lines.append("")
            lines.append("# Displacements (dx, dy per node)")
            lines.append("displacements = [")
            for i, (dx, dy) in enumerate(self.displacements):
                comma = "," if i < len(self.displacements) - 1 else ""
                lines.append(f"    [{dx:.6f}, {dy:.6f}]{comma}")
            lines.append("]")

        # Boundary conditions (if any)
        if self.boundary_conditions:
            lines.append("")
            lines.append("# Boundary conditions (node_index, bc_x, bc_y)")
            lines.append("# None = free, 0 = fixed, other = prescribed displacement")
            lines.append("boundary_conditions = [")
            bc_items = sorted(self.boundary_conditions.items())
            for i, (node_idx, (bc_x, bc_y)) in enumerate(bc_items):
                comma = "," if i < len(bc_items) - 1 else ""
                bc_x_str = "None" if bc_x is None else f"{bc_x:.6f}"
                bc_y_str = "None" if bc_y is None else f"{bc_y:.6f}"
                lines.append(f"    [{node_idx}, {bc_x_str}, {bc_y_str}]{comma}")
            lines.append("]")

        # Point loads (if any)
        if self.point_loads:
            lines.append("")
            lines.append("# Point loads (node_index, fx, fy)")
            lines.append("point_loads = [")
            load_items = sorted(self.point_loads.items())
            for i, (node_idx, (fx, fy)) in enumerate(load_items):
                comma = "," if i < len(load_items) - 1 else ""
                lines.append(f"    [{node_idx}, {fx:.6f}, {fy:.6f}]{comma}")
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

            # Find boundary conditions section (optional)
            self.boundary_conditions = {}
            bc_start = text.find("boundary_conditions")
            if bc_start != -1:
                bc_section = text[bc_start:]
                # Match [node_idx, bc_x, bc_y] where bc values can be None or numbers
                bc_rows = re.findall(r'\[(\d+),\s*(None|[\d.\-e]+),\s*(None|[\d.\-e]+)\]', bc_section)
                for row in bc_rows:
                    node_idx = int(row[0])
                    bc_x = None if row[1] == "None" else float(row[1])
                    bc_y = None if row[2] == "None" else float(row[2])
                    if node_idx < len(self.nodes):
                        self.boundary_conditions[node_idx] = (bc_x, bc_y)

            # Find point loads section (optional)
            self.point_loads = {}
            load_start = text.find("point_loads")
            if load_start != -1:
                load_section = text[load_start:]
                # Match [node_idx, fx, fy]
                load_rows = re.findall(r'\[(\d+),\s*([\d.\-e]+),\s*([\d.\-e]+)\]', load_section)
                for row in load_rows:
                    node_idx = int(row[0])
                    fx = float(row[1])
                    fy = float(row[2])
                    if node_idx < len(self.nodes):
                        self.point_loads[node_idx] = (fx, fy)

            self.node_count_changed.emit(len(self.nodes))
            self.connection_count_changed.emit(len(self.connections))
            self.displacements_changed.emit(self.has_displacements())
            # Initialize history with imported state
            self.init_history()
            self.update()
            return True

        except Exception:
            return False
