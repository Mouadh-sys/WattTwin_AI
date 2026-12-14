"""MCP tool server (stdio). Exposes the governed tool catalog to any MCP client
(MCP Inspector, Claude Desktop, another agent). Every call goes through ToolGateway, so
allow-list, scope, schema, trust gate, budgets, sanitisation and audit apply identically.

Start:  WATTTWIN_AGENT_MCP_TOKEN=T WATTTWIN_MCP_CLIENT_TOKEN=T WATTTWIN_MCP_EXPERIMENT_ID=exp_normal python -m agent_service.mcp_server
Auth:   stdio has no per-call credential, so the process refuses to start without the token
        (spawner must know it); the session is bound to ONE experiment and one least-privilege role.
Tool list is dynamic: it shrinks/grows with the trust gate (deny by default).

NOTE: written against the official `mcp` Python SDK low-level Server API; not executed in the
authoring sandbox (no network). Pin the SDK version and run it once with MCP Inspector.
"""

from __future__ import annotations

import asyncio
import hmac
import json
import os
import sys
import time
import uuid

from .application.service import EXP_RE, AgentService
from .core.config import Settings
from .core.sanitize import wrap_untrusted
from .governance.gateway import RunSession
from .persistence.db import utcnow


def build_session(svc: AgentService, experiment_id: str, task: str = "optimize") -> RunSession:
    s = RunSession(run_id="mcp_" + uuid.uuid4().hex[:10], task=task, actor_id="mcp_client", experiment_id=experiment_id,
                   max_tool_calls=svc.settings.max_tool_calls, deadline=time.monotonic() + svc.settings.run_timeout_s * 5)
    svc.db.save_run({"run_id": s.run_id, "experiment_id": experiment_id, "task": task, "llm": "external_mcp",
                     "status": "MCP_SESSION", "requested_by": "mcp_client", "created_at": utcnow()})
    svc.db.append_audit(actor_type="mcp_client", actor_id="mcp_client", event_type="MCP_SESSION_STARTED", outcome="OK",
                        run_id=s.run_id, experiment_id=experiment_id)
    return s


async def serve() -> None:
    from mcp import types
    from mcp.server import Server
    from mcp.server.stdio import stdio_server

    settings = Settings.from_env()
    presented = os.environ.get("WATTTWIN_MCP_CLIENT_TOKEN", "")
    if not settings.mcp_token or not hmac.compare_digest(settings.mcp_token.encode(), presented.encode()):
        sys.exit("refusing to start: WATTTWIN_AGENT_MCP_TOKEN missing or WATTTWIN_MCP_CLIENT_TOKEN mismatch")
    exp = os.environ.get("WATTTWIN_MCP_EXPERIMENT_ID", "")
    if not EXP_RE.fullmatch(exp):
        sys.exit("WATTTWIN_MCP_EXPERIMENT_ID must look like exp_<name>")
    svc = AgentService(settings)
    if not svc.platform.experiment_exists(exp):
        sys.exit("unknown experiment")
    session = build_session(svc, exp, os.environ.get("WATTTWIN_MCP_TASK", "optimize"))
    server: Server = Server("watttwin-agent-tools")

    @server.list_tools()
    async def list_tools() -> list[types.Tool]:
        await asyncio.to_thread(svc.gateway.refresh_gate, session)
        return [types.Tool(name=t.name, description=t.description, inputSchema=t.public_schema())
                for t in svc.gateway.available_tools(session)]

    @server.call_tool()
    async def call_tool(name: str, arguments: dict | None) -> list[types.TextContent]:
        env = await asyncio.to_thread(svc.gateway.call, session, name, arguments or {}, actor_type="mcp_client")
        return [types.TextContent(type="text", text=wrap_untrusted(name, json.dumps(env, default=str)))]

    async with stdio_server() as (r, w):
        await server.run(r, w, server.create_initialization_options())


if __name__ == "__main__":
    asyncio.run(serve())
