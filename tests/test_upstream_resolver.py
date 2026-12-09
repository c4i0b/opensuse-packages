"""Unit tests for the pure logic of tools/upstream_resolver.py — no
network, bodies are fixtures. Run: python3 -m unittest discover -s tests"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from upstream_resolver import (  # noqa: E402
    date_to_version, first_version_tag, json_field, missing_asset, normalize,
    parse_commit_list, parse_github_commit, parse_source, preflight_assets,
    rpm_version, service_asset_urls, spec_tag, spec_version, split_forge)


class Normalize(unittest.TestCase):
    def test_strips_leading_v(self):
        self.assertEqual(normalize("v1.2.3"), "1.2.3")

    def test_unprefixes_component_tags(self):
        # openai/codex's rust-v0.163.0 -> 0.163.0
        self.assertEqual(normalize("rust-v0.163.0"), "0.163.0")
        self.assertEqual(normalize("vscode-v1.0.0"), "1.0.0")

    def test_plain_component_tag_untouched(self):
        self.assertEqual(normalize("2026.09.10"), "2026.09.10")


class FirstVersionTag(unittest.TestCase):
    def test_strict_pass_wins_over_component_tags(self):
        # anomalyco/opencode shape: component tag sorts first, plain wins
        self.assertEqual(
            first_version_tag(["vscode-v1.0.0", "2.2.7", "2.2.6"]), "2.2.7")

    def test_prefix_pass_used_only_without_plain_tags(self):
        # openai/codex shape: only component tags exist
        self.assertEqual(
            first_version_tag(["rust-v0.163.0", "cli-v0.9.0"]), "0.163.0")

    def test_nonversion_shapes_rejected(self):
        # jethrokuan/z's '<2.7.0' must never resolve (red: warned every
        # run while it had an upstream file)
        self.assertEqual(first_version_tag(["<2.7.0"]), "")

    def test_leading_v_kept_in_strict_pass(self):
        self.assertEqual(first_version_tag(["v1.2.3", "v1.2.2"]), "1.2.3")


class JsonField(unittest.TestCase):
    def test_compact_body(self):
        self.assertEqual(
            json_field('{"tag_name": "v5.9.0","other": 1}',
                       r'"tag_name": ?"([^"]*)"'), "v5.9.0")

    def test_loose_spacing(self):
        self.assertEqual(json_field('{"name":"2026.09.10"}',
                                    r'"name": ?"([^"]*)"'), "2026.09.10")

    def test_missing(self):
        self.assertEqual(json_field("{}", r'"tag_name": ?"([^"]*)"'), "")


class ParseCommit(unittest.TestCase):
    def test_full_payload(self):
        body = ('{"sha": "f130b55ee3eaf099eccf588e2a62e5447068d120", '
                '"commit": {"committer": {"date": "2026-02-23T10:00:00Z"}}}')
        self.assertEqual(parse_github_commit(body),
                         ("f130b55ee3eaf099eccf588e2a62e5447068d120",
                          "2026.02.23"))

    def test_empty_body(self):
        self.assertEqual(parse_github_commit("404 not found"), ("", ""))


class ParseCommitList(unittest.TestCase):
    def test_gitlab_shape(self):
        body = ('[{"id": "abc", "sha": "f130b55ee3eaf099eccf588e2a62e544'
                '7068d120", "created_at": "2026-02-23T17:12:00.000+01:00"}]')
        self.assertEqual(
            parse_commit_list(body),
            ("f130b55ee3eaf099eccf588e2a62e5447068d120", "2026.02.23"))

    def test_gitlab_committed_date_shape(self):
        body = ('[{"sha": "f130b55ee3eaf099eccf588e2a62e5447068d120", '
                '"committed_date": "2026-02-23T17:12:00.000+01:00"}]')
        self.assertEqual(
            parse_commit_list(body),
            ("f130b55ee3eaf099eccf588e2a62e5447068d120", "2026.02.23"))

    def test_gitea_shape(self):
        body = ('[{"sha": "dff519f972103f91384f360f270614184de8aa92", '
                '"created": "2026-05-20T09:30:00Z", "commit": {}}]')
        self.assertEqual(
            parse_commit_list(body),
            ("dff519f972103f91384f360f270614184de8aa92", "2026.05.20"))

    def test_empty(self):
        self.assertEqual(parse_commit_list("[]"), ("", ""))


class ParseSource(unittest.TestCase):
    def test_bare_is_github(self):
        self.assertEqual(parse_source("jdx/mise"), ("releases", "github", "jdx/mise"))

    def test_forge_prefixed(self):
        self.assertEqual(parse_source("gitlab:gitlab-org/cli"),
                         ("releases", "gitlab", "gitlab-org/cli"))
        self.assertEqual(parse_source("forgejo:some/repo"),
                         ("releases", "forgejo", "some/repo"))

    def test_tags_forms(self):
        self.assertEqual(parse_source("tags:jorgebucaran/fisher"),
                         ("tags", "github", "jorgebucaran/fisher"))
        self.assertEqual(parse_source("tags:codeberg:forgejo/forgejo"),
                         ("tags", "codeberg", "forgejo/forgejo"))

    def test_commit_forms(self):
        self.assertEqual(parse_source("commit:jorgebucaran/hydro"),
                         ("commit", "github", "jorgebucaran/hydro"))
        self.assertEqual(parse_source("commit:gitlab:o/r"),
                         ("commit", "gitlab", "o/r"))
        self.assertEqual(parse_source("commit:codeberg:o/r"),
                         ("commit", "codeberg", "o/r"))

    def test_npm(self):
        self.assertEqual(parse_source("npm:openclaw"), ("npm", "npm", "openclaw"))

    def test_unknown(self):
        self.assertEqual(parse_source("https://example.com"),
                         ("unknown", "", "https://example.com"))


class SplitForge(unittest.TestCase):
    def test_default_github(self):
        self.assertEqual(split_forge("o/r"), ("github", "o/r"))

    def test_explicit(self):
        self.assertEqual(split_forge("gitlab:a/b/c"), ("gitlab", "a/b/c"))


class DateToVersion(unittest.TestCase):
    def test_iso(self):
        self.assertEqual(date_to_version("2026-02-23T17:12:00Z"), "2026.02.23")

    def test_none(self):
        self.assertEqual(date_to_version(""), "")
        self.assertEqual(date_to_version(None), "")


class AssetPreflight(unittest.TestCase):
    """A bump whose `_service` asset does not exist for the new release
    must be skipped with an annotation, not fail the whole run. Pure logic
    only: real `_service` shapes, no network."""

    def test_rpm_version_matches_bump_sanitization(self):
        self.assertEqual(rpm_version("2026-08-10"), "2026.08.10")
        self.assertEqual(rpm_version("2.0.0-rc.1"), "2.0.0.rc.1")

    def test_spec_version_and_date_tag(self):
        spec = ("Name: colloid-icon-theme\n"
                "Version:        2026.08.10\n"
                "%global tag    2026-08-10\n")
        self.assertEqual(spec_version(spec), "2026.08.10")
        self.assertEqual(spec_tag(spec), "2026-08-10")
        self.assertIsNone(spec_version("Name: x\n"))
        self.assertEqual(spec_tag("Name: x\n"), "")

    def test_ytm_path_and_filename_tokens(self):
        # ytm-player/_service: both the release directory and the asset
        # name carry the version; both must move with the bump.
        svc = """<services>
  <service name="download_url">
    <param name="protocol">https</param>
    <param name="host">github.com</param>
    <param name="path">/peternaame-boop/ytm-player/releases/download/v2.3.0/ytm_player-2.3.0.tar.gz</param>
    <param name="filename">ytm_player-2.3.0.tar.gz</param>
  </service>
</services>"""
        expected = ("https://github.com/peternaame-boop/ytm-player/releases/"
                    "download/v2.4.0/ytm_player-2.4.0.tar.gz")
        self.assertEqual(service_asset_urls(svc, "2.3.0", "2.4.0"),
                         [expected])

    def test_all_download_services_and_npm_registry(self):
        # fira-code-nerd-fonts: versioned asset plus versioned raw LICENSE
        svc = """<services>
  <service name="download_url">
    <param name="protocol">https</param>
    <param name="host">github.com</param>
    <param name="path">/ryanoasis/nerd-fonts/releases/download/v3.5.1/FiraCode.tar.xz</param>
    <param name="filename">FiraCode.tar.xz</param>
  </service>
  <service name="download_url">
    <param name="protocol">https</param>
    <param name="host">raw.githubusercontent.com</param>
    <param name="path">/ryanoasis/nerd-fonts/v3.5.1/patched-fonts/FiraCode/LICENSE</param>
    <param name="filename">LICENSE</param>
  </service>
</services>"""
        asset = ("https://github.com/ryanoasis/nerd-fonts/releases/download/"
                 "v3.6.0/FiraCode.tar.xz")
        license_url = ("https://raw.githubusercontent.com/ryanoasis/"
                       "nerd-fonts/v3.6.0/patched-fonts/FiraCode/LICENSE")
        self.assertEqual(service_asset_urls(svc, "3.5.1", "3.6.0"),
                         [asset, license_url])
        npm = """<services><service name="download_url">
    <param name="protocol">https</param>
    <param name="host">registry.npmjs.org</param>
    <param name="path">/@devcontainers/cli/-/cli-0.92.0.tgz</param>
    <param name="filename">devcontainers-cli-0.92.0.tgz</param>
  </service></services>"""
        expected = ("https://registry.npmjs.org/@devcontainers/cli/-/"
                    "cli-0.93.0.tgz")
        self.assertEqual(service_asset_urls(npm, "0.92.0", "0.93.0"),
                         [expected])

    def test_date_tag_keeps_dashes_in_path(self):
        # colloid-icon-theme: %global tag is dashed while Version (and the
        # filename param) is dot-sanitized — probe the tag, not the dotted
        # version, or every date-tagged bump would look missing.
        svc = """<services><service name="download_url">
    <param name="protocol">https</param>
    <param name="host">github.com</param>
    <param name="path">/vinceliuice/Colloid-icon-theme/archive/refs/tags/2026-08-10.tar.gz</param>
    <param name="filename">colloid-icon-theme-2026.08.10.tar.gz</param>
  </service></services>"""
        expected = ("https://github.com/vinceliuice/Colloid-icon-theme/"
                    "archive/refs/tags/2026-09-10.tar.gz")
        self.assertEqual(
            service_asset_urls(svc, "2026.08.10", "2026.09.10",
                               "2026-08-10", "2026-09-10"),
            [expected])

    def test_commit_sha_only_when_it_would_be_substituted(self):
        hydro = """<services><service name="download_url">
    <param name="protocol">https</param>
    <param name="host">github.com</param>
    <param name="path">/jorgebucaran/hydro/archive/f130b55ee3eaf099eccf588e2a62e5447068d120.tar.gz</param>
    <param name="filename">fish-hydro-2026.02.23.tar.gz</param>
  </service></services>"""
        sha = "dff519f972103f91384f360f270614184de8aa92"
        expected = ("https://github.com/jorgebucaran/hydro/archive/"
                    f"{sha}.tar.gz")
        self.assertEqual(
            service_asset_urls(hydro, "2026.02.23", "2026.02.24", "", "", sha),
            [expected])
        # a version-only bump of a sha-pinned URL changes nothing to probe
        self.assertEqual(service_asset_urls(hydro, "2026.02.23",
                                            "2026.02.24"), [])
        # same sha: autoupdate.sh's sed is a no-op, so no probe either
        self.assertEqual(
            service_asset_urls(hydro, "2026.02.23", "2026.02.24", "", "",
                               "f130b55ee3eaf099eccf588e2a62e5447068d120"),
            [])

    def test_tar_scm_and_unversioned_paths_are_not_assets(self):
        scm = """<services><service name="tar_scm" mode="serveronly">
    <param name="url">https://github.com/Ragnt/AngryOxide.git</param>
    <param name="scm">git</param>
    <param name="revision">v0.9.2</param>
    <param name="filename">angryoxide</param>
  </service></services>"""
        self.assertEqual(service_asset_urls(scm, "0.9.2", "0.10.0"), [])
        pinned = """<services><service name="download_url">
    <param name="protocol">https</param>
    <param name="host">raw.githubusercontent.com</param>
    <param name="path">/o/r/main/LICENSE</param>
  </service></services>"""
        self.assertEqual(service_asset_urls(pinned, "1.0", "1.1"), [])

    def test_only_definitive_404_410_skip(self):
        self.assertFalse(missing_asset([]))
        self.assertFalse(missing_asset([200, 200]))
        self.assertTrue(missing_asset([200, 404]))
        self.assertTrue(missing_asset([410]))
        # throttled/inconclusive probes stay with the validate gate
        self.assertFalse(missing_asset([403, 405, 429, 500, 0]))

    def test_preflight_skips_on_404_and_logs_the_asset(self):
        import contextlib
        import io
        import tempfile
        from pathlib import Path

        class FakeHttp:
            def __init__(self, codes):
                self.codes = codes
                self.probed = []
                self.notes = []

            def head(self, pkg, url):
                self.probed.append(url)
                return self.codes[url]

            def note(self, line):
                self.notes.append(line)

        ytm = ("<services><service name=\"download_url\">"
               "<param name=\"protocol\">https</param>"
               "<param name=\"host\">github.com</param>"
               "<param name=\"path\">/peternaame-boop/ytm-player/releases/"
               "download/v2.3.0/ytm_player-2.3.0.tar.gz</param>"
               "</service></services>")
        with tempfile.TemporaryDirectory() as d:
            Path(d, "ytm-player.spec").write_text(
                "Name: ytm-player\nVersion:        2.3.0\n")
            Path(d, "_service").write_text(ytm)
            url = ("https://github.com/peternaame-boop/ytm-player/releases/"
                   "download/v2.4.0/ytm_player-2.4.0.tar.gz")
            out = io.StringIO()
            http = FakeHttp({url: 404})
            with contextlib.redirect_stdout(out):
                skipped = preflight_assets(d, "ytm-player", "2.4.0", "", http)
            self.assertFalse(skipped)
            self.assertEqual(http.probed, [url])
            self.assertIn("[asset-missing]", out.getvalue())
            self.assertIn("version=2.4.0", out.getvalue())
            self.assertIn("current=2.3.0", out.getvalue())
            self.assertIn(url, out.getvalue())
            self.assertEqual(http.notes, ["SKIP\tytm-player\t2.4.0"])
            # an inconclusive probe defers to the validate gate instead
            http = FakeHttp({url: 403})
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertTrue(
                    preflight_assets(d, "ytm-player", "2.4.0", "", http))
            self.assertEqual(http.notes, [])


class HttpGetContract(unittest.TestCase):
    """The bash resolver degraded failures to per-package warnings; the
    port must keep that contract (red: a releases/latest 404 on a
    tag-only repo crashed the whole Bump step)."""

    def _http(self):
        import upstream_resolver as ur
        return ur.Http()

    def test_permanent_4xx_returns_empty(self):
        import urllib.error
        from unittest import mock
        import upstream_resolver as ur
        h = ur.Http()
        err = urllib.error.HTTPError(
            "url", 404, "Not Found", {}, mock.Mock())
        with mock.patch.object(ur.urllib.request, "urlopen", side_effect=err):
            self.assertEqual(h.get("https://x/y"), "")

    def test_gives_up_empty_after_retries(self):
        import urllib.error
        from unittest import mock
        import upstream_resolver as ur
        h = ur.Http()
        err = urllib.error.HTTPError(
            "url", 500, "Server Error", {}, mock.Mock())
        with mock.patch.object(ur.urllib.request, "urlopen", side_effect=err) as m:
            self.assertEqual(h.get("https://x/y", pkg="p"), "")
            self.assertEqual(m.call_count, 3)


class HttpHeadContract(unittest.TestCase):
    """The HEAD probe retries only throttles and never carries a token;
    stats lines are what [rate-summary] counts. Mocked urlopen, no network."""

    def _response(self, code):
        from unittest import mock
        r = mock.MagicMock()
        r.__enter__.return_value.status = code
        r.__enter__.return_value.headers = {}
        return r

    def test_404_is_returned_once_with_no_auth_header(self):
        import urllib.error
        from unittest import mock

        import upstream_resolver as ur
        err = urllib.error.HTTPError(
            "url", 404, "Not Found", {}, mock.Mock())
        with mock.patch.object(ur.urllib.request, "urlopen",
                               side_effect=err) as m:
            self.assertEqual(ur.Http().head("p", "https://x/y"), 404)
        self.assertEqual(m.call_count, 1)
        req = m.call_args.args[0]
        self.assertEqual(req.get_method(), "HEAD")
        self.assertEqual(dict(req.header_items()), {})

    def test_403_is_retried_then_succeeds(self):
        import urllib.error
        from unittest import mock

        import upstream_resolver as ur
        err = urllib.error.HTTPError(
            "url", 403, "Forbidden", {}, mock.Mock())
        with mock.patch.dict("os.environ", {"RETRY_BASE": "0"}), \
                mock.patch.object(ur.time, "sleep") as sleep, \
                mock.patch.object(ur.urllib.request, "urlopen",
                                  side_effect=[err, self._response(200)]) as m:
            self.assertEqual(ur.Http().head("p", "https://x/y"), 200)
        self.assertEqual(m.call_count, 2)
        sleep.assert_called_once_with(0.0)


if __name__ == "__main__":
    unittest.main()
