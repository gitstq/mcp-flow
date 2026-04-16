"""Core workflow orchestration engine for mcp-flow."""

from __future__ import annotations

import asyncio
import json
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from typing import Any, Dict, List, Optional, Set

import anyio
import structlog
import tenacity
from tenacity import (
    RetryCallState,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
)

from mcp_flow.models import (
    MCPServer,
    Step,
    StepResult,
    StepStatus,
    StepType,
    WorkflowDefinition,
    WorkflowResult,
)
from mcp_flow.mcp_client import MCPClient

logger = structlog.get_logger()


class WorkflowEngine:
    """Orchestration engine for MCP-based workflows."""

    def __init__(
        self,
        definition: WorkflowDefinition,
        verbose: bool = False,
        dry_run: bool = False,
        max_parallel: int = 4,
    ):
        self.definition = definition
        self.verbose = verbose
        self.dry_run = dry_run
        self.max_parallel = max_parallel
        self.context: Dict[str, Any] = dict(definition.variables)
        self.mcp_clients: Dict[str, MCPClient] = {}
        self._executor = ThreadPoolExecutor(max_workers=max_parallel)
        self._stopped = False
        self._results: List[StepResult] = []

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------

    async def initialize(self) -> None:
        """Start all MCP servers and connect clients."""
        for server_cfg in self.definition.servers:
            if not server_cfg.enabled:
                continue
            client = MCPClient(server_cfg)
            try:
                await client.connect()
                self.mcp_clients[server_cfg.name] = client
                logger.info("mcp_server_connected", server=server_cfg.name)
            except Exception as e:
                logger.warning("mcp_server_connect_failed", server=server_cfg.name, error=str(e))
                if not self.dry_run:
                    raise

    async def shutdown(self) -> None:
        """Disconnect all MCP clients."""
        for name, client in self.mcp_clients.items():
            try:
                await client.disconnect()
            except Exception as e:
                logger.warning("mcp_server_disconnect_error", server=name, error=str(e))
        self._executor.shutdown(wait=False)

    # ------------------------------------------------------------------
    # Core execution
    # ------------------------------------------------------------------

    async def run(self, input_vars: Optional[Dict[str, Any]] = None) -> WorkflowResult:
        """Execute the full workflow."""
        if input_vars:
            self.context.update(input_vars)

        start = time.monotonic()
        started_at = datetime.utcnow().isoformat() + "Z"
        overall_status = StepStatus.SUCCESS
        self._results = []
        self._stopped = False

        logger.info("workflow_starting", name=self.definition.name, dry_run=self.dry_run)

        try:
            if self.dry_run:
                self._results.append(
                    StepResult(
                        step_id="dry_run",
                        step_name=self.definition.name,
                        status=StepStatus.SUCCESS,
                        output={"message": "Dry run mode — no actual execution"},
                    )
                )
                return WorkflowResult(
                    workflow_name=self.definition.name,
                    status=StepStatus.SUCCESS,
                    step_results=self._results,
                    duration_ms=0,
                    started_at=started_at,
                    completed_at=datetime.utcnow().isoformat() + "Z",
                )

            await self.initialize()

            # Build dependency graph
            entry_steps = self._get_entry_steps()
            await self._execute_steps(entry_steps)

            # Determine overall status
            failed = [r for r in self._results if r.status == StepStatus.FAILED]
            if failed:
                overall_status = StepStatus.FAILED

        except Exception as e:
            overall_status = StepStatus.FAILED
            logger.error("workflow_failed", name=self.definition.name, error=str(e))
            self._results.append(
                StepResult(
                    step_id="__workflow__",
                    step_name=self.definition.name,
                    status=StepStatus.FAILED,
                    error=str(e),
                )
            )
        finally:
            try:
                await self.shutdown()
            except Exception:
                pass

        duration_ms = (time.monotonic() - start) * 1000
        result = WorkflowResult(
            workflow_name=self.definition.name,
            status=overall_status,
            step_results=self._results,
            variables=self.context,
            duration_ms=duration_ms,
            started_at=started_at,
            completed_at=datetime.utcnow().isoformat() + "Z",
            error=None if overall_status == StepStatus.SUCCESS else "One or more steps failed",
        )

        logger.info(
            "workflow_completed",
            name=self.definition.name,
            status=overall_status.value,
            duration_ms=round(duration_ms, 2),
        )

        return result

    # ------------------------------------------------------------------
    # Step execution helpers
    # ------------------------------------------------------------------

    def _get_entry_steps(self) -> List[Step]:
        """Get steps with no unmet dependencies."""
        if self.definition.entry_point:
            return [s for s in self.definition.steps if s.id == self.definition.entry_point]
        return [s for s in self.definition.steps if not s.depends_on]

    def _get_ready_steps(self, completed_ids: Set[str]) -> List[Step]:
        """Get steps whose dependencies are all satisfied."""
        ready = []
        for step in self.definition.steps:
            if step.id in completed_ids:
                continue
            if all(dep in completed_ids for dep in step.depends_on):
                ready.append(step)
        return ready

    async def _execute_steps(self, steps: List[Step]) -> None:
        """Execute steps respecting dependency order, parallel where possible."""
        completed: Set[str] = set()
        pending = list(steps)

        while pending and not self._stopped:
            # Take as many parallel steps as allowed
            batch = pending[: self.max_parallel]
            pending = pending[self.max_parallel :]

            results = await asyncio.gather(
                *[self._execute_step(s) for s in batch], return_exceptions=True
            )

            # Collect all results first, then process
            batch_failures = []
            for i, result in enumerate(results):
                step = batch[i]
                if isinstance(result, Exception):
                    step_result = StepResult(
                        step_id=step.id,
                        step_name=step.name or step.id,
                        status=StepStatus.FAILED,
                        error=str(result),
                    )
                    self._results.append(step_result)
                    if not step.continue_on_failure:
                        batch_failures.append(step)
                else:
                    self._results.append(result)
                    if result.is_success():
                        completed.add(step.id)

            # If any non-continue-on-failure step failed, stop workflow
            if batch_failures:
                self._stopped = True
                for s in pending:
                    self._results.append(
                        StepResult(step_id=s.id, step_name=s.name or s.id, status=StepStatus.SKIPPED)
                    )
                break


            # Add newly completed steps and get next batch
            if not self._stopped:
                for s in batch:
                    if s.id not in completed:
                        completed.add(s.id)
                ready = self._get_ready_steps(completed)
                # Avoid re-adding steps that are already completed or already pending
                already_pending = {s.id for s in pending}
                for step in ready:
                    if step.id not in completed and step.id not in already_pending:
                        pending.append(step)

    async def _execute_step(self, step: Step) -> StepResult:
        """Execute a single step with retry and timeout."""
        step_start = time.monotonic()
        start_time = datetime.utcnow().isoformat() + "Z"
        attempts = 0

        # Check skip condition
        if step.skip_if:
            try:
                if self._eval_expr(step.skip_if, self.context):
                    logger.info("step_skipped", step=step.id, reason=step.skip_if)
                    return StepResult(
                        step_id=step.id,
                        step_name=step.name or step.id,
                        status=StepStatus.SKIPPED,
                        duration_ms=(time.monotonic() - step_start) * 1000,
                        start_time=start_time,
                        end_time=datetime.utcnow().isoformat() + "Z",
                    )
            except Exception as e:
                logger.warning("skip_condition_error", step=step.id, error=str(e))

        # Retry loop
        retry_cfg = step.retry
        last_error: Optional[str] = None

        for attempt in range(1, retry_cfg.max_attempts + 1):
            attempts = attempt
            try:
                output = await asyncio.wait_for(
                    self._run_step_logic(step),
                    timeout=step.timeout.seconds if step.timeout.enabled else None,
                )

                # Store output
                if step.output_key:
                    self.context[step.output_key] = output
                else:
                    # Default: store by step id for transform/condition steps
                    self.context[step.id] = output
                for var_name, expr in step.output_variables.items():
                    self.context[var_name] = self._eval_expr(expr, self.context)

                end_time = datetime.utcnow().isoformat() + "Z"
                duration_ms = (time.monotonic() - step_start) * 1000

                logger.info(
                    "step_completed",
                    step=step.id,
                    name=step.name,
                    duration_ms=round(duration_ms, 2),
                    attempt=attempt,
                )

                return StepResult(
                    step_id=step.id,
                    step_name=step.name or step.id,
                    status=StepStatus.SUCCESS,
                    output=output,
                    duration_ms=duration_ms,
                    attempts=attempts,
                    start_time=start_time,
                    end_time=end_time,
                )

            except asyncio.TimeoutError:
                last_error = f"Step timed out after {step.timeout.seconds}s"
                logger.warning("step_timeout", step=step.id, attempt=attempt)
            except Exception as e:
                last_error = str(e)
                logger.warning("step_attempt_failed", step=step.id, attempt=attempt, error=str(e))

            if attempt < retry_cfg.max_attempts:
                delay = min(
                    retry_cfg.initial_delay * (retry_cfg.exponential_base ** (attempt - 1)),
                    retry_cfg.max_delay,
                )
                logger.info("step_retry_delay", step=step.id, delay=delay, next_attempt=attempt + 1)
                await asyncio.sleep(delay)

        # All retries exhausted
        end_time = datetime.utcnow().isoformat() + "Z"
        duration_ms = (time.monotonic() - step_start) * 1000
        return StepResult(
            step_id=step.id,
            step_name=step.name or step.id,
            status=StepStatus.FAILED,
            error=last_error,
            duration_ms=duration_ms,
            attempts=attempts,
            start_time=start_time,
            end_time=end_time,
        )

    async def _run_step_logic(self, step: Step) -> Any:
        """Route step execution to the appropriate handler."""
        if step.step_type == StepType.MCP_CALL:
            return await self._execute_mcp_call(step)
        elif step.step_type == StepType.TRANSFORM:
            return self._execute_transform(step)
        elif step.step_type == StepType.CONDITION:
            return self._execute_condition(step)
        elif step.step_type == StepType.PARALLEL:
            return await self._execute_parallel(step)
        elif step.step_type == StepType.LOOP:
            return await self._execute_loop(step)
        elif step.step_type == StepType.SUBWORKFLOW:
            return await self._execute_subworkflow(step)
        else:
            raise ValueError(f"Unknown step type: {step.step_type}")

    # ------------------------------------------------------------------
    # Step type handlers
    # ------------------------------------------------------------------

    async def _execute_mcp_call(self, step: Step) -> Any:
        """Call an MCP server tool."""
        client = self.mcp_clients.get(step.server)
        if not client:
            # Try to find by name
            for name, c in self.mcp_clients.items():
                if name == step.server:
                    client = c
                    break
        if not client:
            raise RuntimeError(f"MCP server '{step.server}' not connected. Available: {list(self.mcp_clients.keys())}")

        # Resolve arguments with context
        resolved_args = {}
        for k, v in step.arguments.items():
            if isinstance(v, str) and "{{" in v:
                resolved_args[k] = self._resolve_template(v, self.context)
            else:
                resolved_args[k] = v

        result = await client.call_tool(step.tool, resolved_args)
        return result

    def _execute_transform(self, step: Step) -> Any:
        """Apply a transform expression to context."""
        if step.transform_expression:
            return self._eval_expr(step.transform_expression, self.context)
        if step.transform_fn:
            return step.transform_fn(self.context)
        raise ValueError(f"Transform step {step.id} has no expression or function")

    def _execute_condition(self, step: Step) -> bool:
        """Evaluate a condition and return boolean."""
        if step.condition_expression:
            result = self._eval_expr(step.condition_expression, self.context)
            return bool(result)
        raise ValueError(f"Condition step {step.id} has no expression")

    async def _execute_parallel(self, step: Step) -> List[Any]:
        """Execute child steps in parallel."""
        if not step.steps:
            return []
        results = await asyncio.gather(
            *[self._execute_step(s) for s in step.steps], return_exceptions=True
        )
        outputs = []
        for i, r in enumerate(results):
            if isinstance(r, Exception):
                outputs.append({"error": str(r)})
            else:
                outputs.append(r.output if hasattr(r, "output") else r)
        return outputs

    async def _execute_loop(self, step: Step) -> List[Any]:
        """Execute child steps for each item in a collection."""
        collection = self.context.get(step.loop_over, [])
        if not isinstance(collection, (list, tuple, range, str)):
            collection = [collection]

        results = []
        iteration_count = 0

        for item in collection:
            if iteration_count >= step.loop_max_iterations:
                logger.warning("loop_max_iterations_reached", step=step.id, limit=step.loop_max_iterations)
                break
            iteration_count += 1
            # Set loop variable
            self.context[step.loop_variable] = item
            # Execute child steps sequentially
            step_outputs = []
            for child in step.steps:
                result = await self._execute_step(child)
                step_outputs.append(result.output if hasattr(result, "output") else result)
                if result.status == StepStatus.FAILED and not child.continue_on_failure:
                    break
            results.append(step_outputs)

        return results

    async def _execute_subworkflow(self, step: Step) -> Any:
        """Execute a named subworkflow (defined inline or referenced)."""
        # Find subworkflow definition
        sub_name = step.subworkflow_name
        if not sub_name:
            raise ValueError("Subworkflow step requires subworkflow_name")
        # Execute the referenced steps as a sub-workflow
        sub_steps = [s for s in step.steps]
        if not sub_steps:
            raise ValueError(f"Subworkflow '{sub_name}' has no steps defined")
        results = []
        for s in sub_steps:
            r = await self._execute_step(s)
            results.append(r.output if hasattr(r, "output") else r)
        return results

    # ------------------------------------------------------------------
    # Expression evaluation
    # ------------------------------------------------------------------

    def _eval_expr(self, expr: str, ctx: Dict[str, Any]) -> Any:
        """Safely evaluate a Python expression against context."""
        # Block dangerous patterns before eval
        import re
        blocked = re.compile(
            r'(?i)\b(__import__|open\s*\(|\beval\s*\(|\bexec\s*\(|'
            r'compile\s*\(|\bgetattr\s*\(|\bsetattr\s*\(|\bdelattr\s*\(|'
            r'type\s*\(.*\(|\bvars\s*\(|\bdir\s*\(|\blocals\s*\(|\bglobals\s*\(|\brin)'
        )
        if blocked.search(expr):
            raise ValueError(f"Expression contains blocked keyword/pattern: {expr}")

        try:
            local_vars = {"ctx": ctx, **ctx}
            result = eval(expr, {"__builtins__": {}}, local_vars)  # noqa: S307
            return result
        except Exception as e:
            logger.error("expression_eval_error", expr=expr, error=str(e))
            raise

    def _resolve_template(self, template: str, ctx: Dict[str, Any]) -> Any:
        """Resolve {{var.path}} templates."""
        import re
        pattern = re.compile(r'\{\{([^}]+)\}\}')

        def replacer(m):
            expr = m.group(1).strip()
            try:
                return str(self._eval_expr(expr, ctx))
            except Exception:
                return m.group(0)

        resolved = pattern.sub(replacer, template)

        # Try to parse as JSON
        if resolved.startswith("{") or resolved.startswith("["):
            try:
                return json.loads(resolved)
            except (json.JSONDecodeError, ValueError):
                pass

        # Try numeric
        try:
            if "." in resolved:
                return float(resolved)
            return int(resolved)
        except ValueError:
            return resolved
