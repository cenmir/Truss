"""
Main window for the Truss application
"""

from pathlib import Path
from PyQt6.QtWidgets import QMainWindow, QMessageBox, QFileDialog
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QDoubleValidator
from PyQt6 import uic

from truss.canvas_widget import CanvasWidget, Mode
from truss.solver import TrussSolver, TrussSolverError


class MainWindow(QMainWindow):
    def __init__(self, version: str):
        super().__init__()

        self.version = version

        # Load UI file
        ui_path = Path(__file__).parent / "ui" / "main_window.ui"
        uic.loadUi(ui_path, self)

        # Set window title with version
        self.setWindowTitle(f"Truss v{version}")

        # Create and add canvas widget
        self.canvas = CanvasWidget()
        self.canvasLayout.addWidget(self.canvas)

        # Prevent buttons from keeping focus (so Space doesn't re-trigger them)
        self.drawModeBtn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.connectModeBtn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.deleteNodeBtn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.exportBtn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.importBtn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.clearBtn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.resetBtn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.manualDispModeBtn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.applyDispBtn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.bcModeBtn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.applyBcBtn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.clearBcBtn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.loadModeBtn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.applyLoadBtn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.clearLoadBtn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.computeStiffnessBtn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.computeDisplacementsBtn.setFocusPolicy(Qt.FocusPolicy.NoFocus)

        # Solver instance
        self.solver = TrussSolver()

        # Setup material property validators
        self.eModEdit.setValidator(QDoubleValidator(0.0, 1e12, 2))
        self.areaEdit.setValidator(QDoubleValidator(0.0, 1e12, 2))

        # Setup displacement edit validators
        self.dispXEdit.setValidator(QDoubleValidator())
        self.dispYEdit.setValidator(QDoubleValidator())

        # Setup load edit validators
        self.loadFxEdit.setValidator(QDoubleValidator())
        self.loadFyEdit.setValidator(QDoubleValidator())

        # State for reset functionality
        self.imported_state: dict | None = None

        # Setup scale edit validator
        self.scaleEdit.setValidator(QDoubleValidator(0.0, 1000.0, 2))

        # Connect signals
        self._connect_signals()

        # Initial status
        self._update_status()
        self._update_mode_display(Mode.NORMAL)

    def _connect_signals(self):
        # Button signals
        self.drawModeBtn.clicked.connect(self._toggle_draw_mode)
        self.connectModeBtn.clicked.connect(self._toggle_connect_mode)
        self.deleteNodeBtn.clicked.connect(self.canvas.delete_selected_node)
        self.exportBtn.clicked.connect(self._export_data)
        self.importBtn.clicked.connect(self._import_data)
        self.clearBtn.clicked.connect(self._clear_all)
        self.resetBtn.clicked.connect(self._reset_to_imported)
        self.showGridCheckbox.toggled.connect(self.canvas.set_grid_visible)
        self.snapToGridCheckbox.toggled.connect(self.canvas.set_snap_to_grid)
        self.showNodeNumbersCheckbox.toggled.connect(self.canvas.set_show_node_numbers)
        self.showElementNumbersCheckbox.toggled.connect(self.canvas.set_show_element_numbers)

        # Canvas signals
        self.canvas.node_count_changed.connect(self._update_status)
        self.canvas.connection_count_changed.connect(self._update_status)
        self.canvas.selection_changed.connect(self._on_selection_changed)
        self.canvas.mode_changed.connect(self._update_mode_display)
        self.canvas.grid_toggled.connect(self._on_grid_toggled)
        self.canvas.displacements_changed.connect(self._on_displacements_changed)
        self.canvas.node_moved.connect(self._update_status)

        # Displacement controls
        self.scaleSlider.valueChanged.connect(self._on_scale_slider_changed)
        self.scaleEdit.editingFinished.connect(self._on_scale_edit_changed)
        self.showUndeformedCheckbox.toggled.connect(self.canvas.set_show_undeformed)

        # Manual displacement controls
        self.manualDispModeBtn.clicked.connect(self._toggle_manual_disp_mode)
        self.applyDispBtn.clicked.connect(self._apply_manual_displacement)
        self.canvas.node_moved.connect(self._update_disp_fields_from_drag)
        self.dispAmpSlider.valueChanged.connect(self._on_disp_amp_changed)

        # Field visualization (radio buttons)
        self.showNoneRadio.toggled.connect(self._on_field_vis_changed)
        self.showDispFieldRadio.toggled.connect(self._on_field_vis_changed)
        self.showForceFieldRadio.toggled.connect(self._on_field_vis_changed)
        self.showStressFieldRadio.toggled.connect(self._on_field_vis_changed)
        self.showStrainFieldRadio.toggled.connect(self._on_field_vis_changed)

        # Boundary condition controls
        self.bcModeBtn.clicked.connect(self._toggle_bc_mode)
        self.applyBcBtn.clicked.connect(self._apply_boundary_condition)
        self.clearBcBtn.clicked.connect(self._clear_boundary_condition)
        self.canvas.selection_changed.connect(self._update_bc_ui)

        # Point load controls
        self.loadModeBtn.clicked.connect(self._toggle_load_mode)
        self.applyLoadBtn.clicked.connect(self._apply_point_load)
        self.clearLoadBtn.clicked.connect(self._clear_point_load)
        self.canvas.selection_changed.connect(self._update_load_ui)

        # Solver controls
        self.computeStiffnessBtn.clicked.connect(self._compute_stiffness)
        self.computeDisplacementsBtn.clicked.connect(self._compute_displacements)

        # Invalidate solution when structure changes
        self.canvas.node_count_changed.connect(self._invalidate_solution)
        self.canvas.connection_count_changed.connect(self._invalidate_solution)

    def keyPressEvent(self, event):
        key = event.key()
        modifiers = event.modifiers()

        # Ctrl+Z for undo, Ctrl+Y for redo
        if modifiers & Qt.KeyboardModifier.ControlModifier:
            if key == Qt.Key.Key_Z:
                self._undo()
                return
            elif key == Qt.Key.Key_Y:
                self._redo()
                return

        if key == Qt.Key.Key_Space:
            self._toggle_draw_mode()
        elif key == Qt.Key.Key_C:
            self._toggle_connect_mode()
        elif key == Qt.Key.Key_G:
            self.canvas.toggle_grid()
        elif key in (Qt.Key.Key_Backspace, Qt.Key.Key_Delete):
            self.canvas.delete_selected_node()
        elif key == Qt.Key.Key_E:
            self._export_data()
        elif key == Qt.Key.Key_I:
            self._import_data()
        else:
            super().keyPressEvent(event)

    def _undo(self):
        """Undo the last action"""
        self.canvas.undo()

    def _redo(self):
        """Redo the last undone action"""
        self.canvas.redo()

    def _toggle_draw_mode(self):
        if self.canvas.mode == Mode.DRAW:
            self.canvas.set_mode(Mode.NORMAL)
        else:
            self.canvas.set_mode(Mode.DRAW)

    def _toggle_connect_mode(self):
        if self.canvas.mode == Mode.CONNECT:
            self.canvas.set_mode(Mode.NORMAL)
        else:
            self.canvas.set_mode(Mode.CONNECT)

    def _update_mode_display(self, mode: Mode):
        # Update button states
        self.drawModeBtn.setChecked(mode == Mode.DRAW)
        self.connectModeBtn.setChecked(mode == Mode.CONNECT)
        self.manualDispModeBtn.setChecked(mode == Mode.MANUAL_DISP)
        self.bcModeBtn.setChecked(mode == Mode.BC_MODE)
        self.loadModeBtn.setChecked(mode == Mode.LOAD_MODE)

        # Update label
        if mode == Mode.DRAW:
            self.modeLabel.setText("Mode: DRAW")
            self.modeLabel.setStyleSheet("color: red; font-weight: bold;")
        elif mode == Mode.CONNECT:
            self.modeLabel.setText("Mode: CONNECT")
            self.modeLabel.setStyleSheet("color: blue; font-weight: bold;")
        elif mode == Mode.MANUAL_DISP:
            self.modeLabel.setText("Mode: DISP EDIT")
            self.modeLabel.setStyleSheet("color: purple; font-weight: bold;")
        elif mode == Mode.BC_MODE:
            self.modeLabel.setText("Mode: SET BC")
            self.modeLabel.setStyleSheet("color: #008800; font-weight: bold;")
        elif mode == Mode.LOAD_MODE:
            self.modeLabel.setText("Mode: SET LOAD")
            self.modeLabel.setStyleSheet("color: #cc3300; font-weight: bold;")
        else:
            self.modeLabel.setText("Mode: Normal")
            self.modeLabel.setStyleSheet("color: green; font-weight: bold;")

        # Update BC and Load UI when mode changes
        self._update_bc_ui()
        self._update_load_ui()

    def _on_selection_changed(self, has_selection: bool):
        self.deleteNodeBtn.setEnabled(has_selection)
        self._update_status()
        self._update_manual_disp_ui()

    def _on_grid_toggled(self, visible: bool):
        self.showGridCheckbox.setChecked(visible)

    def _on_displacements_changed(self, has_displacements: bool):
        """Enable/disable displacement controls based on data availability"""
        self.displacementGroup.setEnabled(has_displacements)
        if not has_displacements:
            self.scaleSlider.setValue(0)
            self.currentScaleLabel.setText("Scale: 0.00")
            self.showUndeformedCheckbox.setChecked(False)

    def _on_scale_slider_changed(self, value: int):
        """Handle slider value change (0-100) -> actual scale"""
        try:
            max_scale = float(self.scaleEdit.text())
        except ValueError:
            max_scale = 1.0
        scale = (value / 100.0) * max_scale
        self.currentScaleLabel.setText(f"Scale: {scale:.2f}")
        self.canvas.set_displacement_scale(scale)

    def _on_scale_edit_changed(self):
        """Handle max scale edit change - update slider behavior"""
        # Just trigger a slider update to recalculate the actual scale
        self._on_scale_slider_changed(self.scaleSlider.value())

    def _update_status(self, _=None):
        node_count = len(self.canvas.nodes)
        conn_count = len(self.canvas.connections)
        base_msg = f"Nodes: {node_count} | Connections: {conn_count}"

        # Show selected node info if single node selected
        node_info = self.canvas.get_selected_node_info()
        if node_info:
            msg = f"{base_msg} | Node {node_info['index']}: ({node_info['x']:.1f}, {node_info['y']:.1f})"
            if 'dx' in node_info:
                msg += f" | Disp: ({node_info['dx']:.4f}, {node_info['dy']:.4f})"
            self.statusbar.showMessage(msg)
        else:
            self.statusbar.showMessage(base_msg)

    def _export_data(self):
        text = self.canvas.export_to_text()
        if text is None:
            QMessageBox.information(self, "Export", "No nodes to export!")
            return

        file_path, _ = QFileDialog.getSaveFileName(
            self,
            "Export Data",
            "",
            "Truss files (*.truss);;Text files (*.txt);;All files (*.*)"
        )

        if file_path:
            with open(file_path, "w") as f:
                f.write(text)

            n = len(self.canvas.nodes)
            c = len(self.canvas.connections)
            QMessageBox.information(
                self,
                "Export",
                f"Data exported successfully!\n\nNodes: {n}\nConnections: {c}"
            )

    def _import_data(self):
        file_path, _ = QFileDialog.getOpenFileName(
            self,
            "Import Data",
            "",
            "Truss files (*.truss);;Text files (*.txt);;All files (*.*)"
        )

        if file_path:
            with open(file_path, "r") as f:
                text = f.read()

            # Temporarily disconnect invalidation signals during import
            # to preserve solver results from the file
            self.canvas.node_count_changed.disconnect(self._invalidate_solution)
            self.canvas.connection_count_changed.disconnect(self._invalidate_solution)

            success = self.canvas.import_from_text(text)

            # Reconnect invalidation signals
            self.canvas.node_count_changed.connect(self._invalidate_solution)
            self.canvas.connection_count_changed.connect(self._invalidate_solution)

            if success:
                # Save imported state for reset functionality
                self.imported_state = self.canvas.save_state_snapshot()
                self.resetBtn.setEnabled(True)

                n = len(self.canvas.nodes)
                c = len(self.canvas.connections)
                has_disp = self.canvas.has_displacements()
                has_solver_results = self.canvas.element_forces is not None
                msg = f"Data imported successfully!\n\nNodes: {n}\nConnections: {c}"
                if has_disp:
                    msg += "\nDisplacements: Yes"
                if has_solver_results:
                    msg += "\nSolver results: Yes"
                    # Enable field visualization radio buttons
                    self.showForceFieldRadio.setEnabled(True)
                    self.showStressFieldRadio.setEnabled(True)
                    self.showStrainFieldRadio.setEnabled(True)
                QMessageBox.information(self, "Import", msg)
            else:
                QMessageBox.warning(
                    self,
                    "Import Error",
                    "Failed to parse the file. Make sure it contains 'coordinates' and 'connections' arrays."
                )

    def _clear_all(self):
        if len(self.canvas.nodes) == 0:
            return

        reply = QMessageBox.question(
            self,
            "Clear All",
            "Are you sure you want to clear all nodes and connections?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No
        )

        if reply == QMessageBox.StandardButton.Yes:
            self.canvas.clear_all()
            self.imported_state = None
            self.resetBtn.setEnabled(False)

    def _reset_to_imported(self):
        """Reset structure to the last imported state"""
        if self.imported_state is None:
            return

        reply = QMessageBox.question(
            self,
            "Reset to Imported",
            "Are you sure you want to reset to the imported state? All changes will be lost.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No
        )

        if reply == QMessageBox.StandardButton.Yes:
            self.canvas.restore_state_snapshot(self.imported_state)
            # Reset displacement slider
            self.scaleSlider.setValue(0)

    def _toggle_manual_disp_mode(self):
        """Toggle manual displacement editing mode"""
        if self.canvas.mode == Mode.MANUAL_DISP:
            self.canvas.set_mode(Mode.NORMAL)
        else:
            # Initialize the amplification slider and apply scale when entering manual mode
            scale = self.dispAmpSlider.value() / 10.0
            self.canvas.set_mode(Mode.MANUAL_DISP)
            self.canvas.set_displacement_scale(scale)

    def _update_manual_disp_ui(self):
        """Update manual displacement UI based on current selection"""
        node_info = self.canvas.get_selected_node_info()
        in_manual_mode = self.canvas.mode == Mode.MANUAL_DISP

        if node_info and in_manual_mode:
            # Single node selected in manual mode - enable editing
            self.selectedNodeLabel.setText(f"Node {node_info['index']}")
            self.dispXEdit.setEnabled(True)
            self.dispYEdit.setEnabled(True)
            self.applyDispBtn.setEnabled(True)

            # Show current displacement values
            dx = node_info.get('dx', 0.0)
            dy = node_info.get('dy', 0.0)
            self.dispXEdit.setText(f"{dx:.6f}")
            self.dispYEdit.setText(f"{dy:.6f}")
        else:
            # No single node selected or not in manual mode
            self.selectedNodeLabel.setText("No node selected")
            self.dispXEdit.setEnabled(False)
            self.dispYEdit.setEnabled(False)
            self.applyDispBtn.setEnabled(False)
            self.dispXEdit.clear()
            self.dispYEdit.clear()

    def _apply_manual_displacement(self):
        """Apply entered displacement values to selected node"""
        node_info = self.canvas.get_selected_node_info()
        if not node_info:
            return

        try:
            dx = float(self.dispXEdit.text()) if self.dispXEdit.text() else 0.0
            dy = float(self.dispYEdit.text()) if self.dispYEdit.text() else 0.0
        except ValueError:
            return

        self.canvas.set_node_displacement(node_info['index'], dx, dy)
        self._update_status()

    def _update_disp_fields_from_drag(self):
        """Update displacement fields when node is dragged in manual mode"""
        if self.canvas.mode != Mode.MANUAL_DISP:
            return

        node_info = self.canvas.get_selected_node_info()
        if not node_info:
            return

        # Calculate displacement from drag
        idx = node_info['index']
        if self.canvas.original_positions and idx < len(self.canvas.original_positions):
            ox, oy = self.canvas.original_positions[idx]
            node = self.canvas.nodes[idx]
            # Current position - original position = total displacement at current scale
            # But we want the raw displacement, so divide by scale
            scale = self.canvas.displacement_scale if self.canvas.displacement_scale != 0 else 1.0
            dx = (node.x - ox) / scale
            dy = (node.y - oy) / scale

            # Update the displacement field
            self.canvas.displacements[idx] = (dx, dy)

            # Update the text fields
            self.dispXEdit.setText(f"{dx:.6f}")
            self.dispYEdit.setText(f"{dy:.6f}")

    def _on_disp_amp_changed(self, value: int):
        """Handle amplification slider change in manual displacement mode"""
        # Slider value 1-100 maps to scale 0.1-10.0
        scale = value / 10.0
        self.dispScaleLabel.setText(f"Amplification: {scale:.1f}")

        if self.canvas.mode == Mode.MANUAL_DISP:
            self.canvas.set_displacement_scale(scale)

    def _toggle_bc_mode(self):
        """Toggle boundary condition editing mode"""
        if self.canvas.mode == Mode.BC_MODE:
            self.canvas.set_mode(Mode.NORMAL)
        else:
            self.canvas.set_mode(Mode.BC_MODE)

    def _update_bc_ui(self, _has_selection: bool = False):
        """Update boundary condition UI based on current selection and mode"""
        in_bc_mode = self.canvas.mode == Mode.BC_MODE
        selected_nodes = self.canvas.selected_nodes

        if in_bc_mode and selected_nodes:
            # Show selected nodes
            node_list = sorted(selected_nodes)
            if len(node_list) == 1:
                self.bcSelectedLabel.setText(f"Node {node_list[0]}")
            else:
                self.bcSelectedLabel.setText(f"Nodes: {', '.join(map(str, node_list))}")

            # Enable editing
            self.bcXEdit.setEnabled(True)
            self.bcYEdit.setEnabled(True)
            self.applyBcBtn.setEnabled(True)
            self.clearBcBtn.setEnabled(True)

            # Show existing BC values if single node selected
            if len(node_list) == 1:
                bc = self.canvas.get_boundary_condition(node_list[0])
                if bc:
                    bc_x, bc_y = bc
                    self.bcXEdit.setText("" if bc_x is None else str(bc_x))
                    self.bcYEdit.setText("" if bc_y is None else str(bc_y))
                else:
                    self.bcXEdit.clear()
                    self.bcYEdit.clear()
            else:
                # Multiple nodes - clear fields
                self.bcXEdit.clear()
                self.bcYEdit.clear()
        else:
            # Not in BC mode or no selection
            self.bcSelectedLabel.setText("No nodes selected")
            self.bcXEdit.setEnabled(False)
            self.bcYEdit.setEnabled(False)
            self.applyBcBtn.setEnabled(False)
            self.clearBcBtn.setEnabled(False)
            self.bcXEdit.clear()
            self.bcYEdit.clear()

    def _apply_boundary_condition(self):
        """Apply boundary conditions to selected nodes"""
        if self.canvas.mode != Mode.BC_MODE:
            return

        selected_nodes = self.canvas.selected_nodes
        if not selected_nodes:
            return

        # Parse BC values (empty = None/free, number = that value)
        bc_x_text = self.bcXEdit.text().strip()
        bc_y_text = self.bcYEdit.text().strip()

        bc_x = None if bc_x_text == "" else float(bc_x_text)
        bc_y = None if bc_y_text == "" else float(bc_y_text)

        # Apply to all selected nodes
        for node_idx in selected_nodes:
            self.canvas.set_boundary_condition(node_idx, bc_x, bc_y)

    def _clear_boundary_condition(self):
        """Clear boundary conditions from selected nodes"""
        if self.canvas.mode != Mode.BC_MODE:
            return

        selected_nodes = self.canvas.selected_nodes
        if not selected_nodes:
            return

        for node_idx in list(selected_nodes):
            self.canvas.clear_boundary_condition(node_idx)

        # Update UI
        self._update_bc_ui()

    def _toggle_load_mode(self):
        """Toggle point load editing mode"""
        if self.canvas.mode == Mode.LOAD_MODE:
            self.canvas.set_mode(Mode.NORMAL)
        else:
            self.canvas.set_mode(Mode.LOAD_MODE)

    def _update_load_ui(self, _has_selection: bool = False):
        """Update point load UI based on current selection and mode"""
        in_load_mode = self.canvas.mode == Mode.LOAD_MODE
        selected_nodes = self.canvas.selected_nodes

        if in_load_mode and selected_nodes:
            # Show selected nodes
            node_list = sorted(selected_nodes)
            if len(node_list) == 1:
                self.loadSelectedLabel.setText(f"Node {node_list[0]}")
            else:
                self.loadSelectedLabel.setText(f"Nodes: {', '.join(map(str, node_list))}")

            # Enable editing
            self.loadFxEdit.setEnabled(True)
            self.loadFyEdit.setEnabled(True)
            self.applyLoadBtn.setEnabled(True)
            self.clearLoadBtn.setEnabled(True)

            # Show existing load values if single node selected
            if len(node_list) == 1:
                load = self.canvas.get_point_load(node_list[0])
                if load:
                    fx, fy = load
                    self.loadFxEdit.setText(str(fx))
                    self.loadFyEdit.setText(str(fy))
                else:
                    self.loadFxEdit.clear()
                    self.loadFyEdit.clear()
            else:
                # Multiple nodes - clear fields
                self.loadFxEdit.clear()
                self.loadFyEdit.clear()
        else:
            # Not in load mode or no selection
            self.loadSelectedLabel.setText("No nodes selected")
            self.loadFxEdit.setEnabled(False)
            self.loadFyEdit.setEnabled(False)
            self.applyLoadBtn.setEnabled(False)
            self.clearLoadBtn.setEnabled(False)
            self.loadFxEdit.clear()
            self.loadFyEdit.clear()

    def _apply_point_load(self):
        """Apply point load to selected nodes"""
        if self.canvas.mode != Mode.LOAD_MODE:
            return

        selected_nodes = self.canvas.selected_nodes
        if not selected_nodes:
            return

        # Parse load values (empty = 0)
        fx_text = self.loadFxEdit.text().strip()
        fy_text = self.loadFyEdit.text().strip()

        try:
            fx = float(fx_text) if fx_text else 0.0
            fy = float(fy_text) if fy_text else 0.0
        except ValueError:
            return

        # Apply to all selected nodes
        for node_idx in selected_nodes:
            self.canvas.set_point_load(node_idx, fx, fy)

    def _clear_point_load(self):
        """Clear point loads from selected nodes"""
        if self.canvas.mode != Mode.LOAD_MODE:
            return

        selected_nodes = self.canvas.selected_nodes
        if not selected_nodes:
            return

        for node_idx in list(selected_nodes):
            self.canvas.clear_point_load(node_idx)

        # Update UI
        self._update_load_ui()

    def _on_field_vis_changed(self, checked: bool):
        """Handle field visualization radio button changes"""
        if not checked:
            return  # Only respond to the newly checked button

        # Clear all field visualizations
        self.canvas.set_show_displacement_field(False)
        self.canvas.set_show_force_field(False)
        self.canvas.set_show_stress_field(False)
        self.canvas.set_show_strain_field(False)

        # Enable the selected visualization
        if self.showDispFieldRadio.isChecked():
            self.canvas.set_show_displacement_field(True)
        elif self.showForceFieldRadio.isChecked():
            self.canvas.set_show_force_field(True)
        elif self.showStressFieldRadio.isChecked():
            self.canvas.set_show_stress_field(True)
        elif self.showStrainFieldRadio.isChecked():
            self.canvas.set_show_strain_field(True)

    def _invalidate_solution(self, _value=None):
        """Invalidate the current solution when structure changes"""
        self.solver = TrussSolver()
        self.canvas.clear_solver_results()
        # Disable field visualization radio buttons and reset to None
        self.showForceFieldRadio.setEnabled(False)
        self.showStressFieldRadio.setEnabled(False)
        self.showStrainFieldRadio.setEnabled(False)
        self.showNoneRadio.setChecked(True)
        self._update_solver_status()

    def _update_solver_status(self):
        """Update solver status labels"""
        if self.solver.stiffness_computed:
            self.stiffnessStatusLabel.setText("Stiffness: Computed")
            self.stiffnessStatusLabel.setStyleSheet("color: green;")
            self.computeDisplacementsBtn.setEnabled(True)
        else:
            self.stiffnessStatusLabel.setText("Stiffness: Not computed")
            self.stiffnessStatusLabel.setStyleSheet("color: gray;")
            self.computeDisplacementsBtn.setEnabled(False)

        if self.solver.solution_computed:
            self.displacementsStatusLabel.setText("Displacements: Computed")
            self.displacementsStatusLabel.setStyleSheet("color: green;")
        else:
            self.displacementsStatusLabel.setText("Displacements: Not computed")
            self.displacementsStatusLabel.setStyleSheet("color: gray;")

    def _compute_stiffness(self):
        """Compute the global stiffness matrix"""
        # Get nodes and elements from canvas
        nodes = [(n.x, n.y) for n in self.canvas.nodes]
        elements = list(self.canvas.connections)

        if len(nodes) < 2:
            QMessageBox.warning(
                self,
                "Cannot Compute",
                "Need at least 2 nodes to compute stiffness matrix."
            )
            return

        if len(elements) < 1:
            QMessageBox.warning(
                self,
                "Cannot Compute",
                "Need at least 1 element to compute stiffness matrix."
            )
            return

        # Get material properties
        try:
            E = float(self.eModEdit.text()) if self.eModEdit.text() else 210000.0
            A = float(self.areaEdit.text()) if self.areaEdit.text() else 100.0
        except ValueError:
            QMessageBox.warning(
                self,
                "Invalid Input",
                "Please enter valid numbers for E and A."
            )
            return

        # Set up solver
        self.solver.set_geometry(nodes, elements)
        self.solver.set_material(E, A)

        try:
            self.solver.compute_stiffness_matrix()
            self._update_solver_status()
        except TrussSolverError as e:
            QMessageBox.critical(
                self,
                "Solver Error",
                str(e)
            )

    def _compute_displacements(self):
        """Compute displacements from loads and boundary conditions"""
        if not self.solver.stiffness_computed:
            QMessageBox.warning(
                self,
                "Cannot Compute",
                "Please compute stiffness matrix first."
            )
            return

        # Check for boundary conditions
        if not self.canvas.boundary_conditions:
            QMessageBox.warning(
                self,
                "Cannot Compute",
                "No boundary conditions defined. "
                "Please set at least 3 DOF constraints to prevent rigid body motion."
            )
            return

        # Check for loads
        if not self.canvas.point_loads:
            QMessageBox.warning(
                self,
                "Cannot Compute",
                "No point loads defined. Please apply at least one load."
            )
            return

        try:
            results = self.solver.solve(
                self.canvas.boundary_conditions,
                self.canvas.point_loads
            )

            # Update canvas with computed displacements
            displacements = [(d[0], d[1]) for d in results.displacements]
            self.canvas.displacements = displacements
            self.canvas.original_positions = [(n.x, n.y) for n in self.canvas.nodes]
            self.canvas.displacements_changed.emit(True)

            # Store element results for visualization
            self.canvas.set_solver_results(
                results.element_forces,
                results.element_stresses,
                results.element_strains,
                results.element_deformations,
                results.reactions
            )

            # Enable field visualization radio buttons
            self.showForceFieldRadio.setEnabled(True)
            self.showStressFieldRadio.setEnabled(True)
            self.showStrainFieldRadio.setEnabled(True)

            self._update_solver_status()
            self._update_status()

            # Show summary
            max_disp = max(
                (d[0]**2 + d[1]**2)**0.5 for d in displacements
            )
            max_stress = max(abs(s) for s in results.element_stresses)
            QMessageBox.information(
                self,
                "Solution Complete",
                f"Displacements computed successfully.\n"
                f"Maximum displacement: {max_disp:.4f}\n"
                f"Maximum stress: {max_stress:.2f}"
            )

        except TrussSolverError as e:
            QMessageBox.critical(
                self,
                "Solver Error",
                str(e)
            )
