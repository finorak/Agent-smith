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
        mcp_stdio=args.mcp_stdio,
        # image="swebench/sweb.eval.x86_64.astropy_1776_astropy-12907:latest",
        # eval_script="#!/bin/bash\nset -uxo pipefail\nsource /opt/miniconda3/bin/activate\nconda activate testbed\ncd /testbed\ngit config --global --add safe.directory /testbed\ncd /testbed\ngit status\ngit show\ngit -c core.fileMode=false diff d16bfe05a744909de4b27f5875fe0d4ed41ce607\nsource /opt/miniconda3/bin/activate\nconda activate testbed\npython -m pip install -e .[test] --verbose\ngit checkout d16bfe05a744909de4b27f5875fe0d4ed41ce607 astropy/modeling/tests/test_separable.py\ngit apply -v - <<'EOF_114329324912'\ndiff --git a/astropy/modeling/tests/test_separable.py b/astropy/modeling/tests/test_separable.py\n--- a/astropy/modeling/tests/test_separable.py\n+++ b/astropy/modeling/tests/test_separable.py\n@@ -28,6 +28,13 @@\n p1 = models.Polynomial1D(1, name='p1')\n \n \n+cm_4d_expected = (np.array([False, False, True, True]),\n+                  np.array([[True,  True,  False, False],\n+                            [True,  True,  False, False],\n+                            [False, False, True,  False],\n+                            [False, False, False, True]]))\n+\n+\n compound_models = {\n     'cm1': (map3 & sh1 | rot & sh1 | sh1 & sh2 & sh1,\n             (np.array([False, False, True]),\n@@ -52,7 +59,17 @@\n     'cm7': (map2 | p2 & sh1,\n             (np.array([False, True]),\n              np.array([[True, False], [False, True]]))\n-            )\n+            ),\n+    'cm8': (rot & (sh1 & sh2), cm_4d_expected),\n+    'cm9': (rot & sh1 & sh2, cm_4d_expected),\n+    'cm10': ((rot & sh1) & sh2, cm_4d_expected),\n+    'cm11': (rot & sh1 & (scl1 & scl2),\n+             (np.array([False, False, True, True, True]),\n+              np.array([[True,  True,  False, False, False],\n+                        [True,  True,  False, False, False],\n+                        [False, False, True,  False, False],\n+                        [False, False, False, True,  False],\n+                        [False, False, False, False, True]]))),\n }\n \n \n\nEOF_114329324912\n: '>>>>> Start Test Output'\npytest -rA astropy/modeling/tests/test_separable.py\n: '>>>>> End Test Output'\ngit checkout d16bfe05a744909de4b27f5875fe0d4ed41ce607 astropy/modeling/tests/test_separable.py\n"
    )
    try:
        feedback = app.run()
        print(feedback)
    except RuntimeError as e:
        print(e, file=sys.stderr)
    except FinalAnswer as e:
        print("final_answer:", e.answer)
        # except Exception as e:
        #     print(e, file=sys.stderr)
    except Exception as e:
        print(e, file=sys.stderr)
    app.cleanup()


if __name__ == "__main__":
    main()
