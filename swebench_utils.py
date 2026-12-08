import ast


class ReferenceFinder(ast.NodeVisitor):
    def __init__(self, target, source_code: str) -> None:
        self.target = target
        self.refs = []
        self.lines = source_code.splitlines()

    def visit_Name(self, node: ast.Name) -> None:
        if node.id == self.target:
            _action = type(node.ctx).__name__
            line_text = self.lines[node.lineno - 1].strip()
            self.refs.append((node.lineno, node.col_offset, line_text))
        self.generic_visit(node)

    def visit_Attribute(self, node: ast.Attribute) -> None:
        if node.attr == self.target:
            _action = type(node.ctx).__name__
            line_text = self.lines[node.lineno - 1].strip()
            self.refs.append((node.lineno, node.col_offset, line_text))
        self.generic_visit(node)
