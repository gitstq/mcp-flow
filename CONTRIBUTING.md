# Contributing to mcp-flow

Thank you for your interest in contributing to mcp-flow! This document provides guidelines and instructions for contributing.

## Development Setup

### Prerequisites

- Python 3.9 or higher
- pip or pip3

### Setup

```bash
# Clone the repository
git clone https://github.com/gitstq/mcp-flow.git
cd mcp-flow

# Install in development mode with all dependencies
pip install -e ".[dev]"

# Run tests
python -m pytest tests/ -v
```

## Code Style

- Follow PEP 8 with 88-character line length (Black default)
- Use type hints for all public APIs
- Write docstrings for all modules, classes, and public methods
- Keep functions focused and small

```bash
# Format code
black src/ tests/

# Lint code
ruff check src/ tests/

# Type check
mypy src/
```

## Testing

- All new features must include tests
- All tests must pass before submitting a PR
- Aim for meaningful test coverage of new code

```bash
# Run all tests
python -m pytest tests/ -v

# Run with coverage
python -m pytest tests/ --cov=mcp_flow --cov-report=html
```

## Commit Messages

Follow the Angular Commit Message Convention:

```
feat: add support for parallel step execution
fix: resolve duplicate step execution bug
docs: update README with new examples
test: add tests for expression evaluation
refactor: simplify dependency resolution logic
```

Types: `feat`, `fix`, `docs`, `style`, `refactor`, `test`, `chore`

## Pull Request Process

1. Fork the repository
2. Create a feature branch (`git checkout -b feature/my-feature`)
3. Make your changes and add tests
4. Ensure all tests pass
5. Commit with a clear message
6. Push to your fork and submit a PR

## Reporting Issues

Please report bugs and feature requests via GitHub Issues. Include:
- Python version
- mcp-flow version
- Steps to reproduce
- Expected vs actual behavior
- Minimal reproduction case if possible

## License

By contributing, you agree that your contributions will be licensed under the MIT License.
