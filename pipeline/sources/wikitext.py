"""
Minimal MediaWiki template parser.

Only what we need: find templates by name and read their named parameters,
correctly handling the nesting that appears in Liquipedia match data, where a
{{Match}} contains {{Map}} children and {{TeamOpponent}} values, and values may
themselves contain templates such as {{abbr/ICT}}.

A regex cannot do this. Brace counting can.
"""

from typing import Dict, Iterator, List, Optional, Tuple


def _split_top_level(body: str) -> List[str]:
    """Split a template body on pipes that are not inside a nested construct."""
    parts, depth_brace, depth_bracket, current = [], 0, 0, []
    i = 0
    while i < len(body):
        pair = body[i:i + 2]
        if pair == "{{":
            depth_brace += 1
            current.append(pair)
            i += 2
            continue
        if pair == "}}":
            depth_brace -= 1
            current.append(pair)
            i += 2
            continue
        if pair == "[[":
            depth_bracket += 1
            current.append(pair)
            i += 2
            continue
        if pair == "]]":
            depth_bracket -= 1
            current.append(pair)
            i += 2
            continue

        char = body[i]
        if char == "|" and depth_brace == 0 and depth_bracket == 0:
            parts.append("".join(current))
            current = []
        else:
            current.append(char)
        i += 1

    parts.append("".join(current))
    return parts


def _strip_comments(text: str) -> str:
    out, i = [], 0
    while i < len(text):
        if text.startswith("<!--", i):
            end = text.find("-->", i)
            i = len(text) if end == -1 else end + 3
            continue
        out.append(text[i])
        i += 1
    return "".join(out)


def find_templates(text: str, name: str) -> Iterator[Tuple[str, str]]:
    """
    Yield (full_text, body) for each top-level `{{name...}}` occurrence.

    Matching on the name is case-insensitive on the first character only, which
    is how MediaWiki treats template names.
    """
    needle = "{{" + name
    lowered = text.lower()
    target = needle.lower()

    i = 0
    while True:
        start = lowered.find(target, i)
        if start == -1:
            return

        after = start + len(needle)
        # Ensure this is the whole template name, not a prefix of a longer one.
        if after < len(text) and text[after] not in "|}\n \t":
            i = start + 2
            continue

        depth, j = 0, start
        while j < len(text):
            if text.startswith("{{", j):
                depth += 1
                j += 2
                continue
            if text.startswith("}}", j):
                depth -= 1
                j += 2
                if depth == 0:
                    break
                continue
            j += 1

        if depth != 0:
            return  # unbalanced; give up rather than emit garbage

        full = text[start:j]
        body = full[len(needle):-2]
        yield full, body
        i = j


def parse_params(body: str) -> Dict[str, str]:
    """
    Named parameters of a template body.

    Positional parameters are keyed "1", "2", ... as MediaWiki does, so
    {{TeamOpponent|ONIC}} yields {"1": "ONIC"}.
    """
    params: Dict[str, str] = {}
    positional = 0

    for part in _split_top_level(_strip_comments(body)):
        if not part.strip():
            continue
        if "=" in part:
            key, _, value = part.partition("=")
            key = key.strip()
            # A pipe-free '=' inside a URL would confuse us, so require the key
            # to look like a parameter name.
            if key and all(c.isalnum() or c in "_-/" for c in key):
                params[key] = value.strip()
                continue
        positional += 1
        params[str(positional)] = part.strip()

    return params


def get_template_param(body: str, key: str) -> Optional[str]:
    return parse_params(body).get(key)
