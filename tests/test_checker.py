"""
Tests for manifest_checker.py

Run with:  pytest test_manifest_checker.py -v
"""

import os
import sys
import textwrap
import tempfile

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from pylint.testutils import UnittestLinter
from astroid.builder import AstroidBuilder
from astroid.manager import AstroidManager
import pylint_odoo_manifest_checker.checker as plugin

ODS = "Odoo Development Services"


def _run(code: str, dir_name: str = "some_module", trusted_authors: str = ODS) -> list:
    """
    Run the checker on *code* as __manifest__.py.
    *trusted_authors* simulates manifest-required-authors from .pylintrc.
    Returns [(msg_id, args), ...].
    """
    with tempfile.TemporaryDirectory() as tmp:
        mod_dir = os.path.join(tmp, dir_name)
        os.makedirs(mod_dir)
        path = os.path.join(mod_dir, "__manifest__.py")
        with open(path, "w") as fh:
            fh.write(textwrap.dedent(code))

        linter = UnittestLinter()
        checker = plugin.ClocExcludeChecker(linter)
        # Simulate what pylint_odoo puts on linter.config
        checker.linter.config.manifest_required_authors = trusted_authors
        checker.open()
        builder = AstroidBuilder(AstroidManager())
        module_node = builder.file_build(path, modname="__manifest__")
        checker.visit_module(module_node)

    return [(m.msg_id, m.args) for m in linter.release_messages()]


# ---------------------------------------------------------------------------
# Should be SKIPPED
# ---------------------------------------------------------------------------

class TestSkipped:
    def test_trusted_author_skipped(self):
        code = f"{{'name': 'X', 'author': '{ODS}'}}"
        assert _run(code) == []

    def test_trusted_maintainer_third_party_author_skipped(self):
        code = f"{{'name': 'X', 'author': 'Vendor', 'maintainer': '{ODS}'}}"
        assert _run(code) == []

    def test_trusted_author_among_multiple_authors(self):
        """author field is often a CSV string like 'Vendor, Odoo Development Services'"""
        code = f"{{'name': 'X', 'author': 'Vendor, {ODS}'}}"
        assert _run(code) == []

    def test_valid_cloc_exclude_third_party_passes(self):
        code = "{'name': 'X', 'author': 'Vendor', 'cloc_exclude': ['**/*']}"
        assert _run(code) == []

    def test_trusted_author_wrong_cloc_value_still_skipped(self):
        """ODS author means we don't care about cloc_exclude value."""
        code = f"{{'name': 'X', 'author': '{ODS}', 'cloc_exclude': []}}"
        assert _run(code) == []

    def test_trusted_maintainer_wrong_cloc_value_still_skipped(self):
        code = f"{{'name': 'X', 'author': 'Vendor', 'maintainer': '{ODS}', 'cloc_exclude': []}}"
        assert _run(code) == []

    def test_multiple_trusted_authors_in_config(self):
        """manifest-required-authors can contain multiple comma-separated values."""
        code = "{'name': 'X', 'author': 'Partner Co'}"
        assert _run(code, trusted_authors="Odoo Development Services,Partner Co") == []

    def test_non_manifest_file_skipped(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "models.py")
            with open(path, "w") as fh:
                fh.write("x = 1")
            linter = UnittestLinter()
            checker = plugin.ClocExcludeChecker(linter)
            checker.linter.config.manifest_required_authors = ODS
            checker.open()
            builder = AstroidBuilder(AstroidManager())
            module_node = builder.file_build(path, modname="models")
            checker.visit_module(module_node)
        assert linter.release_messages() == []


# ---------------------------------------------------------------------------
# C9901 — missing cloc_exclude
# ---------------------------------------------------------------------------

class TestMissingClocExclude:
    def test_no_author_no_maintainer_warns(self):
        print(_run("{'name': 'X'}"))
        assert any(mid == "missing-cloc-exclude" for mid, _ in _run("{'name': 'X'}"))

    def test_third_party_author_warns(self):
        assert any(mid == "missing-cloc-exclude" for mid, _ in _run("{'name': 'X', 'author': 'Vendor'}"))

    def test_both_non_trusted_warns(self):
        code = "{'name': 'X', 'author': 'Vendor A', 'maintainer': 'Vendor B'}"
        assert any(mid == "missing-cloc-exclude" for mid, _ in _run(code))

    def test_message_args_include_author_and_maintainer(self):
        code = "{'name': 'X', 'author': 'Acme', 'maintainer': 'Beta'}"
        msgs = [(mid, args) for mid, args in _run(code) if mid == "missing-cloc-exclude"]
        assert msgs
        _mod, author, maintainer = msgs[0][1]
        assert author == "Acme"
        assert maintainer == "Beta"

    def test_missing_fields_shown_as_not_set(self):
        msgs = [(mid, args) for mid, args in _run("{'name': 'X'}") if mid == "missing-cloc-exclude"]
        assert msgs
        _mod, author, maintainer = msgs[0][1]
        assert author == "not set"
        assert maintainer == "not set"

    def test_empty_trusted_authors_config_warns_on_all(self):
        """If manifest-required-authors is empty, every module needs cloc_exclude."""
        code = f"{{'name': 'X', 'author': '{ODS}'}}"
        msgs = _run(code, trusted_authors="")
        assert any(mid == "missing-cloc-exclude" for mid, _ in msgs)


# ---------------------------------------------------------------------------
# C9902 — wrong cloc_exclude value
# ---------------------------------------------------------------------------

class TestWrongClocExcludeValue:
    def test_empty_list_warns(self):
        code = "{'name': 'X', 'author': 'Vendor', 'cloc_exclude': []}"
        assert any(mid == "wrong-cloc-exclude-value" for mid, _ in _run(code))

    def test_wrong_glob_warns(self):
        code = "{'name': 'X', 'author': 'Vendor', 'cloc_exclude': ['src/*']}"
        assert any(mid == "wrong-cloc-exclude-value" for mid, _ in _run(code))

    def test_multiple_globs_warns(self):
        code = "{'name': 'X', 'author': 'Vendor', 'cloc_exclude': ['**/*', 'extra']}"
        assert any(mid == "wrong-cloc-exclude-value" for mid, _ in _run(code))


# ---------------------------------------------------------------------------
# _parse_required_authors helper
# ---------------------------------------------------------------------------

class TestParseRequiredAuthors:
    def test_csv_string_parsed(self):
        result = plugin._parse_required_authors("Author A, Author B")
        assert result == {"Author A", "Author B"}

    def test_list_input_parsed(self):
        result = plugin._parse_required_authors(["Author A", "Author B"])
        assert result == {"Author A", "Author B"}

    def test_empty_string_returns_empty_set(self):
        assert plugin._parse_required_authors("") == set()

    def test_none_returns_empty_set(self):
        assert plugin._parse_required_authors(None) == set()

    def test_single_author_parsed(self):
        assert plugin._parse_required_authors("Odoo Development Services") == {"Odoo Development Services"}