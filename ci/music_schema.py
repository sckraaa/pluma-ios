"""Pluma's own constructors and methods in the clients' schema (tasks 142 and
143 of the server repository, ADR 0077 section 6).

music/schema/pluma_own.tl is the server's file, tools/tllayergen/schema/
pluma_own.tl, byte for byte. Its lines go into swift_scheme.tl of TelegramApi,
of which upstream's generator, SwiftTL, writes the Api files. An id is the
CRC32 of its line, as TL defines it; the check here is the server's
(tools/tllayergen/own.go).

The same file is in pluma-ios, whose core patch writes the scheme, and in
pluma-macos, which checks that the core it was given has the section and takes
the version of the capability from it. Standard library only.
"""

import pathlib
import re
import zlib

ROOT = pathlib.Path(__file__).resolve().parent.parent
OWN = ROOT / "music" / "schema" / "pluma_own.tl"
FUNCTIONS = "---functions---"
# The one section there is, and the param of initConnection that declares it.
CAPABILITY = "music"
PARAM = "pluma_music"

_CAPABILITY = re.compile(r"// capability: ([a-z_]+) ([1-9][0-9]*)")
_LINE = re.compile(r"([A-Za-z][A-Za-z0-9_.]*)#([0-9a-f]{8}) (?:.+ )?= [A-Za-z][A-Za-z0-9_.<>]*;")
_SCHEME_ID = re.compile(r"^([A-Za-z][A-Za-z0-9_.]*)#([0-9a-f]{1,8})\b", re.MULTILINE)


class SchemaError(Exception):
    pass


def canonical(line):
    """The text an id is the CRC32 of: the line without its id and semicolon,
    bytes as string, no angle brackets or braces, no flags that are only a
    bit (tools/tllayergen/own.go, canonical)."""
    text = re.sub(r"^([A-Za-z0-9_.]+)#[0-9a-f]+", r"\1", line.strip().removesuffix(";").strip())
    text = re.sub(r"([:?])bytes(?= )", r"\1string", text)
    text = text.replace("<", " ").replace(">", " ").replace("{", "").replace("}", "")
    text = re.sub(r" [A-Za-z0-9_]+:flags[0-9]*\.[0-9]+\?true(?= )", "", text)
    return re.sub(r" +", " ", text).strip()


def line_id(line):
    return zlib.crc32(canonical(line).encode("utf-8"))


def own(text=None):
    """(version of the capability, constructor lines, method lines) of
    pluma_own.tl; every line under the header of the capability, with the id
    TL gives it."""
    if text is None:
        try:
            text = OWN.read_text(encoding="utf-8")
        except OSError as e:
            raise SchemaError(f"music/schema/pluma_own.tl: {e}") from None
    version, constructors, functions, names, ids = None, [], None, set(), set()
    for n, raw in enumerate(text.splitlines(), 1):
        where, line = f"pluma_own.tl:{n}", raw.strip()
        header = _CAPABILITY.fullmatch(line)
        if header:
            # A second section (a new version, another capability) needs a
            # decision of its own: which lines a declared version brings.
            if version is not None or header.group(1) != CAPABILITY:
                raise SchemaError(f"{where}: {line!r}: only one section, of the capability {CAPABILITY}, is known here")
            version = int(header.group(2))
            continue
        if not line or line.startswith("//"):
            continue
        if line == FUNCTIONS:
            if functions is not None:
                raise SchemaError(f"{where}: a second {FUNCTIONS}")
            functions = []
            continue
        m = _LINE.fullmatch(line)
        if not m:
            raise SchemaError(f"{where}: not a line of a schema: {line!r}")
        if version is None:
            raise SchemaError(f"{where}: {m.group(1)} is under no capability")
        if "pluma" not in m.group(1).lower():
            raise SchemaError(f"{where}: {m.group(1)}: a name of Pluma's own has \"pluma\" in it")
        want = line_id(line)
        if int(m.group(2), 16) != want:
            raise SchemaError(f"{where}: {m.group(1)} has the id {m.group(2)}, its CRC32 is {want:08x}")
        if m.group(1) in names or want in ids:
            raise SchemaError(f"{where}: {m.group(1)}#{m.group(2)} is there twice")
        names.add(m.group(1))
        ids.add(want)
        (constructors if functions is None else functions).append(line)
    if version is None or not constructors or not functions:
        raise SchemaError("pluma_own.tl: no capability, no constructors or no methods")
    return version, constructors, functions


def with_own(scheme):
    """swift_scheme.tl with Pluma's own lines: the constructors before
    ---functions---, the methods at its end. Comments are no part of the
    format SwiftTL reads."""
    _, constructors, functions = own()
    if scheme.count(f"\n{FUNCTIONS}\n") != 1:
        raise SchemaError(f"the scheme has no single {FUNCTIONS}; upstream changed it")
    taken = {name: int(value, 16) for name, value in _SCHEME_ID.findall(scheme)}
    for line in constructors + functions:
        name, value = _LINE.fullmatch(line).group(1, 2)
        if name in taken:
            raise SchemaError(f"{name}: upstream's scheme has it already")
        if int(value, 16) in taken.values():
            raise SchemaError(f"{name}#{value}: upstream's scheme has the id")
    head, _, tail = scheme.partition(f"\n{FUNCTIONS}\n")
    return ("\n".join([head.rstrip("\n"), ""] + constructors + ["", FUNCTIONS]) + "\n"
            + "\n".join([tail.rstrip("\n"), ""] + functions) + "\n")


def missing(scheme):
    """Pluma's own lines that the scheme does not have once, in their part."""
    _, constructors, functions = own()
    head, _, tail = scheme.partition(f"\n{FUNCTIONS}\n")
    types, methods = head.splitlines(), tail.splitlines()
    return ([line for line in constructors if types.count(line) != 1]
            + [line for line in functions if methods.count(line) != 1])
