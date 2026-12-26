"""Unit tests for the pure check functions of tools/opensuse-lint.py — no
network, specs are minimal inline fixtures. Red-green for the repo's own
rule: a check whose regex silently breaks stops catching violations with no
red anywhere (found on day one: two checks had accumulated findings but
returned []). Run: python3 -m unittest discover -s tests (or `just test`)."""
import importlib.util
import sys
import tempfile
import unittest
from pathlib import Path

_TOOLS = Path(__file__).resolve().parents[1] / "tools"
_spec = importlib.util.spec_from_file_location("opensuse_lint", _TOOLS / "opensuse-lint.py")
assert _spec is not None and _spec.loader is not None
lint = importlib.util.module_from_spec(_spec)
sys.modules["opensuse_lint"] = lint
_spec.loader.exec_module(lint)

HEAD = """Name:           t
Version:        1.2.3
Release:        0
Summary:        A test package
License:        MIT
URL:            https://example.com/%{name}
Source0:        https://example.com/%{name}/%{name}-%{version}.tar.gz
"""

NO_BUILD = """
%description
test

%prep
%setup -q

%files
%{_bindir}/t
"""


def codes(findings):
    return [f.code for f in findings]


def has_fail(findings, code):
    return any(f.severity == lint.FAIL and f.code == code for f in findings)


class LintFixture(unittest.TestCase):
    """Writes the package dir, the spec and optional sibling files, then
    loads the SpecModel. Checks reading pkgdir files (_service,
    package-lock.json, fetch.sh) MUST run while the tempdir exists."""

    def spec_with(self, extra="", name="t", service=None, files=None):
        pkgdir = Path(self.td) / name
        pkgdir.mkdir(parents=True, exist_ok=True)
        for fname, text in (files or {}).items():
            (pkgdir / fname).write_text(text)
        if service is not None:
            (pkgdir / "_service").write_text(service)
        spec_path = pkgdir / f"{name}.spec"
        spec_path.write_text(HEAD + extra)
        return lint.load(spec_path)

    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.td = self._td.name
        self.addCleanup(self._td.cleanup)


class StructuralChecks(LintFixture):
    def test_missing_summary_fails(self):
        with tempfile.TemporaryDirectory() as td:
            pkg = Path(td) / "t"
            pkg.mkdir()
            sp = pkg / "t.spec"
            sp.write_text("Name: t\nVersion: 1\nRelease: 0\nLicense: MIT\n")
            spec = lint.load(sp)
        self.assertTrue(has_fail(lint.check_summary(spec), "summary"))

    def test_summary_period_warns(self):
        with tempfile.TemporaryDirectory() as td:
            pkg = Path(td) / "t"
            pkg.mkdir()
            sp = pkg / "t.spec"
            sp.write_text("Summary: A test package.\n")
            spec = lint.load(sp)
        fs = lint.check_summary(spec)
        self.assertEqual(codes(fs), ["summary-period"])
        self.assertEqual(fs[0].severity, lint.WARN)

    def test_release_non_integer_fails(self):
        with tempfile.TemporaryDirectory() as td:
            pkg = Path(td) / "t"
            pkg.mkdir()
            sp = pkg / "t.spec"
            sp.write_text("Release: abc\n")
            spec = lint.load(sp)
        self.assertTrue(has_fail(lint.check_release(spec), "release"))

    def test_release_macro_stripped(self):
        spec = self.spec_with(extra="Release: 0%{?dist}\n")
        self.assertEqual(lint.check_release(spec), [])


class PrebuiltChecks(LintFixture):
    def test_bun_prebuilt_without_strip_guard_fails(self):
        spec = self.spec_with(name="omo-bin", extra=NO_BUILD)
        self.assertTrue(has_fail(lint.check_prebuilt_strip(spec), "prebuilt-strip"))

    def test_bun_prebuilt_with_strip_guard_ok(self):
        spec = self.spec_with(name="omo-bin",
                              extra="%global __os_install_post %{nil}\n" + NO_BUILD)
        self.assertEqual(lint.check_prebuilt_strip(spec), [])

    def test_strip_safe_origin_never_flagged(self):
        # go/rust prebuilts are strip-safe: no guard required
        spec = self.spec_with(name="limusic-bin", extra=NO_BUILD)
        self.assertEqual(lint.check_prebuilt_strip(spec), [])

    def test_unclassified_prebuilt_warns(self):
        spec = self.spec_with(name="somebrandnew-bin", extra=NO_BUILD)
        fs = lint.check_prebuilt_strip(spec)
        self.assertEqual(codes(fs), ["prebuilt-unclassified"])
        self.assertEqual(fs[0].severity, lint.WARN)

    def test_registry_entry_plain_name_without_build_fails(self):
        spec = self.spec_with(name="hermes-agent", extra=NO_BUILD)
        self.assertTrue(has_fail(lint.check_prebuilt_bin_name(spec), "prebuilt-bin-name"))

    def test_registry_entry_with_real_build_keeps_plain_name(self):
        spec = self.spec_with(name="hermes-agent",
                              extra=NO_BUILD + "\n%build\nmake all\n")
        self.assertEqual(lint.check_prebuilt_bin_name(spec), [])


class ArchChecks(LintFixture):
    def test_go_arches_macro_fails(self):
        spec = self.spec_with(extra="ExclusiveArch: %{go_arches}\n")
        self.assertTrue(has_fail(lint.check_exclusivearch(spec), "go-arches-undefined"))


class HygieneChecks(LintFixture):
    def test_duplicate_requires_fails(self):
        spec = self.spec_with(extra="Requires: fish\nRequires: fish\n")
        fs = lint.check_duplicate_requires(spec)
        self.assertTrue(has_fail(fs, "duplicate-requires"))
        self.assertEqual(fs[0].line, 9)

    def test_buildrequires_plus_requires_not_duplicate(self):
        spec = self.spec_with(extra="Requires: libusb-1_0\nBuildRequires: libusb-1_0\n")
        self.assertEqual(lint.check_duplicate_requires(spec), [])

    def test_source_hardcoded_version_warns(self):
        spec = self.spec_with(extra="Source1: https://example.com/t-1.2.3-icons.tar.gz\n")
        fs = lint.check_source_version_macro(spec)
        self.assertEqual(codes(fs), ["source-version-macro"])
        self.assertEqual(fs[0].severity, lint.WARN)

    def test_local_source_missing_fails(self):
        spec = self.spec_with(extra="Source1: launcher.sh\n")
        self.assertTrue(has_fail(lint.check_local_sources(spec), "local-source"))


class ServiceChecks(LintFixture):
    def _service(self, path, filename="t.tar.gz"):
        return (f'<service name="download_url">'
                f'<param name="host">example.com</param>'
                f'<param name="path">{path}</param>'
                f'<param name="filename">{filename}</param>'
                f'</service>')

    def test_date_tag_dot_form_in_service_fails(self):
        # red: hand-written _service used the dot-sanitized Version in the
        # download path while upstream tags carry dashes -> server-side 404
        spec = self.spec_with(
            extra="%global tag 2026-08-10\n",
            service=self._service("/t/archive/tags/2026.08.10.tar.gz"))
        self.assertTrue(has_fail(lint.check_date_tag_service(spec), "date-tag-path"))

    def test_date_tag_dashed_form_ok(self):
        spec = self.spec_with(
            extra="%global tag 2026-08-10\n",
            service=self._service("/t/archive/tags/2026-08-10.tar.gz"))
        self.assertEqual(lint.check_date_tag_service(spec), [])

    def test_download_url_stub_missing_path_fails(self):
        # red: dropping a multi-arch source left a stub with no path —
        # the OBS source-service stage dies with "need url or host, path"
        service = ('<service name="download_url">'
                   '<param name="host">example.com</param></service>')
        spec = self.spec_with(service=service)
        self.assertTrue(has_fail(lint.check_service_download_url(spec), "service-download-url"))


class IconGlobChecks(LintFixture):
    SYMMETRIC = """
%install
for icon in assets/hicolor/*/apps/%{id}.*; do
    install -Dpm0644 "$icon" "%{buildroot}%{_datadir}/icons/hicolor/${icon#assets/hicolor/}"
done

%files
%dir %{_datadir}/icons/hicolor
%dir %{_datadir}/icons/hicolor/*
%dir %{_datadir}/icons/hicolor/*/apps
%{_datadir}/icons/hicolor/*/apps/%{id}.*
"""

    def test_symmetric_globs_ok(self):
        spec = self.spec_with(extra=self.SYMMETRIC)
        self.assertEqual(lint.check_icon_glob_symmetry(spec), [])

    def test_install_copies_all_but_files_owns_one_fails(self):
        # red: soundcraft — upstream grew a -nightly icon variant; the loop
        # copied every file while %files owned only the stable id
        drifted = self.SYMMETRIC.replace(
            "assets/hicolor/*/apps/%{id}.*; do",
            "assets/hicolor/*/apps/*; do")
        spec = self.spec_with(extra=drifted)
        self.assertTrue(has_fail(lint.check_icon_glob_symmetry(spec), "icon-glob-drift"))


class DirOwnershipChecks(LintFixture):
    def test_icon_file_without_dir_ownership_fails(self):
        spec = self.spec_with(
            extra="\n%files\n%{_datadir}/icons/hicolor/128x128/apps/t.png\n")
        self.assertTrue(has_fail(lint.check_dir_ownership(spec), "dir-ownership"))

    def test_package_datadir_without_dir_ownership_fails(self):
        # red: masscan /usr/share/masscan — package-owned datadir, OBS
        # check-filelist FAILs
        spec = self.spec_with(
            extra="\n%files\n%{_datadir}/masscan/nmap-service-probes\n")
        self.assertTrue(has_fail(lint.check_dir_ownership(spec), "dir-ownership"))


class GoChecks(LintFixture):
    def test_vendored_build_without_clamp_fails(self):
        # red: crush 0.102.0 — upstream go directive above the build
        # worker's Go, offline %build dies with "go.mod requires go >= X"
        spec = self.spec_with(
            extra="\n%build\ngo build -mod=vendor -o t ./\n")
        self.assertTrue(has_fail(lint.check_go_directive_clamp(spec), "go-directive-clamp"))

    def test_clamped_vendored_build_ok(self):
        spec = self.spec_with(
            extra="\n%prep\n%autosetup\ngo env GOVERSION\n\n%build\ngo build -mod=vendor -o t ./\n")
        self.assertEqual(lint.check_go_directive_clamp(spec), [])

    def test_client_vendor_zst_without_zstd_buildreq_fails(self):
        spec = self.spec_with(
            extra="BuildRequires:  golang(API) >= 1.27\nSource1:        vendor.tar.zst\n")
        self.assertTrue(has_fail(lint.check_go_modules_toolchain(spec), "go-modules-toolchain"))


class LockfileChecks(LintFixture):
    def test_lockfile_version_drift_fails(self):
        # red: a bump without re-vendoring — spec says new version while
        # package-lock.json pins the old one
        spec = self.spec_with(files={"package-lock.json": '{"version": "1.0.0"}'})
        self.assertTrue(has_fail(lint.check_lockfile_version(spec), "lockfile-version-drift"))

    def test_lockfile_in_sync_ok(self):
        spec = self.spec_with(files={"package-lock.json": '{"version": "1.2.3"}'})
        self.assertEqual(lint.check_lockfile_version(spec), [])


class OfflineInstallChecks(LintFixture):
    def test_bare_npm_install_fails(self):
        spec = self.spec_with(extra="\n%build\nnpm install\n")
        self.assertTrue(has_fail(lint.check_offline_installs(spec), "offline-build"))

    def test_local_registry_install_ok(self):
        # the sanctioned shape, as in rea-agents: local-npm-registry is the
        # npm invocation itself, serving vendored tarballs
        spec = self.spec_with(
            extra="\n%build\nlocal-npm-registry %{_sourcedir} install --omit=dev\n")
        self.assertEqual(lint.check_offline_installs(spec), [])

    def test_pip_install_without_no_index_fails(self):
        spec = self.spec_with(extra="\n%build\npip install -r requirements.txt\n")
        self.assertTrue(has_fail(lint.check_offline_installs(spec), "offline-build"))


class NodeVersionChecks(LintFixture):
    def test_pinned_node_major_fails(self):
        spec = self.spec_with(extra="""
BuildRequires:  nodejs24
Requires:       nodejs24
%install
cat > %{buildroot}%{_bindir}/t <<'EOF'
exec /usr/bin/node24 /usr/lib/node_modules/t/main.mjs "$@"
EOF
""")
        self.assertTrue(has_fail(lint.check_node_major_pin(spec), "node-major-pin"))

    def test_default_node_ok(self):
        spec = self.spec_with(extra="""
BuildRequires:  nodejs-default
BuildRequires:  npm-default
Requires:       nodejs
%install
cat > %{buildroot}%{_bindir}/t <<'EOF'
exec /usr/bin/node /usr/lib/node_modules/t/main.mjs "$@"
EOF
""")
        self.assertEqual(lint.check_node_major_pin(spec), [])


class CargoJobChecks(LintFixture):
    def test_extra_job_flag_fails(self):
        spec = self.spec_with(extra="""
%build
%{cargo_build} -j1 -p t
""")
        self.assertTrue(has_fail(lint.check_cargo_job_flag(spec), "cargo-duplicate-jobs"))

    def test_env_job_override_ok(self):
        spec = self.spec_with(extra="""
%build
export RPM_BUILD_NCPUS=1
%{cargo_build} -p t
""")
        self.assertEqual(lint.check_cargo_job_flag(spec), [])


class UpstreamAssetChecks(LintFixture):
    def test_hardcoded_asset_list_fails(self):
        # red: hermes-agent 1.0.0 dropped optional-mcps and %install died
        spec = self.spec_with(extra="""
%install
uv venv --python /usr/bin/python3.14 "$venvdir"
cp -a skills locales optional-mcps %{buildroot}%{_datadir}/t/
""")
        self.assertTrue(has_fail(lint.check_upstream_asset_copy(spec), "asset-list-copy"))

    def test_guarded_asset_copy_without_core_guard_fails(self):
        spec = self.spec_with(extra="""
%install
uv venv --python /usr/bin/python3.14 "$venvdir"
for p in skills locales; do
    [ -e "$p" ] || continue
    cp -a "$p" %{buildroot}%{_datadir}/t/
done
""")
        self.assertTrue(has_fail(lint.check_upstream_asset_copy(spec), "asset-payload-guard"))

    def test_guarded_asset_copy_with_core_guard_ok(self):
        spec = self.spec_with(extra="""
%install
uv venv --python /usr/bin/python3.14 "$venvdir"
for p in skills locales; do
    [ -e "$p" ] || continue
    cp -a "$p" %{buildroot}%{_datadir}/t/
done
[ -d %{buildroot}%{_datadir}/t/skills ] || exit 1
""")
        self.assertEqual(lint.check_upstream_asset_copy(spec), [])


class GuardedInstallFilelistChecks(LintFixture):
    def test_guarded_install_with_hardcoded_files_fails(self):
        # red: fish-autopair 2.1.0 dropped functions/, %files still listed it
        spec = self.spec_with(extra="""
%install
install_vendor() {
  [ -d "$1" ] || return 0
  for f in "$1"/*.fish; do install -Dm644 "$f" "%{buildroot}%{_datadir}/fish/vendor_$2/"; done
}
install_vendor conf.d conf.d
%files
%dir %{_datadir}/fish
%{_datadir}/fish/vendor_functions.d/*.fish
""")
        self.assertTrue(has_fail(lint.check_guarded_install_filelist(spec),
                                 "guarded-install-filelist"))

    def test_guarded_install_with_generated_filelist_ok(self):
        spec = self.spec_with(extra="""
%install
install_vendor() {
  [ -d "$1" ] || return 0
  for f in "$1"/*.fish; do install -Dm644 "$f" "%{buildroot}%{_datadir}/fish/vendor_$2/"; done
}
install_vendor conf.d conf.d
%files -f %{_builddir}/%{name}-files.txt
%dir %{_datadir}/fish
""")
        self.assertEqual(lint.check_guarded_install_filelist(spec), [])


class OptionalUpstreamMetadataChecks(LintFixture):
    def test_hardcoded_metainfo_install_fails(self):
        # red: opencode-desktop-bin 2.6.7 dropped the metainfo XML
        spec = self.spec_with(extra="""
%install
install -Dpm644 usr/share/metainfo/ai.opencode.desktop.metainfo.xml \\
  %{buildroot}%{_datadir}/metainfo/ai.opencode.desktop.metainfo.xml
""")
        self.assertTrue(has_fail(lint.check_optional_upstream_metadata(spec),
                                 "optional-upstream-metadata"))

    def test_unguarded_electron_notices_fails(self):
        spec = self.spec_with(extra="""
%install
cp -a opt/OpenCode/LICENSE.electron.txt opt/OpenCode/LICENSES.chromium.html .
%files
%license LICENSE LICENSE.electron.txt LICENSES.chromium.html
""")
        findings = lint.check_optional_upstream_metadata(spec)
        self.assertGreaterEqual(len(findings), 2)
        self.assertTrue(has_fail(findings, "optional-upstream-metadata"))

    def test_optional_metadata_loops_ok(self):
        spec = self.spec_with(extra="""
%install
: > %{_builddir}/%{name}-files.txt
for meta in usr/share/metainfo/*.metainfo.xml; do
  [ -f "$meta" ] || continue
  install -Dpm644 "$meta" "%{buildroot}%{_datadir}/metainfo/${meta##*/}"
  echo "%{_datadir}/metainfo/${meta##*/}" >> %{_builddir}/%{name}-files.txt
done
for lic in LICENSE.electron.txt LICENSES.chromium.html; do
  [ -f "opt/OpenCode/$lic" ] || continue
  install -Dpm644 "opt/OpenCode/$lic" "%{buildroot}%{_datadir}/licenses/%{name}/$lic"
  echo "%{_datadir}/licenses/%{name}/$lic" >> %{_builddir}/%{name}-files.txt
done
%files -f %{_builddir}/%{name}-files.txt
%license LICENSE
""")
        self.assertEqual(lint.check_optional_upstream_metadata(spec), [])


class VendoredGitRevChecks(LintFixture):
    def test_pinned_git_source_without_guard_fails(self):
        # red: wordcraft 0.21.0 — Cargo.lock can move the harfbuzz pin while
        # the Source keeps compiling the old tree
        spec = self.spec_with(extra="""
%global t_rev f32ed1e548eaa8852bff47e49a90629a013a2faa
Source2:        t-%{t_rev}.tar.gz
""")
        codes_ = codes(lint.check_vendored_git_rev_guard(spec))
        self.assertIn("vendored-git-rev-drift", codes_)
        self.assertIn("vendored-git-path-repair", codes_)

    def test_pinned_git_source_with_guard_and_repair_ok(self):
        spec = self.spec_with(extra="""
%global t_rev f32ed1e548eaa8852bff47e49a90629a013a2faa
Source2:        t-%{t_rev}.tar.gz
%prep
grep -qF "rev=%{t_rev}" Cargo.lock || exit 1
ln -s t-%{t_rev}/src src
""")
        self.assertEqual(lint.check_vendored_git_rev_guard(spec), [])


class VendorPinChecks(LintFixture):
    def test_pin_drift_between_spec_and_fetch_fails(self):
        spec = self.spec_with(
            extra="Source1: wheels.tar.zst\nBuildRequires: setuptools==70.0\n",
            files={"fetch.sh": "#!/bin/sh\npip download 'setuptools==69.0' -d wheels/\n"})
        self.assertTrue(has_fail(lint.check_vendor_pin_drift(spec), "vendor-pin-drift"))

    def test_pins_in_sync_ok(self):
        spec = self.spec_with(
            extra="Source1: wheels.tar.zst\nBuildRequires: setuptools==70.0\n",
            files={"fetch.sh": "#!/bin/sh\npip download 'setuptools==70.0' -d wheels/\n"})
        self.assertEqual(lint.check_vendor_pin_drift(spec), [])
