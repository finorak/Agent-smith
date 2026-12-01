import getpass
from typing import Any

USERNAME = getpass.getuser()

SOCKET_NAME: str = "app.socket"
HOST_SOCKET_DIR: str = f"/home/{USERNAME}/ipc_socket/"
HOST_SOCKET_PATH: str = HOST_SOCKET_DIR + SOCKET_NAME
DOCKET_SOCKET_DIR: str = "/ipc/"
DOCKER_SOCKET_PATH: str = DOCKET_SOCKET_DIR + SOCKET_NAME
SANDBOX_CONTAINER: str = "sandbox_container"
SANDBOX_CONTAINER_RUNTIME_CHECKER: str = SANDBOX_CONTAINER + "_test"
FINAL_ANSWER_LOG: str = "final_answer.log"
ALLOWED_DIRECTORIES: list[str] = []
EVAL_SCRIPT: list[str | Any] = []
DATA_FILE: str = "data.json"
