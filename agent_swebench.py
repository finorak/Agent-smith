from orchestrator.agent_orchestrator import agent

if __name__ == "__main__":
    try:
        agent("swebench")
    except Exception as e:
        print("GENERAL_AGENT_REPORT: ERROR,", e)
