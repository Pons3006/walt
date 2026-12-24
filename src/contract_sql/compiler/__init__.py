"""The compiler: the only package that knows every other part and wires them together."""

from .compiler import VERSION, CompileResult, Compiler
from .registry import Registry
