"""Tests of Pluma's own constructors in the clients' schema (ci/music_schema.py).

    python3 -I -m unittest discover -s ci -p '*_test.py'

music/schema/pluma_own.tl must be the server's file: its SHA-256 is pinned
here, and with PLUMA_SERVER_REPO, a checkout of the server repository, the two
files are compared.
"""

import hashlib
import os
import pathlib
import re
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

import music_schema  # noqa: E402

# The server's tools/tllayergen/schema/pluma_own.tl. A new version of the file
# comes with its new hash.
OWN_SHA256 = "a38b8b5caa8518c1161f3e6af544e879414d80fac38ab00ee5cf685dd6a765db"

SCHEME = """boolFalse#bc799737 = Bool;
boolTrue#997275b5 = Bool;

inputMediaEmpty#9664f57f = InputMedia;

---functions---

auth.logOut#3e72ba19 = auth.LoggedOut;
help.getNearestDc#1fb33026 = NearestDc;"""

OWN = """// Pluma's own.
// capability: music 3

plumaOne#%08x flags:# id:long data:bytes list:flags.1?Vector<plumaTwo> only:flags.0?true = PlumaOne;

---functions---

plumaMusic.one#%08x flags:# only:flags.0?true id:long = Bool;
"""


def own_text(**changes):
    text = OWN % (music_schema.zlib.crc32(b"plumaOne flags:# id:long data:string list:flags.1?Vector plumaTwo = PlumaOne"),
                  music_schema.zlib.crc32(b"plumaMusic.one flags:# id:long = Bool"))
    for old, new in changes.get("replace", ()):
        assert old in text, old
        text = text.replace(old, new)
    return text


class OwnTest(unittest.TestCase):
    def test_the_file_is_the_servers(self):
        data = music_schema.OWN.read_bytes()
        self.assertEqual(hashlib.sha256(data).hexdigest(), OWN_SHA256)
        server = os.environ.get("PLUMA_SERVER_REPO")
        if server:
            path = pathlib.Path(server) / "tools" / "tllayergen" / "schema" / "pluma_own.tl"
            self.assertEqual(data, path.read_bytes())

    def test_every_id_is_the_crc32_of_its_line(self):
        version, constructors, functions = music_schema.own()
        self.assertEqual((version, len(constructors), len(functions)), (4, 52, 34))
        for line in constructors + functions:
            with self.subTest(line=line):
                self.assertEqual(int(re.match(r"[\w.]+#([0-9a-f]{8}) ", line).group(1), 16), music_schema.line_id(line))

    def test_canonical(self):
        self.assertEqual(
            music_schema.canonical("plumaMusic.x#0a3d40f3 flags:# a:flags.0?true b:flags.1?bytes c:bytes d:Vector<Vector<int>> = Vector<PlumaX>;"),
            "plumaMusic.x flags:# b:flags.1?string c:string d:Vector Vector int = Vector PlumaX")
        # Two of Telegram's, by their known ids.
        self.assertEqual(music_schema.line_id("inputUser#f21158c6 user_id:long access_hash:long = InputUser;"), 0xF21158C6)
        self.assertEqual(music_schema.line_id("inputFile#f52ff27f id:long parts:int name:string md5_checksum:string = InputFile;"), 0xF52FF27F)

    def test_a_later_version_adds_to_the_first(self):
        line = "plumaMusic.two id:long = Bool"
        more = own_text() + "// capability: music 4\n\n---functions---\n\n" + line.replace(" ", "#%08x " % music_schema.zlib.crc32(line.encode()), 1) + ";\n"
        version, constructors, functions = music_schema.own(more)
        self.assertEqual((version, len(constructors), len(functions)), (4, 1, 2))
        with self.assertRaisesRegex(music_schema.SchemaError, "neither under"):
            music_schema.own(more.replace("music 4\n\n---functions---", "music 4"))

    def test_a_wrong_file_is_refused(self):
        self.assertEqual(music_schema.own(own_text())[0], 3)
        first = re.search(r"plumaOne#([0-9a-f]{8})", own_text()).group(1)
        for replace, error in (
            ((("id:long data", "id:int data"),), "its CRC32 is"),
            (((first, "00000001"),), "its CRC32 is"),
            ((("// capability: music 3\n", ""),), "under no capability"),
            ((("capability: music", "capability: video"),), "a new version of the capability"),
            ((("---functions---", "// capability: music 3\n---functions---"),), "a new version of the capability"),
            ((("plumaOne#", "someOne#"),), "a name of Pluma's own"),
            (((" = PlumaOne;", " = PlumaOne"),), "not a line of a schema"),
            ((("---functions---\n", "---functions---\n---functions---\n"),), "a second"),
            ((("---functions---\n", ""),), "no methods"),
        ):
            with self.subTest(replace=replace), self.assertRaisesRegex(music_schema.SchemaError, re.escape(error)):
                music_schema.own(own_text(replace=replace))
        twice = own_text()
        line = next(line for line in twice.splitlines() if line.startswith("plumaOne"))
        with self.assertRaisesRegex(music_schema.SchemaError, "is there twice"):
            music_schema.own(twice.replace(line, line + "\n" + line))


class SchemeTest(unittest.TestCase):
    def test_the_lines_go_where_they_belong(self):
        _, constructors, functions = music_schema.own()
        scheme = music_schema.with_own(SCHEME)
        head, tail = scheme.split("\n---functions---\n")
        self.assertEqual([line for line in head.splitlines() if line], [line for line in SCHEME.split("\n---")[0].splitlines() if line] + constructors)
        self.assertEqual([line for line in tail.splitlines() if line],
                         ["auth.logOut#3e72ba19 = auth.LoggedOut;", "help.getNearestDc#1fb33026 = NearestDc;"] + functions)
        self.assertEqual(music_schema.missing(scheme), [])
        self.assertNotIn("//", scheme)

    def test_a_missing_or_moved_line_is_found(self):
        _, constructors, functions = music_schema.own()
        scheme = music_schema.with_own(SCHEME)
        self.assertEqual(len(music_schema.missing(SCHEME)), len(constructors) + len(functions))
        self.assertEqual(music_schema.missing(scheme.replace(constructors[0] + "\n", "")), [constructors[0]])
        self.assertEqual(music_schema.missing(scheme.replace(functions[-1] + "\n", "").replace("---functions---", functions[-1] + "\n---functions---")), [functions[-1]])
        self.assertEqual(music_schema.missing(scheme + functions[0] + "\n"), [functions[0]])

    def test_upstream_with_our_name_or_id_is_refused(self):
        with self.assertRaisesRegex(music_schema.SchemaError, "has it already"):
            music_schema.with_own(music_schema.with_own(SCHEME))
        # An id without its leading zeros, as upstream writes them.
        taken = SCHEME.replace("inputMediaEmpty#9664f57f", "inputMediaEmpty#da39538")
        with self.assertRaisesRegex(music_schema.SchemaError, "inputMediaPlumaTrack#0da39538: upstream's scheme has the id"):
            music_schema.with_own(taken)
        with self.assertRaisesRegex(music_schema.SchemaError, "no single"):
            music_schema.with_own(SCHEME.replace("---functions---", "---methods---"))


if __name__ == "__main__":
    unittest.main()
