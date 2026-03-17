"""Transmission network with power-flow and congestion modeling."""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Optional

import numpy as np
from scipy.sparse import csr_matrix
from scipy.sparse.linalg import spsolve

from ercot_sim.core.types import MW, DollarsPerMWh, LMP, TransmissionConstraint
from ercot_sim.grid.node import Node
from datetime import datetime


@dataclass
class TransmissionLine:
    """A transmission element connecting two nodes."""
    line_id: str
    from_node_id: str
    to_node_id: str
    capacity_mw: MW
    reactance_pu: float  # per-unit reactance on system base
    resistance_pu: float = 0.0
    length_miles: float = 0.0
    is_monitored: bool = True

    # Runtime state
    flow_mw: MW = MW(0.0)
    loading_pct: float = 0.0

    @property
    def is_congested(self) -> bool:
        return self.loading_pct >= 95.0


class TransmissionNetwork:
    """DC power flow network model for ERCOT.

    Uses a DC power flow approximation (lossless, linearized) to compute
    nodal injections, line flows, and congestion-driven LMP decomposition.
    """

    def __init__(self) -> None:
        self.nodes: dict[str, Node] = {}
        self.lines: dict[str, TransmissionLine] = {}
        self._node_index: dict[str, int] = {}
        self._b_matrix: Optional[np.ndarray] = None
        self._ptdf: Optional[np.ndarray] = None
        self._slack_node: Optional[str] = None

    def add_node(self, node: Node) -> None:
        self.nodes[node.node_id] = node
        self._invalidate_matrices()

    def add_line(self, line: TransmissionLine) -> None:
        self.lines[line.line_id] = line
        self._invalidate_matrices()

    def set_slack(self, node_id: str) -> None:
        self._slack_node = node_id
        self._invalidate_matrices()

    def _invalidate_matrices(self) -> None:
        self._b_matrix = None
        self._ptdf = None

    def _build_index(self) -> None:
        """Assign integer indices to nodes, slack node last."""
        ordered = [nid for nid in self.nodes if nid != self._slack_node]
        if self._slack_node:
            ordered.append(self._slack_node)
        self._node_index = {nid: i for i, nid in enumerate(ordered)}

    def _build_b_matrix(self) -> np.ndarray:
        """Build the B-bus susceptance matrix (DC power flow)."""
        n = len(self.nodes)
        B = np.zeros((n, n))
        for line in self.lines.values():
            i = self._node_index[line.from_node_id]
            j = self._node_index[line.to_node_id]
            b = 1.0 / line.reactance_pu if line.reactance_pu != 0 else 0.0
            B[i, i] += b
            B[j, j] += b
            B[i, j] -= b
            B[j, i] -= b
        return B

    def _build_ptdf(self) -> np.ndarray:
        """Build Power Transfer Distribution Factors matrix.

        PTDF[l, n] = fraction of injection at node n that flows on line l.
        """
        self._build_index()
        n_nodes = len(self.nodes)
        n_lines = len(self.lines)
        slack_idx = self._node_index[self._slack_node]

        B = self._build_b_matrix()
        self._b_matrix = B

        # Remove slack row/col to get B-reduced
        mask = [i for i in range(n_nodes) if i != slack_idx]
        B_red = B[np.ix_(mask, mask)]

        # Invert B-reduced
        try:
            X = np.linalg.inv(B_red)
        except np.linalg.LinAlgError:
            X = np.linalg.pinv(B_red)

        # Expand back to full size (slack row/col = 0)
        X_full = np.zeros((n_nodes, n_nodes))
        for ri, i in enumerate(mask):
            for ci, j in enumerate(mask):
                X_full[i, j] = X[ri, ci]

        # PTDF = diag(1/x_l) @ A @ X_full
        ptdf = np.zeros((n_lines, n_nodes))
        for l_idx, line in enumerate(self.lines.values()):
            i = self._node_index[line.from_node_id]
            j = self._node_index[line.to_node_id]
            b = 1.0 / line.reactance_pu if line.reactance_pu != 0 else 0.0
            for n_idx in range(n_nodes):
                ptdf[l_idx, n_idx] = b * (X_full[i, n_idx] - X_full[j, n_idx])

        self._ptdf = ptdf
        return ptdf

    def solve_power_flow(self) -> None:
        """Run DC power flow and update line flows."""
        if self._ptdf is None:
            self._build_ptdf()

        n_nodes = len(self.nodes)
        injections = np.zeros(n_nodes)
        for nid, node in self.nodes.items():
            node.update_net_injection()
            injections[self._node_index[nid]] = float(node.net_injection_mw)

        # Line flows = PTDF @ injections
        flows = self._ptdf @ injections
        for l_idx, line in enumerate(self.lines.values()):
            line.flow_mw = MW(flows[l_idx])
            cap = float(line.capacity_mw) if line.capacity_mw > 0 else 1.0
            line.loading_pct = abs(flows[l_idx]) / cap * 100.0

    def get_congested_lines(self) -> list[TransmissionConstraint]:
        """Return binding / near-binding transmission constraints."""
        constraints = []
        for line in self.lines.values():
            if line.is_monitored and line.loading_pct >= 90.0:
                constraints.append(
                    TransmissionConstraint(
                        name=line.line_id,
                        from_node=line.from_node_id,
                        to_node=line.to_node_id,
                        limit_mw=line.capacity_mw,
                        flow_mw=line.flow_mw,
                    )
                )
        return constraints

    def compute_lmps(
        self,
        timestamp: datetime,
        system_lambda: DollarsPerMWh,
    ) -> dict[str, LMP]:
        """Compute LMPs at each node with congestion and loss components.

        Uses the shadow-price method:
          LMP_n = lambda + sum_c(mu_c * PTDF_cn) + loss_component
        """
        if self._ptdf is None:
            self._build_ptdf()

        congested = self.get_congested_lines()
        line_list = list(self.lines.values())

        # Estimate shadow prices for congested lines
        for constraint in congested:
            for l_idx, line in enumerate(line_list):
                if line.line_id == constraint.name:
                    overage = abs(float(line.flow_mw)) - float(line.capacity_mw)
                    constraint.shadow_price = DollarsPerMWh(
                        max(0.0, overage * 5.0)  # simplified penalty factor
                    )

        lmps: dict[str, LMP] = {}
        line_id_to_idx = {
            line.line_id: idx for idx, line in enumerate(line_list)
        }

        for nid in self.nodes:
            n_idx = self._node_index[nid]
            congestion_component = 0.0
            for constraint in congested:
                l_idx = line_id_to_idx.get(constraint.name)
                if l_idx is not None:
                    congestion_component += (
                        float(constraint.shadow_price) * self._ptdf[l_idx, n_idx]
                    )

            # Simplified marginal loss factor
            loss_component = 0.0
            for l_idx, line in enumerate(line_list):
                if line.resistance_pu > 0:
                    loss_component += (
                        2.0
                        * line.resistance_pu
                        * float(line.flow_mw)
                        * self._ptdf[l_idx, n_idx]
                        * 0.01  # scaling factor
                    )

            lmps[nid] = LMP(
                node_id=nid,
                timestamp=timestamp,
                energy=system_lambda,
                congestion=DollarsPerMWh(congestion_component),
                losses=DollarsPerMWh(loss_component),
            )

        return lmps
