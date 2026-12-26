"""The answer of a tool that holds its model to no form: takes the JSON out of its last words, on stdin, and checks it.

    answer.py <schema>      prints the answer; or ends with 1 and prints what is wrong and the words themselves, if there are any"""

import json
import sys
from pathlib import Path

TYPES = {"object": dict, "array": list, "string": str, "integer": int}


def wrong(value, schema, place="the answer"):
    """What does not fit the schema, each with its place. A key that the schema does not know is taken out."""
    if type(value) is not TYPES[schema["type"]]:
        return [f"{place} is not of the type {schema['type']}"]
    if value not in schema.get("enum", [value]):
        return [f"{place} is {value!r}, and not one of {', '.join(schema['enum'])}"]
    if schema["type"] == "array":
        return [line for n, item in enumerate(value) for line in wrong(item, schema["items"], f"{place}[{n}]")]
    if schema["type"] == "object":
        for key in {*value} - {*schema["properties"]}:
            del value[key]
        return [f"{place}.{key} is missing" for key in schema["required"] if key not in value] + [
            line for key in value for line in wrong(value[key], schema["properties"][key], f"{place}.{key}")]
    return []


def found(text):
    """The longest JSON object in a text, or None: a model likes to wrap it in sentences, which may hold a `{}` too."""
    longest, value, end = 0, None, 0
    for start in (i for i, letter in enumerate(text) if letter == "{"):
        if start < end:
            continue
        try:
            one, end = json.JSONDecoder(strict=False).raw_decode(text, start)
        except ValueError:
            continue
        if end - start > longest:
            longest, value = end - start, one
    return value


if __name__ == "__main__":
    schema, text = json.loads(Path(sys.argv[1]).read_text()), sys.stdin.read()
    answer = found(text)
    mistakes = ["There is no JSON object in it."] if answer is None else wrong(answer, schema)
    if not mistakes:
        sys.exit(print(json.dumps(answer)))
    if text.strip():
        print("What is wrong:", *mistakes, "", "The answer:", text, sep="\n")
    sys.exit(1)
