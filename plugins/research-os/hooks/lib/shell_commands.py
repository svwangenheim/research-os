"""
Read a Bash or PowerShell command line the way the shell splits it.

A regex over the raw text cannot tell `git reset --hard` from a commit message
that mentions it, nor `git push origin feature--force` from a real `--force`.
This module splits the text into simple commands first, so a guard looks only
at commands that would actually run.

The idea of tokenising, and the list of wrapper programs, are adapted from
`dirty-tree-guard.py` in Pedro H. C. Sant'Anna's claude-code-my-workflow
(MIT, (c) 2026 Pedro H. C. Sant'Anna). The scanner is our own: it also reads
PowerShell, comments that end at the line, and nested `$(...)`.

Not a complete shell parser. Aliases, scripts, functions and variables that
hold a command are not seen. It is a speed bump against accidents.
"""

from __future__ import annotations

import os
import re
from typing import Iterator, NamedTuple

MAX_NESTING = 5

# Words that can precede a program without changing which program runs.
SHELL_KEYWORDS = frozenset({"{", "}", "!", "if", "then", "elif", "else", "while", "until", "do"})
WRAPPERS = frozenset({
    "timeout", "time", "nice", "nohup", "stdbuf", "command", "builtin", "env", "xargs",
    "noglob", "sudo", "exec",
})
POSIX_SHELLS = frozenset({"bash", "sh", "zsh", "dash"})
POWERSHELLS = frozenset({"powershell", "pwsh"})
CD_COMMANDS = frozenset({"cd", "chdir", "pushd", "set-location", "sl", "push-location"})
GIT_VALUE_OPTIONS = frozenset({"-C", "-c", "--git-dir", "--work-tree", "--namespace"})

ASSIGNMENT = re.compile(r"[A-Za-z_]\w*\+?=.*", re.DOTALL)
DURATION = re.compile(r"[\d.]+[smhd]?")
HEREDOC = re.compile(r"(?<!<)<<(?!<)-?\s*(['\"]?)([A-Za-z_]\w*)\1")
POSIX_COMMAND_FLAG = re.compile(r"-[a-z]*c")
SUBSTITUTION = "$()"  # stands in for `$(...)`; the `$` marks the value as unknown


class GitCall(NamedTuple):
    subcommand: str
    args: tuple[str, ...]
    directory: str | None  # None when it cannot be read off the command


def strip_heredocs(text: str) -> str:
    """Drop heredoc bodies: they are data for a program, not commands."""
    lines = text.split("\n")
    kept: list[str] = []
    index = 0
    while index < len(lines):
        kept.append(lines[index])
        opener = HEREDOC.search(lines[index])
        index += 1
        if not opener:
            continue
        ends = (i for i in range(index, len(lines)) if lines[i].strip() == opener.group(2))
        end = next(ends, None)
        if end is not None:  # no terminator means it was not a heredoc after all
            index = end + 1
    return "\n".join(kept)


class _Scanner:
    """Splits one command line into simple commands, quotes removed."""

    def __init__(self, text: str, powershell: bool, depth: int = 0) -> None:
        self.text = text
        self.powershell = powershell
        self.depth = depth
        self.escape = "`" if powershell else "\\"
        self.breaks = ";&|()\n{}" if powershell else ";&|()\n"
        self.pos = 0
        self.commands: list[list[str]] = []
        self.words: list[str] = []
        self.word: str | None = None
        self.skip_next = False  # the next word is a redirection target

    def scan(self) -> list[list[str]]:
        while self.pos < len(self.text):
            self._step(self.text[self.pos])
        self._end_command()
        return self.commands

    def _step(self, char: str) -> None:
        if self._here_string() or self._substitution():
            return
        if char == self.escape:
            following = self.text[self.pos + 1:self.pos + 2]
            if following != "\n":
                self._add(following)
            self.pos += 2
        elif char in "'\"":
            self._quoted(char)
        elif char == "#" and self.word is None:
            end = self.text.find("\n", self.pos)
            self.pos = len(self.text) if end < 0 else end
        elif char in "<>":
            self._end_word()
            while self.text[self.pos:self.pos + 1] in ("<", ">", "&"):
                self.pos += 1
            self.skip_next = True
        elif char in self.breaks:
            self._end_command()
            self.pos += 1
        elif char.isspace():
            self._end_word()
            self.pos += 1
        else:
            self._add(char)
            self.pos += 1

    def _add(self, text: str) -> None:
        self.word = (self.word or "") + text

    def _end_word(self) -> None:
        if self.word is None:
            return
        if not self.skip_next:
            self.words.append(self.word)
        self.skip_next = False
        self.word = None

    def _end_command(self) -> None:
        self._end_word()
        self.skip_next = False
        if self.words:
            self.commands.append(self.words)
        self.words = []

    def _here_string(self) -> bool:
        """PowerShell `@'...'@` and `@"..."@`, usually a commit message."""
        opener = self.text[self.pos:self.pos + 3]
        if not self.powershell or opener not in ("@'\n", '@"\n'):
            return False
        end = self.text.find(f"\n{opener[1]}@", self.pos + 2)
        stop = len(self.text) if end < 0 else end
        self._add(self.text[self.pos + 3:stop])
        self.pos = stop + 3
        return True

    def _substitution(self) -> bool:
        """`$(...)`, and backticks in Bash: the contents run as commands."""
        if self.text.startswith("$(", self.pos):
            start, end = self.pos + 2, self._closing_paren(self.pos + 2)
        elif not self.powershell and self.text[self.pos] == "`":
            start = self.pos + 1
            found = self.text.find("`", start)
            end = len(self.text) if found < 0 else found
        else:
            return False
        if self.depth < MAX_NESTING:
            inner = _Scanner(self.text[start:end], self.powershell, self.depth + 1)
            self.commands.extend(inner.scan())
        self._add(SUBSTITUTION)
        self.pos = end + 1
        return True

    def _closing_paren(self, start: int) -> int:
        level, quote, index = 1, "", start
        while index < len(self.text):
            char = self.text[index]
            if char == self.escape and quote != "'":
                index += 1
            elif quote:
                quote = "" if char == quote else quote
            elif char in "'\"":
                quote = char
            elif char in "()":
                level += 1 if char == "(" else -1
                if level == 0:
                    return index
            index += 1
        return len(self.text)

    def _quoted(self, quote: str) -> None:
        self._add("")
        self.pos += 1
        while self.pos < len(self.text):
            char = self.text[self.pos]
            if char == quote:
                self.pos += 1
                is_doubled = self.powershell and self.text[self.pos:self.pos + 1] == quote
                if not is_doubled:
                    return
            elif quote == '"' and self._substitution():
                continue
            elif quote == '"' and char == self.escape:
                self.pos += 1
                char = self.text[self.pos:self.pos + 1]
            self._add(char)
            self.pos += 1


def program_name(word: str) -> str:
    name = re.split(r"[\\/]", word)[-1].lower()
    return name[:-4] if name.endswith(".exe") else name


def strip_prefixes(words: list[str]) -> list[str]:
    """Drop assignments, shell keywords and wrappers such as `env` or `timeout 5`."""
    index = 0
    while index < len(words):
        word = words[index]
        if ASSIGNMENT.fullmatch(word) or word in SHELL_KEYWORDS:
            index += 1
        elif program_name(word) in WRAPPERS:
            index += 1
            while index < len(words) and (
                words[index].startswith("-") or DURATION.fullmatch(words[index])
            ):
                index += 1
        else:
            break
    return words[index:]


def nested_script(words: list[str]) -> tuple[str, bool] | None:
    """(script, is PowerShell) for `bash -c '...'`, `pwsh -Command ...`, `eval ...`."""
    program, args = program_name(words[0]), words[1:]
    if program == "eval":
        return " ".join(args), False
    for index, arg in enumerate(args):
        rest = args[index + 1:]
        if program in POSIX_SHELLS and POSIX_COMMAND_FLAG.fullmatch(arg) and rest:
            return rest[0], False
        if program in POWERSHELLS and arg.lower() in ("-c", "-command") and rest:
            return " ".join(rest), True
        if program == "cmd" and arg.lower() == "/c" and rest:
            return " ".join(rest), True
    return None


def simple_commands(text: str, powershell: bool = False, depth: int = 0) -> Iterator[list[str]]:
    """Every simple command the line would run, program first."""
    normalised = text.replace("\r\n", "\n")
    source = normalised if powershell else strip_heredocs(normalised)
    for raw in _Scanner(source, powershell).scan():
        words = strip_prefixes(raw)
        if not words:
            continue
        nested = nested_script(words)
        if nested and depth < MAX_NESTING:
            yield from simple_commands(nested[0], nested[1], depth + 1)
        else:
            yield words


def resolve_directory(base: str | None, target: str) -> str | None:
    """`target` seen from `base`, or None when it depends on something unseen."""
    if base is None or target == "-" or any(char in target for char in "$*?"):
        return None
    drive = re.match(r"/([A-Za-z])(/|$)", target) if os.name == "nt" else None
    if drive:  # Git Bash writes C:\x as /c/x
        target = f"{drive.group(1)}:/{target[3:]}"
    return os.path.join(base, os.path.expanduser(target))


def parse_git(words: list[str], directory: str | None) -> GitCall | None:
    """The git subcommand behind any global options, or None."""
    index = 1
    while index < len(words) and words[index].startswith("-"):
        option = words[index]
        value = words[index + 1] if index + 1 < len(words) else ""
        if option == "-C":
            directory = resolve_directory(directory, value)
        elif option.startswith(("--git-dir", "--work-tree")):
            directory = None
        index += 2 if option in GIT_VALUE_OPTIONS else 1
    if index >= len(words):
        return None
    return GitCall(words[index], tuple(words[index + 1:]), directory)


def git_calls(text: str, cwd: str, powershell: bool = False) -> list[GitCall]:
    """Every git command in the line, with the directory each would run in."""
    directory: str | None = cwd
    calls: list[GitCall] = []
    for words in simple_commands(text, powershell):
        program = program_name(words[0])
        if program in CD_COMMANDS:
            targets = [word for word in words[1:] if not word.startswith("-") or word == "-"]
            directory = resolve_directory(directory, targets[0]) if targets else None
        elif program == "git":
            call = parse_git(words, directory)
            if call:
                calls.append(call)
    return calls
