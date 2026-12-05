import threading
import time

from sentinelai.actions import run_action
from sentinelai.client import fetch_commands, post_command_result


def start_agent(service: str, server_url: str, api_key: str) -> None:
    """Start background daemon thread polling GET /api/agent/commands every 2 seconds."""
    def loop() -> None:
        while True:
            time.sleep(2)
            commands = fetch_commands(server_url, api_key, service)
            for cmd in commands:
                cmd_id = cmd.get("command_id")
                act_name = cmd.get("action", "")
                params = cmd.get("params") or {}
                ok, detail = run_action(act_name, params)
                if cmd_id is not None:
                    post_command_result(server_url, api_key, cmd_id, ok, detail)

    threading.Thread(target=loop, daemon=True, name="sentinelai-agent").start()
