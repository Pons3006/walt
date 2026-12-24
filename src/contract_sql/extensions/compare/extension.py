"""Extension: `compare`, two or more periods side by side, with delta and percent change.

Lowering: each measure becomes one conditional measure per period, the scan is limited
to those periods, and delta and pct_change compare the primary period with the base
period row by row, from each row's own values. A totals row therefore gets
260 / 450 = 57.8%, never a sum of percentages. Output column names come from the
value_column, delta_column and pct_change_column options.
"""

from dataclasses import dataclass, replace

from ...core.diagnostics import InvalidContract
from ...core.plan_language import Arith, AsText, Cmp, Col, Lit, NullIfZero, Ref, conjoin
from ..base import Extension

OUTPUTS = ("values", "delta", "pct_change")


@dataclass(frozen=True)
class CompareSpec:
    dimension: object
    periods: tuple
    primary: str
    base: str
    outputs: tuple


class Compare(Extension):
    def check_options(self):
        outputs = self.options["outputs"]
        if not outputs or any(o not in OUTPUTS for o in outputs) or len(set(outputs)) != len(outputs):
            raise ValueError(f"outputs must be distinct names from {list(OUTPUTS)}")
        for name, placeholders in (("value_column", ("metric", "period")), ("delta_column", ("metric",)),
                                   ("pct_change_column", ("metric",))):
            template = self.options[name]
            try:
                template.format(metric="m", period="p")
            except (KeyError, IndexError, ValueError, AttributeError):
                raise ValueError(f"{name} may use only {{metric}} and {{period}}") from None
            for p in placeholders:
                if "{" + p + "}" not in template:
                    raise ValueError(f"{name} must contain {{{p}}}")

    def read(self, raw, path):
        if raw is None:
            return None
        # The model declares no column types and periods arrive as strings, so compare as text.
        periods = tuple(str(p) for p in raw["periods"])
        if len(set(periods)) != len(periods):
            raise InvalidContract("periods must differ", f"{path}.periods")
        choices = " or ".join(f"'{p}'" for p in periods)
        primary = str(raw["primary"])
        if primary not in periods:
            raise InvalidContract(f"primary '{primary}' is not one of the periods", f"{path}.primary", f"use {choices}")
        if "base" in raw:
            base = str(raw["base"])
            if base not in periods or base == primary:
                raise InvalidContract(f"base '{base}' must be another of the periods", f"{path}.base",
                                      f"use {choices}, other than the primary")
        elif len(periods) == 2:
            base = periods[1] if primary == periods[0] else periods[0]
        else:
            raise InvalidContract("with more than two periods, name the base period", f"{path}.base",
                                  f"use {choices}, other than the primary")
        outputs = tuple(raw.get("outputs", self.options["outputs"]))
        return CompareSpec(raw["dimension"], periods, primary, base, outputs)

    def resolve(self, spec, catalog, path):
        if spec is None:
            return None
        return replace(spec, dimension=catalog.dimension(spec.dimension, f"{path}.dimension"))

    def check(self, query):
        spec = query.specs[self.key]
        if spec and any(dim == spec.dimension for dim, _ in query.specs.get("group_by", ())):
            raise InvalidContract(f"'{spec.dimension.name}' is both compared and grouped", f"{self.key}.dimension",
                                  "remove it from group_by")

    def lower(self, spec, query, builder):
        if spec is None:
            return
        o = self.options
        dim = spec.dimension
        period = AsText(Col(dim.table, dim.column))
        builder.where.append((Cmp("in", period, tuple(Lit(p) for p in spec.periods)), self.key))

        def value(metric, p):
            return o["value_column"].format(metric=metric, period=p)

        compared = {m.alias for m, _ in builder.measures}
        builder.measures = [
            (replace(m, alias=value(m.alias, p), when=conjoin(m.when, Cmp("=", period, (Lit(p),)))), path)
            for m, path in builder.measures for p in spec.periods
        ]
        columns = []
        for alias, expr, path in builder.columns:
            if alias not in compared:
                columns.append((alias, expr, path))
                continue
            current, base = Ref(value(alias, spec.primary)), Ref(value(alias, spec.base))
            delta = Arith("-", current, base)
            for output in spec.outputs:
                if output == "values":
                    columns += [(value(alias, p), Ref(value(alias, p)), path) for p in spec.periods]
                elif output == "delta":
                    columns.append((o["delta_column"].format(metric=alias), delta, path))
                else:
                    pct = Arith("/", Arith("*", Lit(100.0), delta), NullIfZero(base))
                    columns.append((o["pct_change_column"].format(metric=alias), pct, path))
        builder.columns = columns


EXTENSION = Compare
