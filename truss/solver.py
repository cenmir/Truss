"""
Truss FEM Solver

Implements the finite element method for 2D truss structures.
Based on the direct stiffness method.
"""

import numpy as np
from dataclasses import dataclass
from typing import Optional


@dataclass
class TrussResults:
    """Container for truss analysis results"""
    displacements: np.ndarray  # (n_nodes, 2) nodal displacements
    reactions: np.ndarray  # (n_nodes, 2) reaction forces
    element_forces: np.ndarray  # (n_elements,) axial forces
    element_stresses: np.ndarray  # (n_elements,) axial stresses
    element_strains: np.ndarray  # (n_elements,) axial strains
    element_deformations: np.ndarray  # (n_elements,) axial deformations
    nodal_loads: np.ndarray  # (n_nodes, 2) computed load field f = K*u


class TrussSolverError(Exception):
    """Exception raised when truss system cannot be solved"""
    pass


class TrussSolver:
    """
    2D Truss Finite Element Solver

    Computes displacements, reactions, and internal forces for
    statically determinate and indeterminate truss structures.
    """

    def __init__(self):
        self.nodes: np.ndarray = None  # (n_nodes, 2) coordinates
        self.elements: np.ndarray = None  # (n_elements, 2) node indices
        self.E: np.ndarray = None  # (n_elements,) Young's modulus
        self.A: np.ndarray = None  # (n_elements,) cross-sectional area

        self.n_nodes: int = 0
        self.n_elements: int = 0
        self.n_dofs: int = 0

        # Global stiffness matrix
        self.K: np.ndarray = None
        self.stiffness_computed: bool = False

        # Solution
        self.results: Optional[TrussResults] = None
        self.solution_computed: bool = False

    def set_geometry(self, nodes: list, elements: list):
        """
        Set the truss geometry.

        Args:
            nodes: List of (x, y) coordinates
            elements: List of (node_i, node_j) connections
        """
        self.nodes = np.array(nodes, dtype=float)
        self.elements = np.array(elements, dtype=int)
        self.n_nodes = len(nodes)
        self.n_elements = len(elements)
        self.n_dofs = self.n_nodes * 2

        # Reset computed state
        self.stiffness_computed = False
        self.solution_computed = False
        self.K = None
        self.results = None

    def set_material(self, E: float, A: float):
        """
        Set uniform material properties for all elements.

        Args:
            E: Young's modulus (e.g., MPa)
            A: Cross-sectional area (e.g., mm²)
        """
        self.E = np.full(self.n_elements, E)
        self.A = np.full(self.n_elements, A)

        # Reset computed state when material changes
        self.stiffness_computed = False
        self.solution_computed = False
        self.K = None
        self.results = None

    def compute_stiffness_matrix(self) -> np.ndarray:
        """
        Compute the global stiffness matrix.

        Returns:
            The (n_dofs, n_dofs) global stiffness matrix

        Raises:
            TrussSolverError: If geometry or material not set
        """
        if self.nodes is None or self.elements is None:
            raise TrussSolverError("Geometry not set. Call set_geometry() first.")

        if self.E is None or self.A is None:
            raise TrussSolverError("Material not set. Call set_material() first.")

        # Initialize global stiffness matrix
        self.K = np.zeros((self.n_dofs, self.n_dofs))

        # Local stiffness matrix in local coordinates (before rotation)
        # For a truss element: only axial stiffness
        Sprime = np.array([
            [1, 0, -1, 0],
            [0, 0, 0, 0],
            [-1, 0, 1, 0],
            [0, 0, 0, 0]
        ])

        for iel, (n1, n2) in enumerate(self.elements):
            # Element geometry
            r = self.nodes[n2] - self.nodes[n1]
            L = np.linalg.norm(r)

            if L < 1e-10:
                raise TrussSolverError(f"Element {iel} has zero length")

            # Direction cosines
            c, s = r / L

            # Rotation matrix (2x2 blocks)
            R = np.array([[c, -s], [s, c]])

            # Full transformation matrix (4x4)
            LT = np.block([
                [R, np.zeros((2, 2))],
                [np.zeros((2, 2)), R]
            ])

            # Element stiffness in global coordinates
            Ki = self.E[iel] * self.A[iel] / L
            Se = Ki * LT @ Sprime @ LT.T

            # DOF indices for this element
            dofs = np.array([2*n1, 2*n1+1, 2*n2, 2*n2+1])

            # Assemble into global matrix
            self.K[np.ix_(dofs, dofs)] += Se

        self.stiffness_computed = True
        return self.K

    def solve(self,
              boundary_conditions: dict,
              point_loads: dict) -> TrussResults:
        """
        Solve the truss system for displacements and forces.

        Args:
            boundary_conditions: Dict of node_idx -> (bc_x, bc_y)
                None = free, 0.0 = fixed, other = prescribed displacement
            point_loads: Dict of node_idx -> (fx, fy)

        Returns:
            TrussResults with all computed quantities

        Raises:
            TrussSolverError: If system is not solvable
        """
        if not self.stiffness_computed:
            self.compute_stiffness_matrix()

        # Initialize force and displacement vectors
        f = np.zeros(self.n_dofs)
        u = np.zeros(self.n_dofs)

        # Apply point loads
        for node_idx, (fx, fy) in point_loads.items():
            if node_idx < self.n_nodes:
                f[2*node_idx] = fx
                f[2*node_idx + 1] = fy

        # Identify free and constrained DOFs
        free_dofs = []
        fixed_dofs = []
        prescribed_dofs = []
        prescribed_values = []

        # Start with all DOFs as free
        all_dofs_free = set(range(self.n_dofs))

        for node_idx, (bc_x, bc_y) in boundary_conditions.items():
            if node_idx >= self.n_nodes:
                continue

            dof_x = 2 * node_idx
            dof_y = 2 * node_idx + 1

            # X direction
            if bc_x is not None:
                all_dofs_free.discard(dof_x)
                if bc_x == 0.0:
                    fixed_dofs.append(dof_x)
                else:
                    prescribed_dofs.append(dof_x)
                    prescribed_values.append(bc_x)

            # Y direction
            if bc_y is not None:
                all_dofs_free.discard(dof_y)
                if bc_y == 0.0:
                    fixed_dofs.append(dof_y)
                else:
                    prescribed_dofs.append(dof_y)
                    prescribed_values.append(bc_y)

        free_dofs = sorted(list(all_dofs_free))

        # Check if system is solvable
        n_free = len(free_dofs)
        n_constrained = len(fixed_dofs) + len(prescribed_dofs)

        if n_constrained == 0:
            raise TrussSolverError(
                "No boundary conditions specified. "
                "The system is unconstrained and cannot be solved."
            )

        if n_constrained < 3:
            raise TrussSolverError(
                f"Insufficient constraints: {n_constrained} DOFs constrained. "
                "Need at least 3 constraints to prevent rigid body motion."
            )

        # Set prescribed displacements
        for dof, val in zip(prescribed_dofs, prescribed_values):
            u[dof] = val

        # Modify force vector for prescribed displacements
        # f_eff = f - K * u_prescribed
        if prescribed_dofs:
            u_prescribed = np.zeros(self.n_dofs)
            for dof, val in zip(prescribed_dofs, prescribed_values):
                u_prescribed[dof] = val
            f_eff = f - self.K @ u_prescribed
        else:
            f_eff = f.copy()

        # Extract submatrices for free DOFs
        if n_free > 0:
            K_ff = self.K[np.ix_(free_dofs, free_dofs)]
            f_f = f_eff[free_dofs]

            # Check for singularity
            try:
                det = np.linalg.det(K_ff)
                if abs(det) < 1e-12:
                    raise TrussSolverError(
                        "Stiffness matrix is singular. "
                        "Check for mechanisms or insufficient constraints."
                    )

                # Solve for free displacements
                u_f = np.linalg.solve(K_ff, f_f)

                # Assemble full displacement vector
                for i, dof in enumerate(free_dofs):
                    u[dof] = u_f[i]

            except np.linalg.LinAlgError as e:
                raise TrussSolverError(f"Failed to solve system: {e}")

        # Compute reactions (internal forces at constrained DOFs)
        reactions = self.K @ u - f

        # Compute the full load field f = K*u (includes reactions at constrained DOFs)
        nodal_loads = self.K @ u

        # Compute element forces, stresses, strains
        element_forces = np.zeros(self.n_elements)
        element_stresses = np.zeros(self.n_elements)
        element_strains = np.zeros(self.n_elements)
        element_deformations = np.zeros(self.n_elements)

        for iel, (n1, n2) in enumerate(self.elements):
            # Element geometry
            r = self.nodes[n2] - self.nodes[n1]
            L = np.linalg.norm(r)
            c, s = r / L

            # Transformation to local coordinates
            T = np.array([-c, -s, c, s])

            # Element DOFs
            dofs = np.array([2*n1, 2*n1+1, 2*n2, 2*n2+1])
            ue = u[dofs]

            # Axial deformation
            delta = T @ ue

            # Axial force
            Ki = self.E[iel] * self.A[iel] / L
            N = Ki * delta

            # Strain and stress
            epsilon = delta / L
            sigma = N / self.A[iel]

            element_deformations[iel] = delta
            element_forces[iel] = N
            element_strains[iel] = epsilon
            element_stresses[iel] = sigma

        # Create results object
        self.results = TrussResults(
            displacements=u.reshape(-1, 2),
            reactions=reactions.reshape(-1, 2),
            element_forces=element_forces,
            element_stresses=element_stresses,
            element_strains=element_strains,
            element_deformations=element_deformations,
            nodal_loads=nodal_loads.reshape(-1, 2)
        )

        self.solution_computed = True
        return self.results

    def get_total_reaction(self, node_indices: list) -> tuple:
        """
        Get the total reaction force at a set of nodes.

        Args:
            node_indices: List of node indices

        Returns:
            (Rx_total, Ry_total) tuple
        """
        if self.results is None:
            raise TrussSolverError("No solution computed yet")

        Rx = 0.0
        Ry = 0.0
        for idx in node_indices:
            if idx < self.n_nodes:
                Rx += self.results.reactions[idx, 0]
                Ry += self.results.reactions[idx, 1]

        return (Rx, Ry)
