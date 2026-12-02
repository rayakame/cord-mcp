"""`msgspec`-powered callable signature compiler, JSON Schema generator, and argument validator."""

from __future__ import annotations

import inspect
import re
import typing
from collections.abc import Callable, Mapping
from typing import Any

import msgspec

from cord_mcp.mcp.protocol.types import PromptArgument

__all__ = ["CompiledSignature", "compile_signature"]

_NON_IDENT_RE = re.compile(r"\W+")


class CompiledSignature:
    """Slotted compiled representation of a tool, resource template, or prompt callable signature."""

    __slots__ = ("input_schema", "param_names", "param_struct", "prompt_arguments")

    def __init__(
        self,
        *,
        param_names: tuple[str, ...],
        param_struct: type[msgspec.Struct],
        input_schema: dict[str, Any],
        prompt_arguments: tuple[PromptArgument, ...],
    ) -> None:
        self.param_names = param_names
        self.param_struct = param_struct
        self.input_schema = input_schema
        self.prompt_arguments = prompt_arguments

    def bind_arguments(self, arguments: Any) -> dict[str, Any]:
        """Validate and coerce `arguments` in C via `msgspec.convert(..., strict=False)`."""
        if arguments is None:
            raw: Mapping[str, Any] = {}
        elif isinstance(arguments, Mapping):
            raw = typing.cast("Mapping[str, Any]", arguments)
        else:
            msg = f"Expected JSON object for arguments, got {type(arguments).__name__}"
            raise msgspec.ValidationError(msg)

        parsed = msgspec.convert(raw, type=self.param_struct, strict=False)
        return {name: getattr(parsed, name) for name in self.param_names}


def compile_signature(fn: Callable[..., Any], *, name: str | None = None) -> CompiledSignature:
    """Compile a Python callable's signature and type hints into a `CompiledSignature`."""
    target = inspect.unwrap(fn)
    sig = inspect.signature(target)
    hints = typing.get_type_hints(target)

    raw_name = name or getattr(target, "__name__", "callable")
    safe_name = _NON_IDENT_RE.sub("_", raw_name).strip("_") or "callable"
    struct_name = f"{safe_name}_Params"

    fields: list[tuple[str, Any] | tuple[str, Any, Any]] = []
    param_names: list[str] = []
    prompt_args: list[PromptArgument] = []

    for param_name, param in sig.parameters.items():
        if param.kind in (inspect.Parameter.VAR_POSITIONAL, inspect.Parameter.VAR_KEYWORD):
            continue
        param_type = hints.get(param_name, Any)
        param_names.append(param_name)
        if param.default is inspect.Parameter.empty:
            fields.append((param_name, param_type))
            prompt_args.append(PromptArgument(name=param_name, required=True))
        else:
            fields.append((param_name, param_type, param.default))
            prompt_args.append(PromptArgument(name=param_name, required=False))

    param_struct = msgspec.defstruct(
        struct_name,
        fields,
        kw_only=True,
        forbid_unknown_fields=False,
    )

    (raw_schema,), defs = msgspec.json.schema_components((param_struct,))
    remaining_defs: dict[str, Any] = dict(defs)
    if "$ref" in raw_schema:
        ref_key = str(raw_schema["$ref"]).removeprefix("#/$defs/")
        root_schema: dict[str, Any] = dict(remaining_defs.pop(ref_key))
    else:
        root_schema = dict(raw_schema)

    root_schema.pop("title", None)
    root_schema.setdefault("type", "object")
    root_schema.setdefault("properties", {})
    if not root_schema.get("required"):
        root_schema.pop("required", None)
    if remaining_defs:
        root_schema["$defs"] = remaining_defs

    return CompiledSignature(
        param_names=tuple(param_names),
        param_struct=param_struct,
        input_schema=root_schema,
        prompt_arguments=tuple(prompt_args),
    )
