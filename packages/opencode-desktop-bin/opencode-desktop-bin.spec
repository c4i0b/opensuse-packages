# Electron payload: stripping corrupts the embedded snapshot
%global debug_package %{nil}
%global __strip /bin/true

# Bundled Electron must not leak into rpm provides/requires
%global __provides_exclude_from ^%{_libdir}/opencode-desktop/.*$
%global __requires_exclude_from ^%{_libdir}/opencode-desktop/.*$

ExclusiveArch:  x86_64

Name:           opencode-desktop-bin
Version:        1.19.6
Release:        0
Summary:        Desktop app for OpenCode, the open source AI coding agent (Electron)
License:        MIT
URL:            https://opencode.ai
Source0:        https://github.com/anomalyco/opencode/releases/download/v%{version}/opencode-desktop-linux-x86_64.rpm
Source1:        https://raw.githubusercontent.com/anomalyco/opencode/v%{version}/LICENSE

# rpm2archive streams the payload as a tarball (libarchive/bsdtar cannot
# parse the RPMv4 containers electron-builder ships in new releases)
BuildRequires:  rpm
BuildRequires:  desktop-file-utils

# Host libs the bundled Electron dlopen()s; the bundle's requires are excluded
Requires:       gtk3
Requires:       nss
Requires:       libsecret
Requires:       alsa-lib
Requires:       libXScrnSaver
Recommends:     opencode

# renamed from opencode-desktop (pure upstream prebuilt repackage): the plain name
# is gone from OBS; obsoletes auto-migrate installed systems
Provides:       opencode-desktop = %{version}
Obsoletes:      opencode-desktop <= %{version}

%description
Official desktop application (beta) for OpenCode, the open source AI coding
agent. Bundles its own Electron runtime.

%prep
%setup -T -q -c
rpm2archive %{SOURCE0} > payload.tgz
tar -xzf payload.tgz

%build

%install
appdir=%{buildroot}%{_libdir}/opencode-desktop
install -d "$appdir"
cp -a opt/OpenCode/. "$appdir"/
rm -f "$appdir"/resources/app-update.yml

install -d %{buildroot}%{_bindir}
cat > %{buildroot}%{_bindir}/opencode-desktop <<EOF
#!/bin/sh
exec %{_libdir}/opencode-desktop/ai.opencode.desktop "\$@"
EOF
chmod 755 %{buildroot}%{_bindir}/opencode-desktop

# Upstream desktop Exec points into the bundle; rewrite to our wrapper
sed -i 's|^Exec=.*|Exec=opencode-desktop %U|' usr/share/applications/ai.opencode.desktop.desktop
install -Dpm644 usr/share/applications/ai.opencode.desktop.desktop \
  %{buildroot}%{_datadir}/applications/ai.opencode.desktop.desktop

for png in usr/share/icons/hicolor/*/apps/*.png; do
  install -Dpm644 "$png" "%{buildroot}%{_datadir}/icons/hicolor/${png#*hicolor/}"
done

install -Dpm644 usr/share/metainfo/ai.opencode.desktop.metainfo.xml \
  %{buildroot}%{_datadir}/metainfo/ai.opencode.desktop.metainfo.xml

install -pm644 %{SOURCE1} LICENSE
cp -a opt/OpenCode/LICENSE.electron.txt opt/OpenCode/LICENSES.chromium.html .

%check
desktop-file-validate %{buildroot}%{_datadir}/applications/*.desktop

%files
%license LICENSE LICENSE.electron.txt LICENSES.chromium.html
%{_bindir}/opencode-desktop
%{_libdir}/opencode-desktop/
%{_datadir}/applications/ai.opencode.desktop.desktop
%{_datadir}/metainfo/ai.opencode.desktop.metainfo.xml
%dir %{_datadir}/icons/hicolor
%dir %{_datadir}/icons/hicolor/*
%dir %{_datadir}/icons/hicolor/*/apps
%{_datadir}/icons/hicolor/*/apps/*.png

%changelog
