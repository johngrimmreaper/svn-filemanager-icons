import os
import tempfile
import unittest

from src.svn_filemanager_icons_core import (
    SvnStatus,
    aggregate_directory_statuses,
    get_filepath_from_uri,
    parse_svn_status_xml,
    status_to_emblem,
    strongest_status,
)


STATUS_XML = """<?xml version="1.0" encoding="UTF-8"?>
<status>
  <target path=".">
    <entry path=".">
      <wc-status item="normal" props="none" revision="1"/>
    </entry>
    <entry path="src">
      <wc-status item="normal" props="none" revision="1"/>
    </entry>
    <entry path="src/modified.txt">
      <wc-status item="modified" props="none" revision="1"/>
    </entry>
    <entry path="src/props.txt">
      <wc-status item="normal" props="modified" revision="1"/>
    </entry>
    <entry path="added.txt">
      <wc-status item="added" props="none"/>
    </entry>
    <entry path="missing.txt">
      <wc-status item="missing" props="none" revision="1"/>
    </entry>
    <entry path="conflict.txt">
      <wc-status item="normal" props="none" tree-conflicted="true" revision="1"/>
    </entry>
    <entry path="ignored.log">
      <wc-status item="ignored" props="none"/>
    </entry>
    <entry path="new.txt">
      <wc-status item="unversioned" props="none"/>
    </entry>
    <entry path="external-lib">
      <wc-status item="external" props="none"/>
    </entry>
  </target>
</status>
"""


class MappingTests(unittest.TestCase):
    def test_status_to_emblem(self):
        cases = {
            SvnStatus("normal"): "svn-clean",
            SvnStatus("normal", wc_locked=True): "svn-locked",
            SvnStatus("normal", switched=True): "svn-external",
            SvnStatus("modified"): "svn-modified",
            SvnStatus("normal", props="modified"): "svn-modified",
            SvnStatus("added"): "svn-added",
            SvnStatus("deleted"): "svn-deleted",
            SvnStatus("missing"): "svn-deleted",
            SvnStatus("conflicted"): "svn-conflicted",
            SvnStatus("normal", tree_conflicted=True): "svn-conflicted",
            SvnStatus("unversioned"): "svn-unversioned",
            SvnStatus("ignored"): "svn-ignored",
            SvnStatus("external"): "svn-external",
        }
        for status, emblem in cases.items():
            self.assertEqual(status_to_emblem(status), emblem)

    def test_repo_root_uses_repo_emblem_when_clean(self):
        self.assertEqual(status_to_emblem(SvnStatus("normal"), repo_root=True), "svn-repo")

    def test_strongest_status_prefers_conflict_over_modified(self):
        self.assertEqual(
            strongest_status([SvnStatus("normal"), SvnStatus("modified"), SvnStatus("conflicted")]).emblem,
            "svn-conflicted",
        )


class ParserTests(unittest.TestCase):
    def test_parse_status_xml_to_absolute_paths(self):
        with tempfile.TemporaryDirectory() as tmp:
            statuses = parse_svn_status_xml(STATUS_XML, tmp)
            self.assertEqual(statuses[os.path.join(tmp, "src", "modified.txt")].emblem, "svn-modified")
            self.assertEqual(statuses[os.path.join(tmp, "src", "props.txt")].emblem, "svn-modified")
            self.assertEqual(statuses[os.path.join(tmp, "added.txt")].emblem, "svn-added")
            self.assertEqual(statuses[os.path.join(tmp, "missing.txt")].emblem, "svn-deleted")
            self.assertEqual(statuses[os.path.join(tmp, "conflict.txt")].emblem, "svn-conflicted")
            self.assertEqual(statuses[os.path.join(tmp, "ignored.log")].emblem, "svn-ignored")
            self.assertEqual(statuses[os.path.join(tmp, "new.txt")].emblem, "svn-unversioned")
            self.assertEqual(statuses[os.path.join(tmp, "external-lib")].emblem, "svn-external")

    def test_aggregate_recursive_status_to_immediate_children(self):
        with tempfile.TemporaryDirectory() as tmp:
            statuses = parse_svn_status_xml(STATUS_XML, tmp)
            aggregate = aggregate_directory_statuses(tmp, statuses, repo_root=tmp)
            self.assertEqual(aggregate[os.path.join(tmp, "src")], "svn-modified")
            self.assertEqual(aggregate[os.path.join(tmp, "added.txt")], "svn-added")
            self.assertEqual(aggregate[os.path.join(tmp, "conflict.txt")], "svn-conflicted")

    def test_file_uri_decode(self):
        self.assertEqual(get_filepath_from_uri("file:///tmp/svn%20wc/file.txt"), "/tmp/svn wc/file.txt")
        self.assertIsNone(get_filepath_from_uri("smb://server/share/file.txt"))


if __name__ == "__main__":
    unittest.main()
