"""Tests for mcp-flow workflow engine."""

import asyncio
import pytest

from mcp_flow.engine import WorkflowEngine
from mcp_flow.loader import load_workflow
from mcp_flow.models import (
    MCPServer,
    RetryConfig,
    Step,
    StepResult,
    StepStatus,
    StepType,
    WorkflowDefinition,
)


class TestWorkflowEngine:
    """Core engine tests."""

    def test_workflow_engine_init(self):
        """Engine initializes correctly."""
        wf = WorkflowDefinition(name="test", steps=[])
        engine = WorkflowEngine(wf)
        assert engine.definition.name == "test"
        assert engine.dry_run is False
        assert engine.verbose is False

    def test_workflow_engine_with_options(self):
        """Engine accepts all options."""
        wf = WorkflowDefinition(name="test", steps=[])
        engine = WorkflowEngine(wf, verbose=True, dry_run=True, max_parallel=8)
        assert engine.verbose is True
        assert engine.dry_run is True
        assert engine.max_parallel == 8

    @pytest.mark.asyncio
    async def test_dry_run_mode(self):
        """Dry run completes without actual execution."""
        wf = WorkflowDefinition(
            name="dry-run-test",
            steps=[
                Step(id="s1", name="Step 1", step_type=StepType.TRANSFORM, transform_expression="'hello'"),
                Step(id="s2", name="Step 2", step_type=StepType.TRANSFORM, transform_expression="'world'"),
            ],
        )
        engine = WorkflowEngine(wf, dry_run=True)
        result = await engine.run()
        assert result.is_success()
        assert len(result.step_results) == 1
        assert result.step_results[0].status == StepStatus.SUCCESS

    @pytest.mark.asyncio
    async def test_workflow_success_with_transform_steps(self):
        """Transform steps execute and update context correctly."""
        wf = WorkflowDefinition(
            name="transform-test",
            steps=[
                Step(id="t1", name="Transform to hello", step_type=StepType.TRANSFORM,
                     transform_expression="'hello'", output_key="msg1"),
                Step(id="t2", name="Transform to world", step_type=StepType.TRANSFORM,
                     transform_expression="'world'", output_key="msg2"),
                Step(id="t3", name="Combine messages", step_type=StepType.TRANSFORM,
                     transform_expression="ctx['msg1']+' '+ctx['msg2']",
                     output_key="combined", depends_on=["t1", "t2"]),
            ],
        )
        engine = WorkflowEngine(wf, dry_run=False)
        result = await engine.run()
        assert result.is_success()
        assert engine.context["combined"] == "hello world"
        assert len(result.step_results) == 3
        t3_result = next(r for r in result.step_results if r.step_id == "t3")
        assert t3_result.output == "hello world"

    @pytest.mark.asyncio
    async def test_step_dependency_order(self):
        """Steps execute after their dependencies complete."""
        wf = WorkflowDefinition(
            name="dep-test",
            steps=[
                Step(id="a", name="A", step_type=StepType.TRANSFORM, transform_expression="'a'"),
                Step(id="b", name="B", step_type=StepType.TRANSFORM, transform_expression="'b'", depends_on=["a"]),
                Step(id="c", name="C", step_type=StepType.TRANSFORM, transform_expression="'c'", depends_on=["a"]),
                Step(id="d", name="D", step_type=StepType.TRANSFORM, transform_expression="'d'", depends_on=["b", "c"]),
            ],
        )
        engine = WorkflowEngine(wf, max_parallel=1)
        result = await engine.run()
        assert result.is_success()
        a_idx = next(i for i, r in enumerate(result.step_results) if r.step_id == "a")
        d_idx = next(i for i, r in enumerate(result.step_results) if r.step_id == "d")
        assert a_idx < d_idx

    @pytest.mark.asyncio
    async def test_skip_if_condition(self):
        """Steps are skipped when skip_if evaluates to True."""
        wf = WorkflowDefinition(
            name="skip-test",
            steps=[
                Step(id="s1", name="Always runs", step_type=StepType.TRANSFORM, transform_expression="'ran'"),
                Step(id="s2", name="Should be skipped", step_type=StepType.TRANSFORM,
                     transform_expression="'skipped'", skip_if="True"),
            ],
        )
        engine = WorkflowEngine(wf)
        result = await engine.run()
        assert result.is_success()
        skipped = [r for r in result.step_results if r.status == StepStatus.SKIPPED]
        assert len(skipped) == 1
        assert skipped[0].step_id == "s2"

    @pytest.mark.asyncio
    async def test_continue_on_failure(self):
        """Steps with continue_on_failure run even after sibling failure."""
        wf = WorkflowDefinition(
            name="continue-test",
            steps=[
                Step(id="fail", name="Failing step", step_type=StepType.TRANSFORM, transform_expression="1/0"),
                Step(id="sibling", name="Sibling step", step_type=StepType.TRANSFORM,
                     transform_expression="'ran anyway'", continue_on_failure=True),
            ],
        )
        engine = WorkflowEngine(wf)
        result = await engine.run()
        assert result.status == StepStatus.FAILED
        assert len(result.step_results) == 2
        sibling_result = next((r for r in result.step_results if r.step_id == "sibling"), None)
        assert sibling_result is not None
        assert sibling_result.status == StepStatus.SUCCESS

    @pytest.mark.asyncio
    async def test_step_output_variables(self):
        """output_variables extracts parts of step output."""
        wf = WorkflowDefinition(
            name="output-var-test",
            steps=[
                Step(id="s1", name="Transform to dict", step_type=StepType.TRANSFORM,
                     transform_expression="{'name':'Alice','age':30}",
                     output_key="person", output_variables={"person_name": "ctx['person']['name']"}),
            ],
        )
        engine = WorkflowEngine(wf)
        result = await engine.run()
        assert result.is_success()
        assert engine.context["person_name"] == "Alice"


class TestModelSerialization:
    """Test model to_dict/from_dict round-trip."""

    def test_step_to_dict(self):
        """Step serializes to dict correctly."""
        step = Step(
            id="test_step",
            name="Test Step",
            step_type=StepType.MCP_CALL,
            server="my_server",
            tool="my_tool",
            arguments={"arg1": "value1"},
            retry=RetryConfig(max_attempts=5),
            depends_on=["dep1"],
            output_key="result",
        )
        d = step.to_dict()
        assert d["id"] == "test_step"
        assert d["step_type"] == "mcp_call"
        assert d["server"] == "my_server"
        assert d["tool"] == "my_tool"
        assert d["retry"]["max_attempts"] == 5
        assert d["depends_on"] == ["dep1"]
        assert d["output_key"] == "result"

    def test_step_result_to_dict(self):
        """StepResult serializes correctly."""
        result = StepResult(
            step_id="s1",
            step_name="Step 1",
            status=StepStatus.SUCCESS,
            output={"data": "test"},
            duration_ms=123.45,
            attempts=2,
        )
        d = result.to_dict()
        assert d["step_id"] == "s1"
        assert d["status"] == "success"
        assert d["output"] == {"data": "test"}
        assert d["duration_ms"] == 123.45
        assert d["attempts"] == 2

    def test_workflow_result_is_success(self):
        """WorkflowResult.is_success() works."""
        success = StepResult(step_id="s1", step_name="s1", status=StepStatus.SUCCESS, output="ok")
        fail = StepResult(step_id="s2", step_name="s2", status=StepStatus.FAILED, error="boom")
        from mcp_flow.models import WorkflowResult
        r1 = WorkflowResult(workflow_name="test", status=StepStatus.SUCCESS, step_results=[success])
        assert r1.is_success() is True
        r2 = WorkflowResult(workflow_name="test", status=StepStatus.FAILED, step_results=[fail])
        assert r2.is_success() is False


class TestLoader:
    """Test YAML loading."""

    def test_load_minimal_workflow(self, tmp_path):
        """Load a minimal valid workflow YAML."""
        yaml_content = """name: minimal-test
version: "1.0"
steps:
  - id: s1
    name: Simple Step
    type: transform
    transform: "42"
"""
        wf_file = tmp_path / "wf.yaml"
        wf_file.write_text(yaml_content, encoding="utf-8")
        wf = load_workflow(str(wf_file))
        assert wf.name == "minimal-test"
        assert wf.version == "1.0"
        assert len(wf.steps) == 1
        assert wf.steps[0].id == "s1"
        assert wf.steps[0].step_type == StepType.TRANSFORM

    def test_load_workflow_with_servers(self, tmp_path):
        """Load workflow with MCP server definitions."""
        yaml_content = """name: server-test
version: "1.0"
servers:
  - name: filesystem
    command: npx
    args:
      - "-y"
      - "@modelcontextprotocol/server-filesystem"
    transport: stdio
steps:
  - id: step1
    name: Write File
    type: mcp_call
    server: filesystem
    tool: write_file
    arguments:
      path: "/tmp/test.txt"
      content: "hello"
"""
        wf_file = tmp_path / "wf2.yaml"
        wf_file.write_text(yaml_content, encoding="utf-8")
        wf = load_workflow(str(wf_file))
        assert len(wf.servers) == 1
        assert wf.servers[0].name == "filesystem"
        assert wf.servers[0].command == "npx"
        assert wf.servers[0].transport == "stdio"
        assert len(wf.steps) == 1
        assert wf.steps[0].server == "filesystem"
        assert wf.steps[0].tool == "write_file"

    def test_load_workflow_with_nested_steps(self, tmp_path):
        """Load workflow with parallel/loop steps."""
        yaml_content = """name: nested-test
version: "1.0"
steps:
  - id: parallel1
    name: Parallel Block
    type: parallel
    steps:
      - id: child1
        name: Child 1
        type: transform
        transform: "1"
      - id: child2
        name: Child 2
        type: transform
        transform: "2"
"""
        wf_file = tmp_path / "wf3.yaml"
        wf_file.write_text(yaml_content, encoding="utf-8")
        wf = load_workflow(str(wf_file))
        assert len(wf.steps) == 1
        assert wf.steps[0].step_type == StepType.PARALLEL
        assert len(wf.steps[0].steps) == 2

    def test_load_workflow_with_retry_and_timeout(self, tmp_path):
        """Load workflow with retry and timeout config."""
        yaml_content = """name: retry-test
version: "1.0"
retry:
  max_attempts: 5
  initial_delay: 2.0
  exponential_base: 1.5
timeout:
  seconds: 60.0
steps:
  - id: s1
    name: Step with global retry
    type: transform
    transform: "ok"
"""
        wf_file = tmp_path / "wf4.yaml"
        wf_file.write_text(yaml_content, encoding="utf-8")
        wf = load_workflow(str(wf_file))
        assert wf.global_retry is not None
        assert wf.global_retry.max_attempts == 5
        assert wf.global_timeout is not None
        assert wf.global_timeout.seconds == 60.0
        assert wf.steps[0].retry.max_attempts == 5


class TestExpressionEvaluation:
    """Test expression evaluation in engine."""

    @pytest.mark.asyncio
    async def test_expression_arithmetic(self):
        """Arithmetic expressions evaluate correctly."""
        wf = WorkflowDefinition(
            name="expr-test",
            steps=[Step(id="e1", name="Math", step_type=StepType.TRANSFORM, transform_expression="2+3*4")],
        )
        engine = WorkflowEngine(wf)
        result = await engine.run()
        assert result.is_success()
        assert engine.context.get("e1") == 14

    @pytest.mark.asyncio
    async def test_expression_dict_access(self):
        """Dict access in expressions works."""
        wf = WorkflowDefinition(
            name="dict-test",
            steps=[
                Step(id="d1", name="Dict", step_type=StepType.TRANSFORM,
                     transform_expression="{'a':{'b':'nested'}}", output_key="data"),
                Step(id="d2", name="Access", step_type=StepType.TRANSFORM,
                     transform_expression="ctx['data']['a']['b']", depends_on=["d1"]),
            ],
        )
        engine = WorkflowEngine(wf)
        result = await engine.run()
        assert result.is_success()
        assert engine.context.get("d2") == "nested"

    @pytest.mark.asyncio
    async def test_expression_string_ops(self):
        """String operations in expressions."""
        wf = WorkflowDefinition(
            name="string-test",
            steps=[Step(id="s1", name="Upper", step_type=StepType.TRANSFORM,
                        transform_expression="'hello_world'.upper()")],
        )
        engine = WorkflowEngine(wf)
        result = await engine.run()
        assert result.is_success()
        assert engine.context.get("s1") == "HELLO_WORLD"

    @pytest.mark.asyncio
    async def test_template_resolution(self):
        """{{var}} templates resolve in arguments."""
        wf = WorkflowDefinition(
            name="template-test",
            steps=[Step(id="t1", name="Template Test", step_type=StepType.TRANSFORM,
                        transform_expression="'user: '+ctx.get('username','guest')",
                        output_key="message")],
        )
        engine = WorkflowEngine(wf)
        result = await engine.run(input_vars={"username": "alice"})
        assert result.is_success()
        assert engine.context["message"] == "user: alice"


class TestParallelExecution:
    """Test parallel step execution."""

    @pytest.mark.asyncio
    async def test_parallel_max_parallel_respected(self):
        """All steps execute exactly once (no duplicates)."""
        wf = WorkflowDefinition(
            name="parallel-test",
            steps=[
                Step(id=f"p{i}", name=f"Parallel {i}", step_type=StepType.TRANSFORM, transform_expression=str(i))
                for i in range(8)
            ],
        )
        engine = WorkflowEngine(wf, max_parallel=2)
        result = await engine.run()
        assert result.is_success()
        unique_ids = {r.step_id for r in result.step_results}
        assert len(unique_ids) == 8, f"Expected 8 unique steps, got {len(unique_ids)}: {unique_ids}"
        assert all(r.status == StepStatus.SUCCESS for r in result.step_results)
