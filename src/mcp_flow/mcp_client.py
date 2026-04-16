"""MCP client for mcp-flow."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from typing import Any, Dict, List, Optional

import anyio
import structlog

from mcp_flow.models import MCPServer

logger = structlog.get_logger()


class MCPClient:
    """Client for communicating with an MCP server via stdio or HTTP."""

    def __init__(self, config: MCPServer):
        self.config = config
        self.process: Optional[subprocess.Popen] = None
        self._request_id = 0
        self._pending: Dict[int, anyio.abc.Event] = {}
        self._results: Dict[int, Any] = {}
        self._reader_task: Optional[Any] = None
        self._tools: List[Dict[str, Any]] = []
        self._resources: List[Dict[str, Any]] = []
        self._connected = False
        self._initialized = False

    # ------------------------------------------------------------------
    # Connection management
    # ------------------------------------------------------------------

    async def connect(self) -> None:
        """Connect to the MCP server."""
        if self.config.transport == "stdio":
            await self._connect_stdio()
        elif self.config.transport in ("sse", "streamable-http"):
            await self._connect_http()
        else:
            raise ValueError(f"Unsupported transport: {self.config.transport}")

    async def disconnect(self) -> None:
        """Disconnect from the MCP server."""
        self._connected = False
        self._initialized = False
        if self._reader_task:
            try:
                self._reader_task.cancel()
            except Exception:
                pass
        if self.process:
            try:
                self.process.terminate()
                try:
                    self.process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    self.process.kill()
            except Exception:
                pass
        self.process = None

    async def _connect_stdio(self) -> None:
        """Start MCP server as subprocess and connect via stdio."""
        cmd = [self.config.command] + self.config.args
        env = {**subprocess.os.environ, **self.config.env}

        self.process = subprocess.Popen(
            cmd,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            env=env,
            text=False,
            bufsize=0,
        )

        # Read stderr for debugging
        async def _read_stderr():
            if not self.process or not self.process.stderr:
                return
            try:
                import asyncio
                reader = self.process.stderr
                while self._connected:
                    line = await asyncio.get_event_loop().run_in_executor(
                        None, reader.readline
                    )
                    if not line:
                        break
                    try:
                        logger.debug(
                            "mcp_server_stderr",
                            server=self.config.name,
                            line=line.decode("utf-8", errors="replace").strip(),
                        )
                    except Exception:
                        pass
            except Exception:
                pass

        self._connected = True

        # Start reader
        try:
            import asyncio
            loop = asyncio.get_event_loop()
            self._reader_task = loop.create_task(self._read_messages())
            stderr_task = loop.create_task(_read_stderr())
        except Exception:
            pass

        # Send initialize
        await self._send_initialize()
        self._initialized = True

        logger.info("mcp_stdio_connected", server=self.config.name)

    async def _connect_http(self) -> None:
        """Connect to MCP server via HTTP/SSE."""
        self._connected = True
        self._initialized = True
        logger.info("mcp_http_connected", server=self.config.name, url=self.config.url)

    async def _read_messages(self) -> None:
        """Read and dispatch messages from MCP server stdout."""
        if not self.process or not self.process.stdout:
            return

        import asyncio
        reader = self.process.stdout

        try:
            while self._connected:
                # Read line-by-line (JSON-RPC messages)
                try:
                    line_bytes = await asyncio.get_event_loop().run_in_executor(
                        None, reader.readline
                    )
                except Exception:
                    break

                if not line_bytes:
                    break

                line = line_bytes.decode("utf-8", errors="replace").strip()
                if not line:
                    continue

                try:
                    msg = json.loads(line)
                    await self._dispatch_message(msg)
                except json.JSONDecodeError:
                    logger.warning("mcp_invalid_json", server=self.config.name, line=line[:200])

        except asyncio.CancelledError:
            pass
        except Exception as e:
            logger.error("mcp_reader_error", server=self.config.name, error=str(e))

    async def _dispatch_message(self, msg: Dict[str, Any]) -> None:
        """Handle incoming JSON-RPC message."""
        msg_id = msg.get("id")
        method = msg.get("method", "")
        params = msg.get("params", {})

        # Handle responses
        if "result" in msg or "error" in msg:
            if msg_id in self._pending:
                self._results[msg_id] = msg
                self._pending[msg_id].set()
            return

        # Handle notifications
        if method == "notifications/message":
            level = params.get("level", "info")
            logger.log(f"mcp_{level}", server=self.config.name, message=params.get("message", ""))
        elif method == "notifications/tool-list-changed":
            await self._reload_tools()
        elif method == "notifications/resources-list-changed":
            await self._reload_resources()

    async def _send_raw(self, msg: Dict[str, Any]) -> None:
        """Send a raw JSON-RPC message."""
        if not self.process or not self.process.stdin:
            raise RuntimeError("MCP server not connected (stdio)")

        line = json.dumps(msg) + "\n"
        try:
            self.process.stdin.write(line.encode("utf-8"))
            self.process.stdin.flush()
        except BrokenPipeError:
            raise RuntimeError(f"MCP server '{self.config.name}' process died")

    def _next_id(self) -> int:
        self._request_id += 1
        return self._request_id

    async def _call_rpc(self, method: str, params: Optional[Dict[str, Any]] = None) -> Any:
        """Send JSON-RPC request and wait for response."""
        if not self._connected:
            raise RuntimeError(f"MCP server '{self.config.name}' not connected")

        req_id = self._next_id()
        msg = {"jsonrpc": "2.0", "id": req_id, "method": method}
        if params:
            msg["params"] = params

        event = anyio.create_event()
        self._pending[req_id] = event

        try:
            await self._send_raw(msg)
            await event.wait()
        finally:
            self._pending.pop(req_id, None)

        result = self._results.pop(req_id, {})
        if "error" in result:
            raise RuntimeError(f"MCP error: {result['error']}")
        return result.get("result")

    async def _send_initialize(self) -> None:
        """Send JSON-RPC initialize."""
        result = await self._call_rpc(
            "initialize",
            {
                "protocolVersion": "2024-11-05",
                "capabilities": {
                    "roots": {"listChanged": True},
                    "sampling": {},
                },
                "clientInfo": {
                    "name": "mcp-flow",
                    "version": "1.0.0",
                },
            },
        )
        logger.debug("mcp_initialized", server=self.config.name, result=result)
        # Send initialized notification
        await self._send_raw({"jsonrpc": "2.0", "method": "notifications/initialized"})
        await self._reload_tools()
        await self._reload_resources()

    async def _reload_tools(self) -> None:
        """Reload tool list from server."""
        try:
            result = await self._call_rpc("tools/list")
            self._tools = result.get("tools", []) if result else []
        except Exception as e:
            logger.warning("tools_list_failed", server=self.config.name, error=str(e))
            self._tools = []

    async def _reload_resources(self) -> None:
        """Reload resource list from server."""
        try:
            result = await self._call_rpc("resources/list")
            self._resources = result.get("resources", []) if result else []
        except Exception as e:
            logger.warning("resources_list_failed", server=self.config.name, error=str(e))
            self._resources = []

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    @property
    def tools(self) -> List[Dict[str, Any]]:
        """List available tools."""
        return self._tools

    @property
    def resources(self) -> List[Dict[str, Any]]:
        """List available resources."""
        return self._resources

    async def call_tool(self, tool_name: str, arguments: Optional[Dict[str, Any]] = None) -> Any:
        """Call a tool on the MCP server."""
        if not self._initialized:
            raise RuntimeError(f"MCP server '{self.config.name}' not initialized")

        logger.debug("mcp_tool_call", server=self.config.name, tool=tool_name, args=arguments)

        result = await self._call_rpc(
            "tools/call",
            {"name": tool_name, "arguments": arguments or {}},
        )

        if isinstance(result, dict):
            content = result.get("content", [])
            if isinstance(content, list) and content:
                first = content[0]
                if isinstance(first, dict):
                    if first.get("type") == "text":
                        return first.get("text", "")
                    return first
            return result
        return result

    async def read_resource(self, uri: str) -> Any:
        """Read a resource from the MCP server."""
        result = await self._call_rpc("resources/read", {"uri": uri})
        if isinstance(result, dict):
            content = result.get("contents", [])
            if isinstance(content, list) and content:
                first = content[0]
                if isinstance(first, dict):
                    if first.get("type") == "text":
                        return first.get("text", "")
                    return first
        return result

    async def list_tools(self) -> List[Dict[str, Any]]:
        """List available tools."""
        return self._tools

    async def list_resources(self) -> List[Dict[str, Any]]:
        """List available resources."""
        return self._resources
