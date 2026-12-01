import re
import ast
import json
from typing import Optional
from dataclasses import dataclass
import xml.etree.ElementTree as ET


@dataclass
class ExtractionResult:
    success: bool
    code: Optional[str]
    format: str
    status: str
    error: Optional[str] = None
    raw_output: str = ""



def extract_xml(text: str) -> list[str]:

    results = []

    pattern = r"<invoke\b.*?</invoke>"

    matches = re.findall(pattern, text, re.DOTALL)

    for xml_content in matches:

        root = ET.fromstring(xml_content)

        if root.tag != "invoke":
            raise ValueError("Expected invoke element")

        name = root.attrib.get("name")

        if not name or not re.fullmatch(r"[A-Za-z_]\w*", name):
            raise ValueError("Invalid XML tool name")

        arguments = {}

        for parameter in root.findall("parameter"):

            param_name = parameter.attrib.get("name")

            if not param_name or not re.fullmatch(
                r"[A-Za-z_]\w*", param_name
            ):
                raise ValueError("Invalid parameter name")

            if param_name in arguments:
                raise ValueError("Duplicate XML parameter")

            if len(parameter):
                raise ValueError("Nested XML parameters are unsupported")

            if parameter.text is None:
                raise ValueError("Missing parameter value")

            arguments[param_name] = parameter.text.strip()

        results.append(
            tool_call_to_python({
                "name": name,
                "arguments": arguments
            })
        )

    return results


def tool_call_to_python(data: dict) -> str:
    name = data.get("name")
    arguments = data.get("arguments")

    if not isinstance(name, str):
        raise ValueError("Missing or invalid tool name")

    if not re.fullmatch(r"[A-Za-z_]\w*", name):
        raise ValueError("Invalid tool name")

    if not isinstance(arguments, dict):
        raise ValueError("Arguments must be a JSON object")

    args = ", ".join(
        f"{key}={value!r}"
        for key, value in arguments.items()
        if isinstance(key, str) and re.fullmatch(r"[A-Za-z_]\w*", key)
    )

    if len(arguments) != sum(
        1 for key in arguments
        if isinstance(key, str) and re.fullmatch(r"[A-Za-z_]\w*", key)
    ):
        raise ValueError("Invalid argument name")

    code = f"result = {name}({args})"

    ast.parse(code)

    return code

def extract_tag(text: str) -> list[str]:
    # Providers may strip the closing tag when it is configured as a stop sequence.
    pattern = r"<code>\s*(.*?)(?:\s*</code>|$)"

    matches = re.findall(pattern, text, re.DOTALL)

    results = []

    for match in matches:
        results.append(match)

    return results

def extract_react(text: str) -> list[str]:

    pattern = (
        r"(?m)^Action:\s*([A-Za-z_]\w*)\s*\r?\n"
        r"Action Input:\s*(\{.*?\})\s*$"
    )

    matches = re.findall(pattern, text, re.DOTALL)

    results = []

    for name, raw_arguments in matches:

        arguments = json.loads(raw_arguments)

        results.append(
            tool_call_to_python({
                "name": name,
                "arguments": arguments
            })
        )

    return results


def extract_hermes(text: str) -> list[str]:
    pattern = r"<tool_call>\s*(.*?)\s*</tool_call>"

    matches = re.findall(pattern, text, re.DOTALL)

    results = []

    for match in matches:
        data = json.loads(match)
        results.append(tool_call_to_python(data))

    return results


def extract_python_blocks(text: str) -> list[str]:
    """
    Extract Python code blocks from Markdown.

    Supports:
      - ```python ... ```
      - ``` ... ``` (only if valid Python)
      - <end_code> termination marker
    """

    pattern = r"```(python)?[ \t]*\r?\n(.*?)```"

    matches = re.finditer(pattern, text, re.DOTALL | re.IGNORECASE)

    snippets = []

    for match in matches:
        language = match.group(1)
        code = match.group(2)

        if "<end_code>" in code:
            code = code.split("<end_code>", 1)[0]

        code = code.strip("\r\n")

        if not code.strip():
            continue

        if language or is_valid_python(code):
            snippets.append(code)

    return snippets


def is_valid_python(code: str) -> bool:
    try:
        ast.parse(code)
        return True
    except SyntaxError:
        return False


class CodeExtractor:

    def extract_code(self, llm_output: str) -> str:
        extracted = self.extract_code_info(llm_output).code
        if extracted is not None:
            return extracted
        return ""

    def extract_code_info(self, llm_output: str) -> ExtractionResult:
        if not llm_output or not llm_output.strip():
            return ExtractionResult(
                success=False,
                code=None,
                format="unknown",
                status="empty",
                error="The LLM response is empty.",
                raw_output=llm_output or ""
            )

        candidates = []

        # 1. Python Markdown
        if "```" in llm_output:
            try:
                snippets = extract_python_blocks(llm_output)

                if snippets:
                    candidates.append(("python", snippets))

                elif llm_output.count("```") % 2 != 0:
                    raise ValueError("Unclosed Markdown code block")

            except Exception as error:
                return ExtractionResult(
                    False, None, "python", "malformed",
                    str(error), llm_output
                )

        # 2. Hermes JSON
        if "<tool_call>" in llm_output:
            try:
                snippets = extract_hermes(llm_output)

                if snippets:
                    candidates.append(("hermes", snippets))
                else:
                    raise ValueError("Empty Hermes tool call")

            except Exception as error:
                return ExtractionResult(
                    False, None, "hermes", "malformed",
                    str(error), llm_output
                )

        # 3. XML
        if "<invoke" in llm_output:
            try:
                snippets = extract_xml(llm_output)

                if snippets:
                    candidates.append(("xml", snippets))
                else:
                    raise ValueError("Invalid XML invoke")

            except Exception as error:
                return ExtractionResult(
                    False, None, "xml", "malformed",
                    str(error), llm_output
                )

        # 4. ReAct
        if re.search(r"(?m)^Action:", llm_output):
            try:
                snippets = extract_react(llm_output)

                if snippets:
                    candidates.append(("react", snippets))
                else:
                    raise ValueError("Invalid ReAct action")

            except Exception as error:
                return ExtractionResult(
                    False, None, "react", "malformed",
                    str(error), llm_output
                )

        if "<code>" in llm_output:
            try:
                snippets = extract_tag(llm_output)

                if snippets:
                    candidates.append(("tag", snippets))
                else:
                    raise ValueError("Invalid tag")
            except Exception as error:
                return ExtractionResult(
                    False, None, "tag", "malformed",
                    str(error), llm_output
                )

        # No recognized format
        if not candidates:
            return ExtractionResult(
                False, None, "unknown", "no_code",
                "No supported code format detected.",
                llm_output
            )

        # Multiple formats are ambiguous
        if len(candidates) > 1:
            return ExtractionResult(
                False, None, "multiple", "ambiguous",
                "Multiple output formats detected.",
                llm_output
            )

        detected_format, snippets = candidates[0]

        code = "\n\n".join(snippets)

        # Final syntax validation
        try:
            ast.parse(code)
        except SyntaxError as error:
            return ExtractionResult(
                False, None, detected_format, "malformed",
                f"Invalid Python syntax: {error}",
                llm_output
            )

        return ExtractionResult(
            success=True,
            code=code,
            format=detected_format,
            status="success",
            error=None,
            raw_output=llm_output
        )


if __name__ == "__main__":
    print(CodeExtractor().extract_code("""here are several ways to sort a list in Python. Here are a few common methods:\n\n### 1. Using the Built-in `sort()` Method\n\nThe `sort()` method sorts the list in-place, meaning it modifies the original list. It returns `None`.\n\n```python\nmy_list = [3, 1, 2, 4]\nmy_list.sort()\nprint(my_list)  # [1, 2, 3, 4]\n```\n\n### 2. Using the Built-in `sorted()` Function\n\nThe `sorted()` function returns a new sorted list and leaves the original list unchanged.\n\n```python\nmy_list = [3, 1, 2, 4]\nsorted_list = sorted(my_list)\nprint(sorted_list)  # [1, 2, 3, 4]\nprint(my_list)  # [3, 1, 2, 4]\n```\n\n### 3. Sorting a List of Custom Objects\n\nIf you have a list of custom objects, you can sort it by defining a comparison function or a key function.\n\n```python\nclass Person:\n    def __init__(self, name, age):\n        self.name = name\n        self.age = age\n\n    def __repr__(self):\n        return f\"{self.name}, {self.age}\"\n\npeople = [Person(\"John\", 30), Person(\"Alice\", 25), Person(\"Bob\", 40)]\npeople.sort(key=lambda x: x.age)\nprint(people)  # [Person('Alice', 25), Person('John', 30), Person('Bob', 40)]\n```\n\n### 4. Sorting a List of Dictionaries\n\nIf you have a list of dictionaries, you can sort it by defining a key function.\n\n```python\npeople = [\n    {\"name\": \"John\", \"age\": 30},\n    {\"name\": \"Alice\", \"age\": 25},\n    {\"name\": \"Bob\", \"age\": 40}\n]\npeople.sort(key=lambda x: x[\"age\"])\nprint(people)  # [{'name': 'Alice', 'age': 25}, {'name': 'John', 'age': 30}, {'name': 'Bob', 'age': 40}]\n```\n\n### 5. Sorting a List of Tuples\n\nIf you have a list of tuples, you can sort it by defining a key function.\n\n```python\npeople = [\n    (\"John\", 30),\n    (\"Alice\", 25),\n    (\"Bob\", 40)\n]\npeople.sort(key=lambda x: x[1])\nprint(people)  # [('Alice', 25), ('John', 30), ('Bob', 40)]\n```\n\n### 6. Sorting a List of Custom Objects with Multiple Attributes\n\nIf you have a list of custom objects with multiple attributes, you can sort it by defining a key function that returns a tuple.\n\n```python\nclass Person:\n    def __init__(self, name, age, city):\n        self.name = name\n        self.age = age\n        self.city = city\n\n    def __repr__(self):\n        return f\"{self.name}, {self.age}, {self.city}\"\n\npeople = [\n    Person(\"John\", 30, \"New York\"),\n    Person(\"Alice\", 25, \"Los Angeles\"),\n    Person(\"Bob\", 40, \"Chicago\")\n]\npeople.sort(key=lambda x: (x.city, x.age))\nprint(people)  # [Person('Alice', 25, 'Los Angeles'), Person('John', 30, 'New York'), Person('Bob', 40, 'Chicago')]\n```"""))
