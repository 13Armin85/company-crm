"""One-way, field-level merge. The destination wins simultaneous edits."""


def merge_row(previous, source, target):
    if target is None:
        return source, []
    if previous is None:
        return target, [key for key in source if source[key] != target.get(key)]
    merged, conflicts = dict(target), []
    for key, value in source.items():
        if previous.get(key) == value or target.get(key) == value:
            continue
        if target.get(key) == previous.get(key):
            merged[key] = value
        elif (
            isinstance(value, dict)
            and isinstance(previous.get(key), dict)
            and isinstance(target.get(key), dict)
        ):
            merged[key], nested = merge_row(previous[key], value, target[key])
            conflicts.extend(key + "." + name for name in nested)
        else:
            conflicts.append(key)
    for key in previous.keys() - source.keys():
        if target.get(key) == previous[key]:
            merged.pop(key, None)
        elif key in target:
            conflicts.append(key)
    return merged, conflicts
