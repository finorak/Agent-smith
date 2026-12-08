_This project has been part of the 42 curriculum made by, irraheri, mrazakam, finorako_

# Agent smith

<!--toc:start-->
- [Agent smith](#agent-smith)
  - [Description](#description)
  - [Resource](#resource)
  - [Sandbox](#sandbox)
  - [MODELS](#models)
<!--toc:end-->

## Description

Description will be here

## Resource

- [Importance of sandbox](https://medium.com/ai-engineering-simplified/ai-agents-need-sandboxes-the-security-mistake-most-developers-ignore-b5ce4fbac676)
- [freecodecamp.org](https://www.freecodecamp.org/news/build-an-ai-coding-agent-with-python-and-gemini/)
- [Provide CPU time and memory to subprocess](https://stackoverflow.com/questions/68424336/provide-cpu-time-and-memory-to-subprocess)
- [Subprocess Module](https://docs.python.org/3/library/subprocess.html)
- [Return a list of imported Python modules used in a script](https://stackoverflow.com/questions/2572582/return-a-list-of-imported-python-modules-used-in-a-script)
- [NetworkChuks](https://www.youtube.com/watch?v=GuTcle5edjk)
- [Building and Exposing MCP Servers with FastMCP](https://medium.com/@anil.goyal0057/building-and-exposing-mcp-servers-with-fastmcp-stdio-http-and-sse-ace0f1d996dd)
- [GeeksForGeeks](https://www.geeksforgeeks.org/python/exec-in-python/)
- [Why python sandox isn't enough](https://gist.github.com/mavdol/2c68acb408686f1e038bf89e5705b28c.pibb)
- [ICP Docker and host machine](https://medium.com/techanic/docker-containers-ipc-using-sockets-part-1-2ee90885602c)
- [stackoverflow connection](https://stackoverflow.com/questions/42263167/read-and-write-from-unix-socket-connection-with-python)
- [Python function redifintion not error](https://stackoverflow.com/questions/23154893/python-why-redefinition-of-a-function-is-not-an-error-is-there-a-hackish-way-t)
- [Python exec vs eval](https://medium.com/@brusooo27/python-exec-vs-eval-ea949931ee8f)
- [Docker SDK for PYTHON](https://docker-py.readthedocs.io/en/stable/containers.html)
- [Eat memory using Python]
- [Progress bar with rich](https://stackoverflow.com/questions/65896588/how-to-capture-docker-pull-status)
- [Catch exception raised by another thread](https://stackoverflow.com/questions/2829329/catch-a-threads-exception-in-the-caller-thread)
- [Docker exec](https://docs.docker.com/reference/cli/docker/container/exec/)
- [Docker forcefully remove container](https://labex.io/tutorials/docker-how-to-forcefully-remove-docker-container-418046)
- [Reduce Input Tokens](https://compresr.ai/blog/reduce-input-tokens-cut-llm-costs)
- [How swebench changed the way we test AI coders](https://www.youtube.com/watch?v=uamd4C7AFXo)
- [Nvidia NIM free API key](https://www.youtube.com/watch?v=Yp9oQYl2KoQ)
- [How to Force or Disable Tool Use](https://ai-tldr.dev/learn/llm-apis/function-calling/forcing-tool-use/)
- [Ai Coding Agent Guardrails](https://dev.to/shivang_4857/ai-codingagent-guardrailshow-i-stopped-mine-from-running-rm-rf-387p)

## Sandbox

How the sandbox work briefly will be explained in detail later:

- Static check with AST
- Runtime check inside another sandbox
- Running the code in itself


## MODELS

```
api_url: https://api.groq.com/openai/v1/chat/completions
models_name: [ openai/gpt-oss-20b ]
```
```
api_url: https://openrouter.ai/api/v1/chat/completions
models_name: [ liquid/lfm-3-1.7b:free ]
```
```
api_url: https://integrate.api.nvidia.com/v1/chat/completions
models_name: [ openai/gpt-oss-20b ]
```
```
api_url: https://api.llm7.io/v1/chat/completions
models_name: [ default ]
```
```
api_url: https://api.cohere.com/v2/chat
models_name: [ command-a-plus-05-2026 ]
```
```
api_url: https://api.cloudflare.com/client/v4/accounts/5dbed511092a45fbad79f01cc43b0eff/ai/run/{model_name}
models_name: [ @cf/meta/llama-3.1-8b-instruct ]
```
