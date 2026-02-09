# Truss

A PyQt6-based 2D truss editor for creating and analyzing FEM (Finite Element Method) truss structures.

![Truss Demo](Truss.gif)

## Installation

```bash
pip install -r requirements.txt
python main.py
```

## Tutorial: Creating Your First Truss

### 1. Draw Nodes
Press `Space` to enter **Draw mode**, then click on the canvas to place nodes. Each new node automatically connects to the previous one.

### 2. Add Connections
Press `C` to enter **Connect mode**. Click two nodes to create an element between them. Click an existing connection to delete it.

### 3. Apply Boundary Conditions
Select node(s) and use the **BC** panel to fix degrees of freedom:
- `0` = fixed (no displacement)
- `None` = free
- Other values = prescribed displacement

### 4. Apply Loads
Select node(s) and use the **Load** panel to apply forces (in N) in the X and Y directions.

### 5. Set Material Properties
In the **Solver** panel, set:
- **E**: Young's modulus (MPa)
- **A**: Cross-sectional area (mm²)

### 6. Solve
Click **Solve** to compute displacements. Use the field visualization radio buttons to view:
- Displacement, Force, Stress, or Strain fields

### 7. Save/Load
Press `E` to export or `I` to import files. Supported formats:
- `.truss` - Native format with full solver results
- `.inp` - Abaqus input format for FEM software compatibility

## Keyboard Shortcuts

| Key | Action |
|-----|--------|
| `Space` | Toggle Draw mode |
| `C` | Toggle Connect mode |
| `G` | Toggle grid |
| `Delete` | Delete selected nodes |
| `Ctrl+Z` | Undo |
| `Ctrl+Y` | Redo |
| `E` | Export (.truss, .inp) |
| `I` | Import (.truss, .inp) |

## File Formats

### `.truss` (Native)
Python list syntax with **1-based indexing**, includes solver results:

```python
coordinates = [[0.0, 0.0], [100.0, 0.0], [50.0, 50.0]]
connections = [[1, 2], [2, 3], [3, 1]]
boundary_conditions = [[1, 0, 0]]  # Node 1 fixed in X and Y
point_loads = [[3, 0, -1000]]      # 1000 N downward on node 3
```

### `.inp` (Abaqus)
Standard Abaqus input format for interoperability with FEM software.

## Related Projects

This project follows conventions from [MechanicsKit](https://github.com/cenmir/MechanicsKit) for 1-based indexing and visualization.
