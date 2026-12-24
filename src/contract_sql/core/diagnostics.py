"""Diagnostics: every refusal carries a stable code, the place on the form, and a suggested fix."""

import difflib


class ContractError(Exception):
    """A refusal of user input. Catch this to handle every refusal the compiler makes."""

    code = "CONTRACT_ERROR"

    def __init__(self, message, path=None, hint=None):
        self.message = message
        self.path = path
        self.hint = hint
        text = f"[{self.code}]"
        if path:
            text += f" at {path}"
        text += f": {message}"
        if hint:
            text += f". Hint: {hint}"
        super().__init__(text)


class InvalidModel(ContractError):
    code = "MODEL_INVALID"


class InvalidContract(ContractError):
    code = "CONTRACT_INVALID"


class UnknownMetric(ContractError):
    code = "METRIC_UNKNOWN"


class UnknownDimension(ContractError):
    code = "DIMENSION_UNKNOWN"


class UnsupportedFeature(ContractError):
    code = "FEATURE_UNSUPPORTED"


class NoJoinPath(ContractError):
    code = "JOIN_NO_PATH"


class AmbiguousJoin(ContractError):
    code = "JOIN_AMBIGUOUS"


class UnknownDialect(ContractError):
    code = "DIALECT_UNKNOWN"


class DialectUnsupported(UnsupportedFeature):
    """The question is valid, but the chosen dialect cannot express it: no strategy fits,
    a function has no spelling there, or a name is too long for it."""

    code = "DIALECT_UNSUPPORTED"


class CompilerBug(Exception):
    """Not a refusal of input: the compiler built something it must not emit."""


class PlanInvalid(CompilerBug):
    """The verify step found a plan that breaks a type or grain rule."""


class ExtensionConflict(CompilerBug):
    """Extensions or steps that cannot be wired together. Raised at start-up, never per request."""


def suggest(name, known):
    """A hint for an unknown name: the closest known name, or the full list."""
    known = list(known)
    close = difflib.get_close_matches(str(name), known, n=1)
    if close:
        return f"did you mean '{close[0]}'?"
    return f"known: {', '.join(known)}" if known else None


# Every refusal code. Manifests may list only these.
ERROR_CODES = tuple(c.code for c in (InvalidModel, InvalidContract, UnknownMetric, UnknownDimension,
                                     UnsupportedFeature, NoJoinPath, AmbiguousJoin, UnknownDialect, DialectUnsupported))
