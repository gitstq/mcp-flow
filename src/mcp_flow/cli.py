"""Command-line interface for mcp-flow."""

from __future__ import annotations

import asyncio
import json
import os
import sys
from typing import Any, Dict, List, Optional

import click
import structlog
from rich.console import Console
from rich.panel import Panel
from rich.progress import Progress, SpinnerColumn, TextColumn, BarColumn, TimeElapsedColumn
from rich.syntax import Syntax
from rich.table import Table

from mcp_flow import __version__
from mcp_flow.engine import WorkflowEngine
from mcp_flow.loader import load_workflow
from mcp_flow.models import WorkflowResult

console = Console()


def setup_logging(verbose: bool = False, quiet: bool = False) -> None:
    """Configure structured logging."""
    import logging as _logging

    if quiet:
        level = _logging.ERROR
    elif verbose:
        level = _logging.DEBUG
    else:
        level = _logging.INFO

    structlog.configure(
        wrapper_class=structlog.make_filtering_bound_logger(level),
        processors=[
            structlog.stdlib.filter_by_level,
            structlog.stdlib.add_logger_name,
            structlog.stdlib.add_log_level,
            structlog.stdlib.PositionalArgumentsFormatter(),
            structlog.processors.TimeStamper(fmt="iso", utc=True),
            structlog.processors.StackInfoRenderer(),
            structlog.processors.format_exc_info,
            structlog.processors.UnicodeDecoder(),
            structlog.dev.ConsoleRenderer(
                colors=True, exception_formatter=structlog.dev.plain_traceback
            ),
        ],
        context_class=dict,
        logger_factory=structlog.stdlib.LoggerFactory(),
        cache_logger_on_first_use=True,
    )


def render_result(result: WorkflowResult, console: Console) -> None:
    """Render workflow result with rich formatting."""
    status_color = "green" if result.is_success() else "red"
    status_icon = "✅" if result.is_success() else "❌"

    console.print()
    console.print(
        Panel(
            f"[bold]{status_icon} Workflow:[/bold] {result.workflow_name}\n"
            f"[bold]Status:[/bold] [{status_color}]{result.status.value}[/{status_color}]\n"
            f"[bold]Duration:[/bold] {result.duration_ms:.2f}ms\n"
            f"[bold]Steps:[/bold] {len(result.step_results)} executed",
            title="Workflow Result",
            border_style=status_color,
        )
    )

    # Step results table
    table = Table(title="Step Results", show_header=True, header_style="bold magenta")
    table.add_column("ID", style="cyan", no_wrap=True)
    table.add_column("Name", style="white")
    table.add_column("Status", style="green")
    table.add_column("Duration (ms)", justify="right", style="yellow")
    table.add_column("Attempts", justify="right", style="blue")
    table.add_column("Error", style="red")

    for r in result.step_results:
        status_color_map = {
            "success": "green",
            "failed": "red",
            "running": "yellow",
            "pending": "dim",
            "skipped": "dim",
            "retrying": "yellow",
        }
        sc = status_color_map.get(r.status.value, "white")
        error_str = r.error or ""
        if len(error_str) > 50:
            error_str = error_str[:50] + "..."
        table.add_row(
            r.step_id,
            r.step_name,
            f"[{sc}]{r.status.value}[/{sc}]",
            f"{r.duration_ms:.1f}",
            str(r.attempts),
            error_str,
        )

    console.print(table)


@click.group(invoke_without_command=True)
@click.pass_context
def main(ctx: click.Context) -> None:
    """mcp-flow — Python-native MCP workflow orchestration engine.

    Build, run, and scale AI agent pipelines with YAML definitions
    and native MCP protocol support.
    """
    if ctx.invoked_subcommand is None:
        console.print(
            Panel(
                "[bold cyan]mcp-flow[/bold cyan] v" + __version__ + "\n"
                "Python-native MCP workflow orchestration engine\n\n"
                "[dim]Use --help to see available commands[/dim]",
                border_style="cyan",
            )
        )


# ------------------------------------------------------------------
# run command
# ------------------------------------------------------------------

@main.command()
@click.argument("workflow_file", type=click.Path(exists=True))
@click.option(
    "--input", "-i", "input_vars",
    multiple=True,
    type=str,
    help="Input variables as KEY=VALUE pairs",
)
@click.option("--dry-run", is_flag=True, help="Validate workflow without executing steps")
@click.option("--verbose", "-v", is_flag=True, help="Enable verbose output")
@click.option("--quiet", "-q", is_flag=True, help="Suppress non-error output")
@click.option(
    "--output", "-o", type=click.Choice(["json", "yaml", "table"]),
    default="table",
    help="Output format for results",
)
@click.option("--max-parallel", type=int, default=4, help="Max parallel step execution")
@click.option("--var", multiple=True, type=str, help="Set workflow variables KEY=VALUE")
def run(
    workflow_file: str,
    input_vars: tuple,
    dry_run: bool,
    verbose: bool,
    quiet: bool,
    output: str,
    max_parallel: int,
    var: tuple,
) -> None:
    """Run a workflow from a YAML file."""
    setup_logging(verbose, quiet)

    # Parse workflow
    try:
        workflow = load_workflow(workflow_file)
    except Exception as e:
        console.print(f"[red]Error loading workflow:[/red] {e}")
        sys.exit(1)

    # Parse variables
    vars_dict: Dict[str, Any] = {}
    for v in list(var) + list(input_vars):
        if "=" in v:
            k, val = v.split("=", 1)
            # Try to parse as JSON, else treat as string
            try:
                vars_dict[k.strip()] = json.loads(val)
            except (json.JSONDecodeError, ValueError):
                vars_dict[k.strip()] = val

    # Run workflow
    engine = WorkflowEngine(
        definition=workflow,
        verbose=verbose,
        dry_run=dry_run,
        max_parallel=max_parallel,
    )

    async def _run() -> WorkflowResult:
        result = await engine.run(input_vars=vars_dict)
        return result

    try:
        with Progress(
            SpinnerColumn(),
            TextColumn("[progress.description]{task.description}"),
            BarColumn(),
            TimeElapsedColumn(),
            console=console,
        ) as progress:
            task = progress.add_task(
                f"[cyan]Running workflow: {workflow.name}...", total=None
            )
            result = asyncio.run(_run())
            progress.update(task, completed=True, description="Done!")

        if output == "json":
            console.print(json.dumps(result.to_dict(), indent=2, ensure_ascii=False))
        elif output == "yaml":
            import yaml
            console.print(yaml.dump(result.to_dict(), default_flow_style=False, allow_unicode=True))
        else:
            render_result(result, console)

        sys.exit(0 if result.is_success() else 1)

    except KeyboardInterrupt:
        console.print("\n[yellow]Workflow interrupted by user[/yellow]")
        sys.exit(130)
    except Exception as e:
        console.print(f"[red]Fatal error:[/red] {e}")
        if verbose:
            import traceback
            console.print(traceback.format_exc())
        sys.exit(1)


# ------------------------------------------------------------------
# validate command
# ------------------------------------------------------------------

@main.command()
@click.argument("workflow_file", type=click.Path(exists=True))
@click.option("--verbose", "-v", is_flag=True, help="Show detailed validation output")
def validate(workflow_file: str, verbose: bool) -> None:
    """Validate a workflow YAML file."""
    setup_logging(verbose, False)

    try:
        workflow = load_workflow(workflow_file)
    except Exception as e:
        console.print(f"[red]✗ YAML Parse Error:[/red] {e}")
        sys.exit(1)

    errors: List[str] = []
    warnings: List[str] = []

    # Check for steps
    if not workflow.steps:
        errors.append("No steps defined in workflow")

    # Check step IDs are unique
    step_ids = [s.id for s in workflow.steps]
    if len(step_ids) != len(set(step_ids)):
        duplicates = [i for i in step_ids if step_ids.count(i) > 1]
        errors.append(f"Duplicate step IDs: {set(duplicates)}")

    # Check dependencies reference valid step IDs
    all_ids = set(step_ids)
    for step in workflow.steps:
        for dep in step.depends_on:
            if dep not in all_ids:
                errors.append(f"Step '{step.id}' depends on unknown step '{dep}'")

    # Check MCP server references
    referenced_servers = {s.server for s in workflow.steps if s.step_type.value == "mcp_call"}
    configured_servers = {s.name for s in workflow.servers}
    for server in referenced_servers:
        if server not in configured_servers:
            errors.append(f"Step references undefined server: '{server}'")

    # Warnings for best practices
    for step in workflow.steps:
        if step.retry.max_attempts > 1 and step.timeout.seconds < 10:
            warnings.append(f"Step '{step.id}' has retry enabled but short timeout (10s)")

    # Render
    if errors:
        console.print(f"[red]✗ Validation Failed ({len(errors)} error(s))[/red]")
        for err in errors:
            console.print(f"  [red]•[/red] {err}")
    else:
        console.print(f"[green]✓ Workflow is valid[/green]")

    if warnings and verbose:
        console.print(f"\n[yellow]Warnings ({len(warnings)}):[/yellow]")
        for w in warnings:
            console.print(f"  [yellow]•[/yellow] {w}")

    console.print(f"\n[dim]Workflow:[/dim] {workflow.name} v{workflow.version}")
    console.print(f"[dim]Steps:[/dim] {len(workflow.steps)}")
    console.print(f"[dim]Servers:[/dim] {len(workflow.servers)}")

    sys.exit(1 if errors else 0)


# ------------------------------------------------------------------
# init command
# ------------------------------------------------------------------

@main.command()
@click.argument("output_dir", type=click.Path(), default=".")
def init(output_dir: str) -> None:
    """Initialize a new workflow project with example files."""
    import shutil

    output_dir = os.path.abspath(output_dir)
    os.makedirs(output_dir, exist_ok=True)

    example_workflow = """# mcp-flow workflow definition
name: hello-world
version: "1.0"
description: Your first mcp-flow workflow

# Global variables
variables:
  greeting: "Hello"
  target: "World"

# MCP servers (stdio transport example)
servers:
  - name: filesystem
    command: npx
    args:
      - "-y"
      - "@modelcontextprotocol/server-filesystem"
      - /tmp

# Workflow steps
steps:
  - id: greet
    name: Generate greeting message
    type: transform
    transform: "ctx['greeting'] + ', ' + ctx['target'] + '!'"
    output: greeting_message

  - id: log
    name: Log the result
    type: mcp_call
    server: filesystem
    tool: write_file
    arguments:
      path: "/tmp/hello_mcp_flow.txt"
      content: "{{greeting_message}}"
    depends_on:
      - greet

  - id: conditional_greet
    name: Conditional uppercase
    type: transform
    transform: "ctx['greeting_message'].upper()"
    output: loud_greeting
    skip_if: "ctx.get('quiet_mode', False)"
"""

    example_config = """# Global retry configuration
retry:
  max_attempts: 3
  initial_delay: 1.0
  max_delay: 30.0
  exponential_base: 2.0

# Global timeout
timeout:
  seconds: 30.0
"""

    files = {
        "workflow.yaml": example_workflow,
        "config.yaml": example_config,
        "README.md": """# My mcp-flow Workflow

Generated by mcp-flow v1.0.0
""",
    }

    for filename, content in files.items():
        path = os.path.join(output_dir, filename)
        if os.path.exists(path):
            console.print(f"[yellow]Skipping existing:[/yellow] {filename}")
            continue
        with open(path, "w", encoding="utf-8") as f:
            f.write(content)
        console.print(f"[green]Created:[/green] {filename}")

    console.print(f"\n[cyan]✓ Project initialized in {output_dir}[/cyan]")
    console.print("Run: mcp-flow run workflow.yaml")


# ------------------------------------------------------------------
# info command
# ------------------------------------------------------------------

@main.command()
def info() -> None:
    """Show mcp-flow version and environment info."""
    import platform
    import sys

    try:
        import yaml
        yaml_version = yaml.__version__
    except Exception:
        yaml_version = "N/A"

    info_data = [
        ("mcp-flow version", __version__),
        ("Python", sys.version.split()[0]),
        ("Platform", platform.platform()),
        ("PyYAML", yaml_version),
        ("Location", __file__),
    ]

    table = Table(title="Environment Info", show_header=False)
    table.add_column("Key", style="cyan")
    table.add_column("Value", style="white")

    for k, v in info_data:
        table.add_row(k, str(v))

    console.print(table)


if __name__ == "__main__":
    main()
