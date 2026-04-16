"""YAML loader for mcp-flow workflows."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Dict, List, Optional

import yaml
from yaml import Loader

from mcp_flow.models import (
    MCPServer,
    RetryConfig,
    Step,
    StepType,
    TimeoutConfig,
    WorkflowDefinition,
)


def load_workflow(path: str) -> WorkflowDefinition:
    """Load a workflow definition from a YAML file."""
    path = os.path.expanduser(path)
    if not os.path.exists(path):
        raise FileNotFoundError(f"Workflow file not found: {path}")

    with open(path, encoding="utf-8") as f:
        data = yaml.load(f, Loader=Loader)

    return _parse_workflow_dict(data)


def _parse_workflow_dict(data: Dict[str, Any]) -> WorkflowDefinition:
    """Parse raw YAML dict into WorkflowDefinition."""
    name = data.get("name", "Unnamed Workflow")
    version = data.get("version", "1.0")
    description = data.get("description", "")
    variables = data.get("variables", {})
    entry_point = data.get("entry_point", "")

    # Global retry/timeout
    global_retry = _parse_retry(data.get("retry"))
    global_timeout = _parse_timeout(data.get("timeout"))

    # Servers
    servers = [_parse_server(s) for s in data.get("servers", [])]

    # Steps
    steps = [_parse_step(s, global_retry, global_timeout) for s in data.get("steps", [])]

    return WorkflowDefinition(
        name=name,
        version=version,
        description=description,
        variables=variables,
        global_retry=global_retry,
        global_timeout=global_timeout,
        servers=servers,
        steps=steps,
        entry_point=entry_point,
    )


def _parse_retry(data: Optional[Dict[str, Any]]) -> Optional[RetryConfig]:
    if not data:
        return None
    return RetryConfig(
        max_attempts=data.get("max_attempts", 3),
        initial_delay=float(data.get("initial_delay", 1.0)),
        max_delay=float(data.get("max_delay", 60.0)),
        exponential_base=float(data.get("exponential_base", 2.0)),
        retry_on=tuple(data.get("retry_on", ["exception", "failure"])),
        enabled=data.get("enabled", True),
    )


def _parse_timeout(data: Optional[Dict[str, Any]]) -> Optional[TimeoutConfig]:
    if not data:
        return None
    return TimeoutConfig(
        seconds=float(data.get("seconds", 30.0)),
        enabled=data.get("enabled", True),
    )


def _parse_server(data: Dict[str, Any]) -> MCPServer:
    return MCPServer(
        name=data["name"],
        command=data["command"],
        args=data.get("args", []),
        env=data.get("env", {}),
        url=data.get("url", ""),
        transport=data.get("transport", "stdio"),
        enabled=data.get("enabled", True),
    )


def _parse_step(
    data: Dict[str, Any],
    global_retry: Optional[RetryConfig],
    global_timeout: Optional[TimeoutConfig],
) -> Step:
    """Parse a step definition."""
    step_type_str = data.get("type", "mcp_call")
    try:
        step_type = StepType(step_type_str)
    except ValueError:
        step_type = StepType.MCP_CALL

    # Retry
    retry_data = data.get("retry")
    if retry_data is None and global_retry:
        retry = RetryConfig(
            max_attempts=global_retry.max_attempts,
            initial_delay=global_retry.initial_delay,
            max_delay=global_retry.max_delay,
            exponential_base=global_retry.exponential_base,
            retry_on=global_retry.retry_on,
            enabled=global_retry.enabled,
        )
    else:
        retry = _parse_retry(retry_data) or RetryConfig()

    # Timeout
    timeout_data = data.get("timeout")
    if timeout_data is None and global_timeout:
        timeout = TimeoutConfig(
            seconds=global_timeout.seconds,
            enabled=global_timeout.enabled,
        )
    else:
        timeout = _parse_timeout(timeout_data) or TimeoutConfig()

    step = Step(
        id=data.get("id", data.get("name", "")),
        name=data.get("name", ""),
        step_type=step_type,
        server=data.get("server", ""),
        tool=data.get("tool", ""),
        arguments=data.get("arguments", {}),
        transform_expression=data.get("transform", ""),
        condition_expression=data.get("condition", ""),
        condition_on=data.get("condition_on", ""),
        loop_over=data.get("loop_over", ""),
        loop_variable=data.get("loop_variable", "item"),
        loop_max_iterations=int(data.get("loop_max_iterations", 1000)),
        subworkflow_path=data.get("subworkflow_path", ""),
        subworkflow_name=data.get("subworkflow_name", ""),
        retry=retry,
        timeout=timeout,
        depends_on=data.get("depends_on", []),
        continue_on_failure=data.get("continue_on_failure", False),
        skip_if=data.get("skip_if", ""),
        output_key=data.get("output", ""),
        output_variables=data.get("output_variables", {}),
    )

    # Parse nested steps for parallel/loop/subworkflow
    if "steps" in data and isinstance(data["steps"], list):
        step.steps = [
            _parse_step(s, global_retry, global_timeout)
            for s in data["steps"]
        ]

    return step


def save_workflow(workflow: WorkflowDefinition, path: str) -> None:
    """Save a workflow definition to a YAML file."""
    path = os.path.expanduser(path)
    with open(path, "w", encoding="utf-8") as f:
        yaml.dump(
            workflow.to_dict(),
            f,
            default_flow_style=False,
            allow_unicode=True,
            sort_keys=False,
        )
