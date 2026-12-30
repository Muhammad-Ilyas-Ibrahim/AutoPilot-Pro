"""Workflow graph model.

A workflow is a directed graph of nodes. Every node has one input and a set of
named output *ports* (declared by its action type, e.g. ``success``/``failure``
or ``true``/``false``). An edge connects one output port to another node.
Cycles are allowed - they are how retry loops and continuous monitors are built.
"""
from __future__ import annotations

import copy
import time
import uuid
from dataclasses import dataclass, field
from typing import Dict, List, Optional

SCHEMA_VERSION = 1


def new_id(prefix: str = "") -> str:
    return f"{prefix}{uuid.uuid4().hex[:10]}"


@dataclass
class Node:
    id: str
    type: str
    title: str = ""
    params: Dict = field(default_factory=dict)
    x: float = 0.0
    y: float = 0.0
    enabled: bool = True
    note: str = ""

    def to_dict(self) -> Dict:
        return {
            "id": self.id, "type": self.type, "title": self.title,
            "params": copy.deepcopy(self.params), "x": round(self.x, 1),
            "y": round(self.y, 1), "enabled": self.enabled, "note": self.note,
        }

    @classmethod
    def from_dict(cls, d: Dict) -> "Node":
        return cls(
            id=d["id"], type=d["type"], title=d.get("title", ""),
            params=dict(d.get("params", {})), x=float(d.get("x", 0)),
            y=float(d.get("y", 0)), enabled=bool(d.get("enabled", True)),
            note=d.get("note", ""),
        )


@dataclass
class Edge:
    id: str
    source: str
    port: str
    target: str

    def to_dict(self) -> Dict:
        return {"id": self.id, "source": self.source, "port": self.port, "target": self.target}

    @classmethod
    def from_dict(cls, d: Dict) -> "Edge":
        return cls(id=d.get("id") or new_id("e_"), source=d["source"],
                   port=d.get("port", "success"), target=d["target"])


@dataclass
class Workflow:
    id: str = field(default_factory=lambda: new_id("wf_"))
    name: str = "Untitled Workflow"
    description: str = ""
    group: str = ""
    enabled: bool = True
    icon: str = "workflow"
    nodes: Dict[str, Node] = field(default_factory=dict)
    edges: List[Edge] = field(default_factory=list)
    created: float = field(default_factory=time.time)
    modified: float = field(default_factory=time.time)

    # ------------------------------------------------------------- graph ops
    def add_node(self, node: Node) -> Node:
        self.nodes[node.id] = node
        return node

    def remove_node(self, node_id: str) -> None:
        self.nodes.pop(node_id, None)
        self.edges = [e for e in self.edges if e.source != node_id and e.target != node_id]

    def connect(self, source: str, port: str, target: str) -> Optional[Edge]:
        """Connect ``source.port`` to ``target``. An output port drives one edge."""
        if source not in self.nodes or target not in self.nodes or source == target:
            return None
        self.edges = [e for e in self.edges if not (e.source == source and e.port == port)]
        edge = Edge(id=new_id("e_"), source=source, port=port, target=target)
        self.edges.append(edge)
        return edge

    def disconnect(self, edge_id: str) -> None:
        self.edges = [e for e in self.edges if e.id != edge_id]

    def edge_from(self, source: str, port: str) -> Optional[Edge]:
        for e in self.edges:
            if e.source == source and e.port == port:
                return e
        return None

    def next_node(self, source: str, port: str) -> Optional[Node]:
        e = self.edge_from(source, port)
        return self.nodes.get(e.target) if e else None

    def start_node(self) -> Optional[Node]:
        for n in self.nodes.values():
            if n.type == "start":
                return n
        return None

    def incoming(self, node_id: str) -> List[Edge]:
        return [e for e in self.edges if e.target == node_id]

    # ------------------------------------------------------- serialisation
    def to_dict(self) -> Dict:
        return {
            "schema": SCHEMA_VERSION, "id": self.id, "name": self.name,
            "description": self.description, "group": self.group,
            "enabled": self.enabled, "icon": self.icon,
            "created": self.created, "modified": self.modified,
            "nodes": [n.to_dict() for n in self.nodes.values()],
            "edges": [e.to_dict() for e in self.edges],
        }

    @classmethod
    def from_dict(cls, d: Dict) -> "Workflow":
        wf = cls(
            id=d.get("id") or new_id("wf_"), name=d.get("name", "Untitled Workflow"),
            description=d.get("description", ""), group=d.get("group", ""),
            enabled=bool(d.get("enabled", True)), icon=d.get("icon", "workflow"),
            created=float(d.get("created", time.time())),
            modified=float(d.get("modified", time.time())),
        )
        for nd in d.get("nodes", []):
            n = Node.from_dict(nd)
            wf.nodes[n.id] = n
        wf.edges = [Edge.from_dict(e) for e in d.get("edges", [])
                    if e.get("source") in wf.nodes and e.get("target") in wf.nodes]
        return wf

    def clone(self, new_identity: bool = False) -> "Workflow":
        wf = Workflow.from_dict(copy.deepcopy(self.to_dict()))
        if new_identity:
            wf.id = new_id("wf_")
            wf.created = wf.modified = time.time()
        return wf


def new_workflow(name: str = "Untitled Workflow") -> Workflow:
    """A fresh workflow containing just Start -> End."""
    wf = Workflow(name=name)
    start = wf.add_node(Node(id=new_id("n_"), type="start", title="Start", x=0, y=0))
    end = wf.add_node(Node(id=new_id("n_"), type="end", title="End", x=0, y=200))
    wf.connect(start.id, "next", end.id)
    return wf
