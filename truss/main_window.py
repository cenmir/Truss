"""
Main window for the Truss application
"""

from pathlib import Path
from PyQt6.QtWidgets import QMainWindow, QMessageBox, QFileDialog
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QDoubleValidator
from PyQt6 import uic

from truss.canvas_widget import CanvasWidget, Mode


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

        # Displacement controls
        self.scaleSlider.valueChanged.connect(self._on_scale_slider_changed)
        self.scaleEdit.editingFinished.connect(self._on_scale_edit_changed)
        self.showUndeformedCheckbox.toggled.connect(self.canvas.set_show_undeformed)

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

        # Update label
        if mode == Mode.DRAW:
            self.modeLabel.setText("Mode: DRAW")
            self.modeLabel.setStyleSheet("color: red; font-weight: bold;")
        elif mode == Mode.CONNECT:
            self.modeLabel.setText("Mode: CONNECT")
            self.modeLabel.setStyleSheet("color: blue; font-weight: bold;")
        else:
            self.modeLabel.setText("Mode: Normal")
            self.modeLabel.setStyleSheet("color: green; font-weight: bold;")

    def _on_selection_changed(self, has_selection: bool):
        self.deleteNodeBtn.setEnabled(has_selection)
        self._update_status()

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

            if self.canvas.import_from_text(text):
                # Save imported state for reset functionality
                self.imported_state = self.canvas.save_state_snapshot()
                self.resetBtn.setEnabled(True)

                n = len(self.canvas.nodes)
                c = len(self.canvas.connections)
                has_disp = self.canvas.has_displacements()
                msg = f"Data imported successfully!\n\nNodes: {n}\nConnections: {c}"
                if has_disp:
                    msg += "\nDisplacements: Yes"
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
