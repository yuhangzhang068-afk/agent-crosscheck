"""A very small JSON Schema subset validator (standard library only).

It supports exactly the keywords the two files in ``schemas/`` use:
``$ref`` (local pointer), ``type`` (string or list), ``const``, ``enum``,
``required``, ``properties``, ``additionalProperties`` (boolean), ``items``,
``pattern``, ``minLength``, ``minimum``, ``maximum``, ``allOf`` and
``if`` / ``then`` / ``else``. Unknown keywords are ignored, so this guards the
fields the schemas declare; it is not a general JSON Schema implementation.
"""

import re


def _type_ok(value, expected):
    """True when ``value`` has the JSON Schema type ``expected``."""
    if expected == "object":
        return isinstance(value, dict)
    if expected == "array":
        return isinstance(value, list)
    if expected == "string":
        return isinstance(value, str)
    if expected == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if expected == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if expected == "boolean":
        return isinstance(value, bool)
    if expected == "null":
        return value is None
    raise ValueError(f"unsupported type {expected!r}")


def _resolve(root, ref):
    """Follow a local JSON pointer such as ``#/$defs/claim``."""
    if not ref.startswith("#/"):
        raise ValueError(f"unsupported $ref: {ref!r}")
    node = root
    for part in ref[2:].split("/"):
        node = node[part]
    return node


def validate(instance, schema, root=None, path="$"):
    """Return a list of error strings; empty means the instance is valid."""
    if root is None:
        root = schema
    errors = []
    if "$ref" in schema:
        return validate(instance, _resolve(root, schema["$ref"]), root, path)

    if "type" in schema:
        types = schema["type"] if isinstance(schema["type"], list) else [schema["type"]]
        if not any(_type_ok(instance, name) for name in types):
            errors.append(f"{path}: expected type {'/'.join(types)}, got {type(instance).__name__}")
            return errors
    if "const" in schema and instance != schema["const"]:
        errors.append(f"{path}: expected {schema['const']!r}, got {instance!r}")
    if "enum" in schema and instance not in schema["enum"]:
        errors.append(f"{path}: {instance!r} is not one of {schema['enum']}")

    if isinstance(instance, str):
        if "pattern" in schema and not re.search(schema["pattern"], instance):
            errors.append(f"{path}: {instance!r} does not match {schema['pattern']!r}")
        if "minLength" in schema and len(instance) < schema["minLength"]:
            errors.append(f"{path}: shorter than minLength {schema['minLength']}")
    if isinstance(instance, (int, float)) and not isinstance(instance, bool):
        if "minimum" in schema and instance < schema["minimum"]:
            errors.append(f"{path}: {instance} is below minimum {schema['minimum']}")
        if "maximum" in schema and instance > schema["maximum"]:
            errors.append(f"{path}: {instance} is above maximum {schema['maximum']}")

    if isinstance(instance, dict):
        for name in schema.get("required", []):
            if name not in instance:
                errors.append(f"{path}: missing required property {name!r}")
        properties = schema.get("properties", {})
        for name, value in instance.items():
            if name in properties:
                errors.extend(validate(value, properties[name], root, f"{path}.{name}"))
            elif schema.get("additionalProperties") is False:
                errors.append(f"{path}: unexpected property {name!r}")
    if isinstance(instance, list) and "items" in schema:
        for index, item in enumerate(instance):
            errors.extend(validate(item, schema["items"], root, f"{path}[{index}]"))

    for sub in schema.get("allOf", []):
        errors.extend(validate(instance, sub, root, path))
    if "if" in schema:
        branch = "then" if not validate(instance, schema["if"], root, path) else "else"
        if branch in schema:
            errors.extend(validate(instance, schema[branch], root, path))
    return errors
