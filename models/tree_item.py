"""Pure-Python 4-tier estimate tree model, recursive rollup, cloning, and aggregation."""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from typing import Iterator

LEVEL_LARGE = 1
LEVEL_MEDIUM = 2
LEVEL_SMALL = 3
LEVEL_DETAIL = 4

LEVEL_LABELS: dict[int, str] = {
    LEVEL_LARGE: "大分類",
    LEVEL_MEDIUM: "中分類",
    LEVEL_SMALL: "小分類",
    LEVEL_DETAIL: "詳細項目",
}

DEFAULT_NEW_NODE_NAMES: dict[int, str] = {
    LEVEL_LARGE: "",
    LEVEL_MEDIUM: "",
    LEVEL_SMALL: "",
    LEVEL_DETAIL: "",
}


def generate_uid() -> str:
    """Generate a unique string identifier for a tree node."""
    return uuid.uuid4().hex


@dataclass
class EstimateNode:
    """Represents a node in the strict 4-tier WBS estimate hierarchy."""

    name: str
    level: int
    uid: str = field(default_factory=generate_uid)
    db_id: int | None = None
    type_id: int | None = None
    type_name: str = ""
    manual_man_days: float = 0.0
    remarks: str = ""
    children: list[EstimateNode] = field(default_factory=list)

    def __post_init__(self) -> None:
        if self.level not in LEVEL_LABELS:
            raise ValueError(f"Invalid hierarchy level: {self.level}. Must be 1..4.")
        if self.level == LEVEL_DETAIL and self.children:
            raise ValueError("Detail items (Level 4) cannot have child nodes.")
        self.manual_man_days = float(self.manual_man_days or 0.0)

    @property
    def level_label(self) -> str:
        return LEVEL_LABELS[self.level]

    @property
    def is_detail(self) -> bool:
        return self.level == LEVEL_DETAIL

    @property
    def can_add_child(self) -> bool:
        return self.level < LEVEL_DETAIL

    @property
    def man_days(self) -> float:
        """Return manual man-days for Level 4, or recursive sum of children for Levels 1..3."""
        if self.level == LEVEL_DETAIL:
            return float(self.manual_man_days)
        return float(sum(child.man_days for child in self.children))

    def add_child(self, child: EstimateNode) -> EstimateNode:
        """Append a child node, enforcing strict 4-tier parent-child level progression."""
        if not self.can_add_child:
            raise ValueError("Cannot add child to a Level 4 detail item.")
        if child.level != self.level + 1:
            raise ValueError(
                f"Expected child level {self.level + 1} for parent level {self.level}, "
                f"got {child.level}."
            )
        self.children.append(child)
        return child

    def create_child(
        self,
        name: str | None = None,
        *,
        type_id: int | None = None,
        type_name: str = "",
        manual_man_days: float = 0.0,
        remarks: str = "",
    ) -> EstimateNode:
        """Create and attach a new child node at level + 1."""
        if not self.can_add_child:
            raise ValueError("Cannot create child under a Level 4 detail item.")
        child_level = self.level + 1
        node_name = name if name is not None else DEFAULT_NEW_NODE_NAMES[child_level]
        child = EstimateNode(
            name=node_name,
            level=child_level,
            type_id=type_id if child_level == LEVEL_DETAIL else None,
            type_name=type_name if child_level == LEVEL_DETAIL else "",
            manual_man_days=manual_man_days if child_level == LEVEL_DETAIL else 0.0,
            remarks=remarks,
        )
        return self.add_child(child)

    def clone(self) -> EstimateNode:
        """Deep-copy this node and all descendants with newly generated UIDs and cleared db_id."""
        return EstimateNode(
            name=self.name,
            level=self.level,
            uid=generate_uid(),
            db_id=None,
            type_id=self.type_id,
            type_name=self.type_name,
            manual_man_days=self.manual_man_days,
            remarks=self.remarks,
            children=[child.clone() for child in self.children],
        )

    def iter_details(self) -> Iterator[EstimateNode]:
        """Yield all Level 4 detail items under this node in depth-first order."""
        if self.level == LEVEL_DETAIL:
            yield self
            return
        for child in self.children:
            yield from child.iter_details()


def calculate_total_man_days(roots: list[EstimateNode]) -> float:
    """Calculate total man-days across all Level 1 root categories."""
    return float(sum(node.man_days for node in roots))


def calculate_man_months(man_days: float, man_days_per_month: float) -> float:
    """Convert man-days to man-months using the given rate."""
    if man_days_per_month <= 0:
        raise ValueError("man_days_per_month must be greater than 0.")
    return float(man_days) / float(man_days_per_month)


def aggregate_by_type(
    roots: list[EstimateNode],
    man_days_per_month: float = 20.0,
    type_colors: dict[str, str] | None = None,
) -> list[dict[str, float | str]]:
    """Aggregate all detail items by type_name, sorted descending by man-days."""
    if man_days_per_month <= 0:
        raise ValueError("man_days_per_month must be greater than 0.")

    totals: dict[str, float] = {}
    for root in roots:
        for detail in root.iter_details():
            label = (detail.type_name or "").strip() or "未分類"
            totals[label] = totals.get(label, 0.0) + detail.man_days

    grand_total = sum(totals.values())
    colors = type_colors or {}

    summary: list[dict[str, float | str]] = []
    for type_name, days in sorted(totals.items(), key=lambda item: (-item[1], item[0])):
        ratio = (days / grand_total * 100.0) if grand_total > 0 else 0.0
        summary.append(
            {
                "type_name": type_name,
                "man_days": float(days),
                "man_months": calculate_man_months(days, man_days_per_month),
                "ratio": float(ratio),
                "color": colors.get(type_name, "#9CA3AF"),
            }
        )
    return summary


def find_node_and_siblings(
    roots: list[EstimateNode], target_uid: str
) -> tuple[EstimateNode | None, list[EstimateNode] | None, int]:
    """Find a node by UID and return (node, sibling_list, index)."""
    for idx, node in enumerate(roots):
        if node.uid == target_uid:
            return node, roots, idx
        found, siblings, child_idx = find_node_and_siblings(node.children, target_uid)
        if found is not None:
            return found, siblings, child_idx
    return None, None, -1


def remove_node_by_uid(roots: list[EstimateNode], target_uid: str) -> bool:
    """Remove a node (and its entire subtree) by UID."""
    node, siblings, idx = find_node_and_siblings(roots, target_uid)
    if node is None or siblings is None or idx < 0:
        return False
    siblings.pop(idx)
    return True


def move_node_by_uid(roots: list[EstimateNode], target_uid: str, direction: int) -> bool:
    """Move a node up (direction < 0) or down (direction > 0) within its sibling list."""
    node, siblings, idx = find_node_and_siblings(roots, target_uid)
    if node is None or siblings is None or idx < 0:
        return False
    new_idx = idx + (-1 if direction < 0 else 1)
    if new_idx < 0 or new_idx >= len(siblings):
        return False
    siblings[idx], siblings[new_idx] = siblings[new_idx], siblings[idx]
    return True


def list_nodes_at_level(
    roots: list[EstimateNode], target_level: int
) -> list[tuple[EstimateNode, str]]:
    """Return all nodes at target_level along with a human-readable hierarchical path label."""
    results: list[tuple[EstimateNode, str]] = []

    def _walk(nodes: list[EstimateNode], prefix: list[str]) -> None:
        for node in nodes:
            display_name = (node.name or "").strip() or "(名称未入力)"
            path = prefix + [display_name]
            if node.level == target_level:
                results.append((node, " > ".join(path)))
            elif node.level < target_level:
                _walk(node.children, path)

    _walk(roots, [])
    return results


def copy_node_to_parent(
    roots: list[EstimateNode],
    source_uid: str,
    target_parent_uid: str | None = None,
) -> EstimateNode:
    """Deep-copy a node into the specified parent node (or roots if Level 1)."""
    source, _, _ = find_node_and_siblings(roots, source_uid)
    if source is None:
        raise ValueError(f"Source node not found: {source_uid}")

    cloned = source.clone()
    if source.level == LEVEL_LARGE:
        roots.append(cloned)
        return cloned

    if target_parent_uid is None:
        raise ValueError("target_parent_uid is required for levels 2..4.")

    target_parent, _, _ = find_node_and_siblings(roots, target_parent_uid)
    if target_parent is None:
        raise ValueError(f"Target parent node not found: {target_parent_uid}")

    target_parent.add_child(cloned)
    return cloned
