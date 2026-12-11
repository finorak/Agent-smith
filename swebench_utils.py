"""Module that contain Reference extractor."""


import ast
from typing import Any


class ReferenceFinder(ast.NodeVisitor):
    """Reference extractor for source code."""

    def __init__(self, target: str, source_code: str) -> None:
        """Initialize ReferenceFinder instance.

        Args:
            target (str): the target to search.
            source_code (str): source code to use.
        """
        self.target = target
        self.refs: list[Any] = []
        self.lines = source_code.splitlines()

    def visit_Name(self, node: ast.Name) -> None:
        """Visit node by name.

        Args:
            node (ast.Name): the node.
        """
        if node.id == self.target:
            line_text = self.lines[node.lineno - 1].strip()
            self.refs.append((node.lineno, node.col_offset, line_text))
        self.generic_visit(node)

    def visit_Attribute(self, node: ast.Attribute) -> None:
        """Visit node by Attribute.

        Args:
            node (ast.Name): the node.
        """
        if node.attr == self.target:
            line_text = self.lines[node.lineno - 1].strip()
            self.refs.append((node.lineno, node.col_offset, line_text))
        self.generic_visit(node)
