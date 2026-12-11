"""
Module to check imports from source code.
"""

import ast
from ast import Import, ImportFrom
from typing import Any


class NodeVisitor(ast.NodeVisitor):
    """AST visitor that collects every module referenced by import statements.

    Given a code source, we run an AST checker on it
    to verify if the code is safe to use or not.

    The visitor accumulates imported module names into :attr:`imports`. Plain
    ``import`` statements contribute the imported module name (e.g. ``os``
    for ``import os``), while ``from ... import ...`` statements contribute
    the module name prefixed to each imported symbol
    (e.g. ``os.path`` for ``from os import path``).

    Attributes:
        imports: Set of dotted module names collected during traversal.
    """

    def __init__(self) -> None:
        """Initialize a `NodeVisitor` instance."""
        self.imports: set[str] = set()

    def visit_Import(self, node: Import) -> Any:
        """Check import statemant.

        Given a node, we extract all import statement
        from it.

        Each imported name is added to :attr:`imports`, then traversal
        continues with :meth:`ast.NodeVisitor.generic_visit`.

        Args:
            node (ast.Import): the node to traverse.
        """
        for import_module in node.names:
            import_form = import_module.name
            self.imports.add(import_form)
        self.generic_visit(node)

    def visit_ImportFrom(self, node: ImportFrom) -> Any:
        """Check relative import statemant.

        Given a node, we extract all relative import statement
        from it.

        Each imported symbol is combined with the source module name
        (``"<module>.<name>"``) and added to :attr:`imports`, then traversal
        continues with :meth:`ast.NodeVisitor.generic_visit`.

        Args:
            node (ast.Import): the node to traverse.
        """
        module_name = node.module
        for from_module in node.names:
            import_form = from_module.name
            self.imports.add(f"{module_name}.{import_form}")
        self.generic_visit(node)
