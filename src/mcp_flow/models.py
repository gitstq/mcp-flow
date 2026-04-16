"""Data models for mcp-flow."""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Callable, Dict, List, Optional, Union


class StepStatus(str, Enum):
    """Execution status of a workflow step."""

    PENDING = "pending"
    RUNNING = "running"
    SUCCESS = "success"
    FAILED = "failed"
    SKIPPED = "skipped"
    RETRYING = "retrying"


class StepType(str, Enum):
    """Type of workflow step."""

    MCP_CALL = "mcp_call"
    TRANSFORM = "transform"
    CONDITION = "condition"
    PARALLEL = "parallel"
    LOOP = "loop"
    SUBWORKFLOW = "subworkflow"


@dataclass
class RetryConfig:
    """Retry configuration for a step."""

    max_attempts: int = 3
    initial_delay: float = 1.0
    max_delay: float = 60.0
    exponential_base: float = 2.0
    retry_on: tuple = ("exception", "failure")
    enabled: bool = True

    def to_dict(self) -> Dict[str, Any]:
        return {
            "max_attempts": self.max_attempts,
            "initial_delay": self.initial_delay,
            "max_delay": self.max_delay,
            "exponential_base": self.exponential_base,
            "retry_on": self.retry_on,
            "enabled": self.enabled,
        }


@dataclass
class TimeoutConfig:
    """Timeout configuration for a step."""

    seconds: float = 30.0
    enabled: bool = True

    def to_dict(self) -> Dict[str, Any]:
        return {"seconds": self.seconds, "enabled": self.enabled}


@dataclass
class Step:
    """A single step in a workflow."""

    id: str = field(default_factory=lambda: f"step_{uuid.uuid4().hex[:8]}")
    name: str = ""
    step_type: StepType = StepType.MCP_CALL
    # For MCP_CALL steps
    server: str = ""
    tool: str = ""
    arguments: Dict[str, Any] = field(default_factory=dict)
    # For TRANSFORM steps
    transform_fn: Optional[Callable[..., Any]] = None
    transform_expression: str = ""
    # For CONDITION steps
    condition_expression: str = ""
    condition_on: str = ""
    # For PARALLEL/LOOP steps
    steps: List[Step] = field(default_factory=list)
    # Loop config
    loop_over: str = ""
    loop_variable: str = "item"
    loop_max_iterations: int = 1000
    # Subworkflow
    subworkflow_path: str = ""
    subworkflow_name: str = ""
    # Execution config
    retry: RetryConfig = field(default_factory=RetryConfig)
    timeout: TimeoutConfig = field(default_factory=TimeoutConfig)
    # Flow control
    depends_on: List[str] = field(default_factory=list)
    continue_on_failure: bool = False
    skip_if: str = ""
    # Output
    output_key: str = ""
    output_variables: Dict[str, str] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        """Serialize step to dictionary (excluding functions)."""
        return {
            "id": self.id,
            "name": self.name,
            "step_type": self.step_type.value,
            "server": self.server,
            "tool": self.tool,
            "arguments": self.arguments,
            "transform_expression": self.transform_expression,
            "condition_expression": self.condition_expression,
            "condition_on": self.condition_on,
            "loop_over": self.loop_over,
            "loop_variable": self.loop_variable,
            "loop_max_iterations": self.loop_max_iterations,
            "subworkflow_path": self.subworkflow_path,
            "subworkflow_name": self.subworkflow_name,
            "retry": self.retry.to_dict(),
            "timeout": self.timeout.to_dict(),
            "depends_on": self.depends_on,
            "continue_on_failure": self.continue_on_failure,
            "skip_if": self.skip_if,
            "output_key": self.output_key,
            "output_variables": self.output_variables,
            "steps": [s.to_dict() for s in self.steps] if self.steps else [],
        }


@dataclass
class MCPServer:
    """MCP server configuration."""

    name: str
    command: str
    args: List[str] = field(default_factory=list)
    env: Dict[str, str] = field(default_factory=dict)
    url: str = ""
    transport: str = "stdio"  # stdio | sse | streamable-http
    enabled: bool = True

    def to_dict(self) -> Dict[str, Any]:
        return {
            "name": self.name,
            "command": self.command,
            "args": self.args,
            "env": self.env,
            "url": self.url,
            "transport": self.transport,
            "enabled": self.enabled,
        }


@dataclass
class WorkflowDefinition:
    """Complete workflow definition."""

    name: str
    version: str = "1.0"
    description: str = ""
    variables: Dict[str, Any] = field(default_factory=dict)
    global_retry: Optional[RetryConfig] = None
    global_timeout: Optional[TimeoutConfig] = None
    servers: List[MCPServer] = field(default_factory=list)
    steps: List[Step] = field(default_factory=list)
    entry_point: str = ""
    metadata: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "name": self.name,
            "version": self.version,
            "description": self.description,
            "variables": self.variables,
            "servers": [s.to_dict() for s in self.servers],
            "steps": [s.to_dict() for s in self.steps],
            "entry_point": self.entry_point,
            "metadata": self.metadata,
        }


@dataclass
class StepResult:
    """Result of a step execution."""

    step_id: str
    step_name: str
    status: StepStatus
    output: Any = None
    error: Optional[str] = None
    duration_ms: float = 0.0
    attempts: int = 1
    metadata: Dict[str, Any] = field(default_factory=dict)
    start_time: Optional[str] = None
    end_time: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "step_id": self.step_id,
            "step_name": self.step_name,
            "status": self.status.value,
            "output": self.output,
            "error": self.error,
            "duration_ms": self.duration_ms,
            "attempts": self.attempts,
            "metadata": self.metadata,
            "start_time": self.start_time,
            "end_time": self.end_time,
        }

    def is_success(self) -> bool:
        return self.status == StepStatus.SUCCESS


@dataclass
class WorkflowResult:
    """Complete result of a workflow execution."""

    workflow_name: str
    status: StepStatus  # overall status
    step_results: List[StepResult] = field(default_factory=list)
    variables: Dict[str, Any] = field(default_factory=dict)
    duration_ms: float = 0.0
    started_at: Optional[str] = None
    completed_at: Optional[str] = None
    error: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "workflow_name": self.workflow_name,
            "status": self.status.value,
            "step_results": [r.to_dict() for r in self.step_results],
            "variables": self.variables,
            "duration_ms": self.duration_ms,
            "started_at": self.started_at,
            "completed_at": self.completed_at,
            "error": self.error,
        }

    def is_success(self) -> bool:
        return self.status == StepStatus.SUCCESS
