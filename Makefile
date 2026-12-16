SANDOX := sandbox

MCP_TOOLS ?= "http"

UV := uv

install:
	mkdir -p /home/$(USER)/ipc_socket/
	cp mcp_tools_mbpp.py ..
	cp mcp_tools_swebench.py ..
	$(UV) sync

run-sandbox:
	@if [ "$(MCP_TOOLS)" = "http" ]; then \
		$(UV) run $(SANDOX) --mcp-server "http://localhost:8000/mcp"; \
	else \
		$(UV) run $(SANDOX) --mcp-stdio "$(MCP_TOOLS)"; \
	fi

debug:
	$(UV) run pdb -m $(SANDOX).__main__.py

flake:
	$(UV) run flake8 --exclude=.venv

lint: flake

clean:
	find . -name "*.pyc" -exec rm -rf {} +
	find . -type d \( -name "__pycache__" -o -name ".mypy_cache" \) -exec rm -rf {} +

fclean: clean
	rm -rf .venv

re: fclean install

.PHONY := install run-sandbox debug clean fclean flake lint
