"""PostgreSQL expressions used by the schema query compiler; no access or record policy."""
from django.db import models
from django.db.models.functions import Cast


class ToJSON(models.Func):
    function = "to_jsonb"
    output_field = models.JSONField()


class TypedNumeric(Cast):
    """PostgreSQL numeric without a lossy scale/precision cast on stored decimals."""

    def as_postgresql(self, compiler, connection, **extra_context):
        sql, params = compiler.compile(self.source_expressions[0])
        return f"({sql})::numeric", params


class JSONContains(models.Func):
    template = "(%(expressions)s)"
    arg_joiner = " @> "
    output_field = models.BooleanField()


class RelationMatch(models.Func):
    output_field = models.BooleanField()

    def __init__(self, identifier, parent, multiple=False):
        self.multiple = multiple
        super().__init__(identifier, parent)

    def as_sql(self, compiler, connection, **extra_context):
        target, tp = compiler.compile(self.source_expressions[0])
        parent, pp = compiler.compile(self.source_expressions[1])
        if self.multiple:
            return (
                f"({target} = ANY(ARRAY(SELECT x::uuid FROM jsonb_array_elements_text("
                f"CASE WHEN jsonb_typeof({parent}) = 'array' THEN {parent} ELSE '[]'::jsonb END) x)))",
                [*tp, *pp, *pp],
            )
        return f"({target} = (({parent}) #>> '{{}}')::uuid)", [*tp, *pp]


class CompleteRecipientDisplay(models.Func):
    """Keep legacy single-value table responses compatible, without losing extra recipients."""
    output_field = models.JSONField()

    def as_sql(self, compiler, connection, **extra_context):
        expression, params = compiler.compile(self.source_expressions[0])
        return (f"CASE WHEN jsonb_array_length({expression}) > 1 THEN {expression} ELSE ({expression} -> 0) END",
                [*params, *params, *params])


class DateDays(models.Func):
    output_field = models.DecimalField(max_digits=38, decimal_places=12)

    def as_sql(self, compiler, connection, **extra_context):
        a, ap = compiler.compile(self.source_expressions[0])
        b, bp = compiler.compile(self.source_expressions[1])
        return f"(({a})::date - ({b})::date)", [*ap, *bp]


class ISODate(models.Func):
    """Immutable ISO date conversion, suitable for PostgreSQL expression indexes."""

    output_field = models.DateField()

    def as_sql(self, compiler, connection, **extra_context):
        sql, params = compiler.compile(self.source_expressions[0])
        return (
            f"make_date(substring({sql},1,4)::integer, substring({sql},6,2)::integer, substring({sql},9,2)::integer)",
            [*params, *params, *params],
        )


