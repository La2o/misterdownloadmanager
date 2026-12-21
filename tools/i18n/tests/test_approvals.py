"""Approval-only Weblate reviews. No network access in these tests."""

import io
import json
import sys
import unittest
from http.client import IncompleteRead
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import po  # noqa: E402

HEADER = 'msgid ""\nmsgstr "Plural-Forms: nplurals=2; plural=(n != 1);\\n"\n\n'
KEY = ("menu", "Open")
TSV = "#. Note\n#, machine\nmenu\tOpen\tOuvrir\n"
ENTRY = 'msgctxt "menu"\nmsgid "Open"\nmsgstr "Ouvrir"\n'


def apply(approved, key=KEY, tsv=TSV, entry=ENTRY):
    return po.import_one([(key, [], [])], HEADER + entry, po.Catalog(tsv), approved)


class Approvals(unittest.TestCase):
    def test_an_approval_only_removes_the_machine_flag_once(self):
        approved = {("menu", ("Open",), ("Ouvrir",))}
        new, report = apply(approved)
        self.assertEqual(new, TSV.replace("#, machine\n", ""))
        self.assertEqual(report["checked"], [KEY])
        self.assertIsNone(apply(approved, tsv=new)[0])
        self.assertIsNone(apply(approved, tsv=TSV.replace("machine", "fuzzy"),
                                entry="#, fuzzy\n" + ENTRY)[0])

    def test_unrelated_or_stale_approval_is_ignored(self):
        self.assertIsNone(apply({("", ("Open",), ("Ouvrir",)), ("menu", ("Open",), ("Ancien",)),
                                 ("menu", ("Old",), ("Ouvrir",))})[0])

    def test_all_plural_forms_have_to_match(self):
        def plural(last):
            return apply({("@plural", ("File", "Files"), ("Fichier", last))},
                         ("@plural", "File|Files"), "#, machine\n@plural\tFile|Files\tFichier|Fichiers\n",
                         'msgctxt "@plural"\nmsgid "File"\nmsgid_plural "Files"\n'
                         'msgstr[0] "Fichier"\nmsgstr[1] "Fichiers"\n')
        self.assertIsNone(plural("Old")[0])
        self.assertEqual(plural("Fichiers")[0], "@plural\tFile|Files\tFichier|Fichiers\n")

    def test_paginated_approvals_use_the_component_filename(self):
        # Weblate calls the language qu while the catalog is quz.
        url = "https://hosted.weblate.org/api/translations/mister-download-manager/interface/qu/"
        unit = dict(translation=url, approved=True, fuzzy=False, context="", source=["Open"], target=["A"])
        pages = [
            {"results": [dict(url=url, filename="i18n/po/quz.po")], "next": None},
            {"results": [dict(unit, approved=False), dict(unit, fuzzy=True),
                         dict(unit, translation=url + "other/")], "next": "page 2"},
            {"results": [dict(unit, target=["B"])], "next": None},
        ]
        with patch.object(po, "urlopen", side_effect=[io.BytesIO(json.dumps(p).encode()) for p in pages]) as get:
            self.assertEqual(po.approvals(), {"quz": {("", ("Open",), ("B",))}})
        self.assertIn("page=2", get.call_args.args[0])

    def test_an_interrupted_fetch_discards_partial_results(self):
        files = {"results": [dict(url="it", filename="i18n/po/it.po")], "next": None}
        unit = dict(translation="it", approved=True, fuzzy=False, context="", source=["Open"], target=["Apri"])
        first = {"results": [unit], "next": "page 2"}
        for error in [TimeoutError("offline"), IncompleteRead(b"")]:
            with self.subTest(error=error):
                responses = [io.BytesIO(json.dumps(d).encode()) for d in (files, first)]
                with patch.object(po, "urlopen", side_effect=[*responses, error]):
                    with patch("sys.stderr", new_callable=io.StringIO) as warnings:
                        self.assertEqual(po.approvals(), {})
                    self.assertIn("importing PO files only", warnings.getvalue())

    def test_offline_import_never_contacts_weblate(self):
        with patch.object(po, "urlopen", side_effect=AssertionError("unexpected request")):
            with patch.object(po, "languages", return_value=[]):
                self.assertEqual(po.do_import(), 0)
