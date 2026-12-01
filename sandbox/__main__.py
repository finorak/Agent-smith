# TODO: store the tool agent in the appropriate files
# `mcp_tools_mbpp` and `mcp_tools_swebench` but for
# now, this is for test only.


import sys
from argparse import Namespace

from sandbox.models import FinalAnswer

# from .client_cli import expose_tools, tool_caller
from .app import Sandbox
from .utils import get_template_from_input, parse_argument


def main() -> None:
    app = Sandbox()
    args: Namespace = parse_argument()
    app = Sandbox(
        **get_template_from_input(args.template),
        mcp_url=args.mcp_server,
        mcp_stdio=args.mcp_stdio
    )
    try:
        feedback = app.run()
        print(feedback)
    except FinalAnswer as e:
        print("final_answer:", e.answer)
    except Exception as e:
        print(e, file=sys.stderr)
    app.cleanup()


if __name__ == "__main__":
    main()
