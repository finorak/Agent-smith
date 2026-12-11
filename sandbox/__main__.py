import sys
from argparse import Namespace

from sandbox.models import FinalAnswer

from .app import Sandbox
from .utils import get_template_from_input, parse_argument


def main() -> None:
    """
    Entry point of the command-line interface.

    Builds and runs a :class:`Sandbox` instance configured from command-line
    arguments, then prints the resulting feedback.

    The sandbox configuration is read from the template supplied on the
    command line (via :func:`get_template_from_input`) along with the optional
    MCP server settings (``--mcp-server`` / ``--mcp-stdio``). The sandbox is
    run, and depending on the outcome:

    - The feedback returned by :meth:`Sandbox.run` is printed to stdout.
    - A :class:`RuntimeError` is printed to stderr.
    - A :class:`FinalAnswer` exception is printed to stdout with a
      ``final_answer:`` prefix, showing the contained answer.
    - Any other exception is printed to stderr.

    The sandbox is always cleaned up via :meth:`Sandbox.cleanup` before the
    function returns.
    """
    app = Sandbox()
    args: Namespace = parse_argument()
    app = Sandbox(
        **get_template_from_input(args.template),
        mcp_url=args.mcp_server,
        mcp_stdio=args.mcp_stdio,
    )
    try:
        feedback = app.run()
        print(feedback)
    except RuntimeError as e:
        print(e, file=sys.stderr)
    except FinalAnswer as e:
        print("final_answer:", e.answer)
    except Exception as e:
        print(e, file=sys.stderr)
    app.cleanup()


if __name__ == "__main__":
    main()
