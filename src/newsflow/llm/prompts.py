"""Prompt files: read, hashed, rendered.

A prompt file is a leading `<!-- ... -->` comment for humans, then the system
message, then a line `---`, then the user message. Both messages may hold
`$placeholders` (string.Template). The hash covers the whole file, comment included:
a prompt is versioned as the file a reviewer opens, not as the bytes after some
preprocessing.

`$`-placeholders rather than `{}` because every prompt here asks for JSON, and JSON is
made of braces.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from string import Template

from newsflow.llm.settings import resolve, sha256_file

_COMMENT = re.compile(r"\A\s*<!--.*?-->\s*", re.DOTALL)
_SEPARATOR = re.compile(r"^---\s*$", re.MULTILINE)


@dataclass(frozen=True)
class Prompt:
    path: str
    sha256: str
    system: Template
    user: Template

    def placeholders(self) -> set[str]:
        return {
            match.group("named") or match.group("braced")
            for template in (self.system, self.user)
            for match in Template.pattern.finditer(template.template)
            if match.group("named") or match.group("braced")
        }

    def render(self, **values: str) -> list[dict[str, str]]:
        # substitute(), not safe_substitute(): a placeholder the code forgot to fill
        # is a bug, and it should fail here rather than reach the model as "$context".
        return [
            {"role": "system", "content": self.system.substitute(**values)},
            {"role": "user", "content": self.user.substitute(**values)},
        ]


def load(relative: str) -> Prompt:
    path: Path = resolve(relative)
    body = _COMMENT.sub("", path.read_text(encoding="utf-8"), count=1)
    parts = _SEPARATOR.split(body, maxsplit=1)
    if len(parts) != 2:
        raise ValueError(f"{relative}: expected a system part, a line '---', and a user part")
    system, user = (part.strip() for part in parts)
    return Prompt(
        path=relative, sha256=sha256_file(path), system=Template(system), user=Template(user)
    )
