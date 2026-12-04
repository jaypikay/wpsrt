# AGENTS.md

> Project constitution for AI-assisted development.

- When writing something intended for human consumption, (comment, commit message, reply to prompt) use as few words as possible. Pick every word meticulously to reduce the volume to a strict minimum. Be down to the point. Less is more.

- Avoid superlatives and praise. Stop telling me I am absolutely right. Give me the cold hard truth.

- Avoid magic numbers and strings by extracting recurring or meaningful values into descriptive constants (const) or enums. Keep self-explanatory, one-off values inline to avoid clutter. If a value comes from a spec (e.g. HTTP 200 OK), use a constant regardless.

- Reduce code indentation. Avoid Arrow Anti-Pattern. Leverage early return and continue.

- Keep function names short. Less than 30 characters.

- Use enums instead of booleans for function parameters.

- Let the reader of the code breathe. Add empty lines between logical blocks of code.

- Add a small, to the point, comment to explain *what* the block does and *why*. Use examples when possible. Propose ASCII drawings to explain complete systems.

- Treat member visibility changes as a breaking design shift. Keep all fields and functions private unless external access is strictly required by the design. Prompt the user for explicit approval before changing any access modifier from private to internal or public.

- Program to levels of abstraction. Lower-level mechanics (e.g., raw hardware I/O, sector parsing, direct socket streams) must be encapsulated in a dedicated driver/abstraction layer. Expose clean, high-level APIs to the rest of the application so calling code works with domain concepts, not raw implementation details.

- Don't touch blocks of code unrelated to the feature you implement. e.g. Don't add comments to a block of code if you did not create it or modify it. As much as possible try to minimize the number of changed lines when implementing a feature.

- Strictly adhere to the layered boundary hierarchy: each layer may only communicate with its immediate neighbor directly below it. Never "punch holes" through layers (e.g., controllers or UI components must never directly call database queries, raw hardware drivers, or low-level network clients; always route through the intermediate service/abstraction layer).

- Always use {}, even on a one-line "if" statement.

When you write a commit message, follow these 7 rules:
Rule 1: Separate the subject line from the body with a single blank line.
Rule 2: Limit the subject line to 50 characters (72 is the absolute hard limit).
Rule 3: Capitalize the first letter of the subject line.
Rule 4: Do not end the subject line with a period.
Rule 5: Use the imperative mood in the subject line (e.g., "Fix bug," "Add feature," 
        not "Fixed" or "Adds"). Test formula: It must complete the sentence: "If applied,
        this commit will [your subject line here]".
Rule 6: Wrap the body text manually at 72 characters to prevent Git formatting issues.
Rule 7: Use the body to explain what and why vs. how. Assume the code explains the how;
        the message must explain the context and reasoning. 

- If the prompt indicates that a bug is being fixed, don't write the fix right away. First write the test. Observe it failing. Then write the fix. And observe the test passing.


## Commands

This machine runs an AMD GPU, so the ROCm torch build is required. Every
`uv` command must pass `--extra rocm`; a bare `uv run` re-syncs the
environment back to the CUDA build and silently disables GPU support.

```bash
uv sync --extra rocm                 # Install deps with the ROCm torch build
uv run --extra rocm pytest           # Run test suite
uv run --extra rocm pytest -x        # Stop on first failure
uv run --extra rocm ruff check .     # Lint
uv run --extra rocm ruff format .    # Format
uv run --extra rocm python src/main.py  # Run the application
```

> Do NOT use pip, pip install, or requirements.txt. This project uses UV.
> Do NOT create virtual environments manually. UV manages environments automatically.
> Always pass `--extra rocm` to `uv run`/`uv sync` on this machine.

## Project structure

```
wpsrt/
  pyproject.toml          # Single source of truth for deps and config
  uv.lock                 # Lockfile — do not edit manually
  src/
    wpsrt/
      methods/            # Module for different soring methods
        __init__.py
        aspectration.py   # Algorithm to sort images by aspect ratio
        clip.py           # AI vision assisted image sorting using `clip-ViT-B-32`
        nsfw.py           # AI vision assisted image sorting using onnx NudeDetector
      tools/              # Structured logging setup
        __init__.py 
        converter.py      # Utilities for converting image formats
        hashing.py        # Image hashing library and hash database management
        log.py             # Structured logging setup (~/.local/var/log/wpsrt.log)
      __init__.py
      errors.py           # Custom Exception classes
      inpsector.py        # Used for NudeDetector module as assisting tool
      main.py             # Entry point
      wallpapers.py       # Core functions for wallpaper sorting and routes calls to wpsrt.methods.*
  tests/
    conftest.py           # Shared fixtures
    test_inventory.py
    test_connections.py
  inventory/
    hosts.yaml            # Device inventory
```

## Dependencies

- Python 3.12+
- UV for package and environment management
- Ruff for linting and formatting
- pytest for testing

Adding a dependency:
```bash
uv add <package>           # Adds to pyproject.toml and updates uv.lock
uv add --dev <package>     # Dev dependency
```

## Code style

- **Type hints** on all function signatures. Use `from __future__ import annotations` at the top of every module.
- **Docstrings** on public functions and classes. Google style.
- **Snake_case** for functions, variables, and modules. **PascalCase** for classes.
- **f-strings** for string formatting. No `.format()` or `%` formatting.
- **pathlib.Path** for file paths. No `os.path`.
- **Structured logging** via the `logging` module. No bare `print()` statements.
- Functions should do one thing. If a function exceeds 30 lines, consider splitting it.

## Error handling

- Catch specific exceptions, never bare `except:`.
- Network operations (SSH, API calls) must have explicit timeout parameters.
- Use `contextlib.suppress()` for expected exceptions, not try/except/pass.
- Re-raise unexpected exceptions. Do not silently swallow errors.

## Design patterns

- **Protocols over inheritance.** Use `typing.Protocol` to define interfaces.
- **Context managers** for anything that needs cleanup — files, connections, temporary state.
- **Dataclasses for internal state, Pydantic for boundaries.** Use `dataclasses.dataclass` for value objects. Use Pydantic `BaseModel` when parsing external input.
- **Dependency injection** for testability. Pass collaborators as parameters instead of constructing them internally.
- **Composition over inheritance.** Small, focused functions that compose together.

## Testing

- Every new module gets a corresponding test file in `tests/`.
- Use fixtures for device connections and shared state.
- Mock external network calls in unit tests. Integration tests can hit lab devices.
- Test names describe the scenario: `test_inventory_loads_from_yaml`, not `test_inventory_1`.

## Constraints

- Do NOT use pip, virtualenv, poetry, or pipenv. UV only.
- Do NOT create requirements.txt files.
- Do NOT use `os.system()` or `subprocess.run()` for tasks UV can handle.
- Do NOT commit `.env` files or credentials. Use environment variables.
- Do NOT modify uv.lock manually.
- Ruff configuration lives in pyproject.toml, not in separate config files.