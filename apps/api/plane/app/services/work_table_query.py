"""Remove redundant work-table deduplication only when joins preserve row identity."""


def unique_work_rows(rows):
    query = rows.query
    if not query.distinct or query.distinct_fields or query.group_by or query.combinator or query.is_sliced:
        return rows
    # Forward FK/one-to-one joins cannot multiply an issue. Reverse collections
    # can; keep their DISTINCT. EXISTS/IN predicates stay intact in either case.
    for alias, join in query.alias_map.items():
        relation = getattr(join, "join_field", None)
        if query.alias_refcount.get(alias, 0) and (
            getattr(relation, "one_to_many", False) or getattr(relation, "many_to_many", False)
        ):
            return rows
    result = rows.all()
    result.query.distinct = False
    return result
