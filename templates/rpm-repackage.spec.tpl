# Template: upstream-RPM repackage (-bin package; validated by packages/pear-desktop-bin).
# Model: NOT a source compile — Source0 is the official upstream x86_64 RPM;
# %prep unpacks it with rpm2archive and %install re-bundles the payload under
# %_libdir with a wrapper in %_bindir.
#
# OBS fetches the RPMs server-side via _service download_url entries shaped
# like (RPM + license, filenames must match the spec's sources):
#   <service name="download_url">
#     <param name="protocol">https</param>
#     <param name="host">github.com</param>
#     <param name="path">/OWNER/REPO/releases/download/v__VERSION__/NAME-__VERSION__.x86_64.rpm</param>
#     <param name="filename">NAME-__VERSION__.x86_64.rpm</param>
#   </service>
# Dropping an arch from a multi-arch _service? Remove the whole <service>
# block — a leftover protocol/host-only stub breaks the source-service stage
# (linter red: service-download-url).
# Never commit the RPMs (gitignored); a per-package fetch.sh curls them for
# local pre-flight builds.
#
# Invariants (each one has a red behind it):
# - Stripping corrupts the embedded Electron snapshot -> strip + debug off.
# - The bundled Electron tree must not leak into rpm provides/requires ->
#   __provides_exclude_from / __requires_exclude_from on %_libdir/__NAME__.
# - OBS check-filelist FAILs on unowned hicolor dirs -> %dir lines in %files.
# - Upstream churns optional metadata (metainfo, electron-builder notices,
#   desktop files): install only what is present and build %files from a
#   generated file list seeded with the wrapper (linter red:
#   optional-upstream-metadata; empty -f lists break rpmbuild).
# - If upstream's bundled executable is a symlink into an external CLI,
#   relocating the bundle to %{_libdir} breaks its relative target and
#   OBS brp-25-symlink fails on the dangling link (opencode-desktop-bin
#   2.6.7). Drop the link and exec the CLI directly from the wrapper;
#   Requires: the CLI package (do not BuildRequires it: slowroll's
#   package may be unresolvable, e.g. opencode's opentui pin).
# - Changelog lives in <name>.changes (OBS merges it), %changelog stays empty.
%define debug_package %{nil}
%global __strip /bin/true

%global __provides_exclude_from ^%{_libdir}/__NAME__/.*$
%global __requires_exclude_from ^%{_libdir}/__NAME__/.*$

ExclusiveArch:  x86_64

Name:           __NAME__
Version:        __VERSION__
Release:        0
Summary:        __SUMMARY__

License:        __LICENSE__
URL:            __URL__
Source0:        https://github.com/__OWNER_REPO__/releases/download/v%{version}/__RPMBASE__-%{version}.x86_64.rpm
Source1:        https://raw.githubusercontent.com/__OWNER_REPO__/v%{version}/license

# rpm2archive streams the payload as a tarball (libarchive/bsdtar cannot
# parse the RPMv4 containers electron-builder ships in new releases)
BuildRequires:  rpm
BuildRequires:  desktop-file-utils

# Host libs the bundled Electron dlopen()s: their requires are excluded with
# the bundle, so declare them here (rpmlintrc: explicit-lib-dependency).
Requires:       gtk3
Requires:       nss
Requires:       libsecret
Requires:       alsa-lib
Requires:       libXScrnSaver

%description
__DESCRIPTION__

%prep
%setup -T -q -c
rpm2archive %{SOURCE0} > payload.tgz
tar -xzf payload.tgz

%build

%install
appdir=%{buildroot}%{_libdir}/__NAME__
install -d "$appdir"
cp -a __PAYLOAD_DIR__/. "$appdir"/
rm -f "$appdir"/resources/app-update.yml

install -d %{buildroot}%{_bindir}
cat > %{buildroot}%{_bindir}/__NAME__ <<EOF
#!/bin/sh
exec %{_libdir}/__NAME__/__BIN__ "\$@"
EOF
chmod 755 %{buildroot}%{_bindir}/__NAME__

# rpm rejects an empty -f list; seed it with the wrapper we always install
filelist=%{_builddir}/%{name}-files.txt
: > "$filelist"
echo "%{_bindir}/__NAME__" >> "$filelist"

# Upstream desktop Exec points into the bundle; rewrite to our wrapper and
# keep upstream file names (they follow the app id and changed in the past)
for desktop in usr/share/applications/*.desktop; do
  sed -i 's|^Exec=.*|Exec=__NAME__ %U|' "$desktop"
  install -Dpm644 "$desktop" "%{buildroot}%{_datadir}/applications/${desktop##*/}"
done

for png in usr/share/icons/hicolor/*/apps/*.png; do
  install -Dpm644 "$png" "%{buildroot}%{_datadir}/icons/hicolor/${png#*hicolor/}"
done

# Upstream churns optional payload metadata: ship what is present
for meta in usr/share/metainfo/*.metainfo.xml; do
  [ -f "$meta" ] || continue
  install -Dpm644 "$meta" "%{buildroot}%{_datadir}/metainfo/${meta##*/}"
  echo "%{_datadir}/metainfo/${meta##*/}" >> "$filelist"
done
for lic in LICENSE.electron.txt LICENSES.chromium.html; do
  [ -f "__PAYLOAD_DIR__/$lic" ] || continue
  install -Dpm644 "__PAYLOAD_DIR__/$lic" "%{buildroot}%{_datadir}/licenses/%{name}/$lic"
  echo "%{_datadir}/licenses/%{name}/$lic" >> "$filelist"
done

install -pm644 %{SOURCE1} LICENSE

%check
desktop-file-validate %{buildroot}%{_datadir}/applications/*.desktop

%files -f %{_builddir}/%{name}-files.txt
%license LICENSE
%{_libdir}/__NAME__/
%{_datadir}/applications/*.desktop
%dir %{_datadir}/icons/hicolor
%dir %{_datadir}/icons/hicolor/*
%dir %{_datadir}/icons/hicolor/*/apps
%{_datadir}/icons/hicolor/*/apps/*.png

%changelog
