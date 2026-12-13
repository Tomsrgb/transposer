"""Conversion diagnostics with stable codes for the web interface."""
from dataclasses import dataclass, field
from typing import Union


@dataclass(frozen=True)
class Diagnostic:
    code: str
    message: str
    values: dict[str, Union[str, int, None]] = field(default_factory=dict)
