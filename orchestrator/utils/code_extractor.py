import re
import ast
import json
from typing import Optional
from dataclasses import dataclass
import xml.etree.ElementTree as ET


@dataclass
class ExtractionResult:
    """Result of attempting to extract code from LLM output.

    Attributes:
        success: Whether extraction succeeded and the code is valid Python.
        code: The extracted code, or ``None`` if extraction failed.
        format: The detected format (e.g. ``"python"``, ``"hermes"``,
            ``"xml"``, ``"react"``, ``"tag"``, ``"multiple"``, or
            ``"unknown"``).
        status: A short status string (e.g. ``"success"``, ``"empty"``,
            ``"malformed"``, ``"no_code"``, ``"ambiguous"``).
        error: A human-readable error message, or ``None`` on success.
        raw_output: The original LLM output that was processed.
    """

    success: bool
    code: Optional[str]
    format: str
    status: str
    error: Optional[str] = None
    raw_output: str = ""


def extract_xml(text: str) -> list[str]:
    """Extract XML ``<invoke>`` tool calls from text.

    Finds all ``<invoke>...</invoke>`` blocks, parses each as XML, validates
    the tool name and parameters, and converts each tool call into a Python
    function-call string.

    Args:
        text: The text to search for XML tool calls.

    Returns:
        A list of Python code strings, one per tool call.

    Raises:
        ValueError: If the XML is malformed, the root element is not
            ``invoke``, the tool name or a parameter name is invalid, a
            parameter is duplicated, a parameter is nested, or a parameter
            value is missing.
    """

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
    """Convert a tool-call dictionary into a Python function-call string.

    Validates the tool name and argument names, builds ``result = name(...)``
    with keyword arguments, and verifies the generated code parses as valid
    Python.

    Args:
        data: A dictionary with a ``"name"`` key (string) and an
            ``"arguments"`` key (dictionary of argument names to values).

    Returns:
        A string of the form ``result = name(arg1=..., arg2=...)``.

    Raises:
        ValueError: If the tool name is missing or invalid, the arguments
            are not a dictionary, or any argument name is invalid.
    """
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
    """Extract code wrapped in ``<code>...</code>`` tags.

    Matches ``<code>`` blocks and captures their inner content, tolerating
    a missing closing tag by matching to the end of the text.

    Args:
        text: The text to search for ``<code>`` tags.

    Returns:
        A list of the raw code strings found inside each ``<code>`` tag.
    """
    pattern = r"<code>\s*(.*?)(?:\s*</code>|$)"

    matches = re.findall(pattern, text, re.DOTALL)

    results = []

    for match in matches:
        results.append(match)

    return results


def extract_react(text: str) -> list[str]:
    """Extract ReAct-style ``Action:`` / ``Action Input:`` tool calls.

    Matches line-oriented ``Action: <name>`` followed by
    ``Action Input: <json>`` blocks, parses the JSON arguments, and converts
    each tool call into a Python function-call string.

    Args:
        text: The text to search for ReAct tool calls.

    Returns:
        A list of Python code strings, one per tool call.

    Raises:
        ValueError: If the tool name is invalid, the arguments are not a
            JSON object, or the JSON cannot be parsed (propagated from
            ``tool_call_to_python`` / ``json.loads``).
    """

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
    """Extract Hermes-style ``<tool_call>`` JSON tool calls.

    Finds all ``<tool_call>...</tool_call>`` blocks, parses each as JSON, and
    converts each tool call into a Python function-call string.

    Args:
        text: The text to search for Hermes tool calls.

    Returns:
        A list of Python code strings, one per tool call.

    Raises:
        ValueError: If the JSON is invalid or the tool call data is
            malformed (propagated from ``json.loads`` /
            ``tool_call_to_python``).
    """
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

    Args:
        text: The text to search for Markdown Python code blocks.

    Returns:
        A list of code snippets. Fenced blocks explicitly marked ``python``
        are always included; unlabeled fenced blocks are included only if
        their contents parse as valid Python. Any ``<end_code>`` marker
        inside a block truncates the snippet at that point.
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
    """Check whether a string parses as valid Python code.

    Args:
        code: The source code to validate.

    Returns:
        ``True`` if the code parses without a ``SyntaxError``, otherwise
        ``False``.
    """
    try:
        ast.parse(code)
        return True
    except SyntaxError:
        return False


class CodeExtractor:
    """Extract and validate Python code from various LLM output formats.

    Detects and parses multiple tool-call / code-block conventions (Python
    Markdown fences, Hermes JSON, XML ``<invoke>``, ReAct, and ``<code>``
    tags), converting any tool calls into executable Python statements and
    validating the result.
    """

    def extract_code(self, llm_output: str) -> str:
        """Extract code from LLM output, returning an empty string on failure.

        Convenience wrapper around :meth:`extract_code_info` that discards
        metadata and returns only the extracted code (or ``""`` if
        extraction failed).

        Args:
            llm_output: The raw text produced by the LLM.

        Returns:
            The extracted Python code, or an empty string if none could be
            extracted.
        """
        extracted = self.extract_code_info(llm_output).code
        if extracted is not None:
            return extracted
        return ""

    def extract_code_info(self, llm_output: str) -> ExtractionResult:
        """Detect, extract, and validate code from LLM output.

        Tries each supported format in turn (Python Markdown, Hermes JSON,
        XML ``<invoke>``, ReAct, and ``<code>`` tags). Returns a detailed
        :class:`ExtractionResult` describing success or the reason for
        failure. Only one recognized format is allowed; multiple matches
        are reported as ambiguous. The final extracted code is validated
        with ``ast.parse``.

        Args:
            llm_output: The raw text produced by the LLM.

        Returns:
            An :class:`ExtractionResult` with the extracted code (on
            success) or error details (on failure).
        """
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
