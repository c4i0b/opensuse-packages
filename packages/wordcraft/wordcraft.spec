# Bin-only crate: do not install sources into the cargo registry
%global cargo_install_lib false

# single definition of the desktop-file id (%install/%check/%files)
%global desktop_id ai.storyteller.%{name}

# OOM red: distro RUSTFLAGS inject debuginfo and the release
# profile uses thin-LTO + codegen-units=1, so one rustc needs >4 GB;
# relax both
%global build_rustflags -Clink-arg=-Wl,-z,relro,-z,now -C codegen-units=16 -C debuginfo=0

# Release profile strips the binary and vendor sources trip the shebang BRP
%global debug_package %{nil}

ExclusiveArch:  x86_64

Name:           wordcraft
Version:        0.21.0
Release:        0
Summary:        Word processor with docx support, track changes and mail merge

License:        MIT OR Apache-2.0
URL:            https://github.com/storytold/wordcraft
Source0:        wordcraft-%{version}.tar.zst
Source1:        vendor.tar.zst
# harfbuzz-subset-sys lives in the upstream repo's rust/ dir and compiles
# ../../src/harfbuzz-subset.cc; cargo vendor flattens the package, so ship
# the enclosing tree pinned to Cargo.lock's rev and repair the path in %prep
%global harfbuzz_rev f32ed1e548eaa8852bff47e49a90629a013a2faa
Source2:        harfbuzz-%{harfbuzz_rev}.tar.gz
Source3:        %{name}.desktop

BuildRequires:  cargo-packaging
BuildRequires:  gcc
# harfbuzz-subset-sys (git patch) compiles C++ via cc-rs, which wants c++
BuildRequires:  gcc-c++
BuildRequires:  desktop-file-utils

# winit/wgpu dlopen these at runtime; Rust binaries declare no auto-deps
Requires:       libX11
Requires:       libXcursor
Requires:       libXi
Requires:       libXrandr
Requires:       libxkbcommon
Requires:       libxkbcommon-x11
Requires:       libwayland-client
Requires:       vulkan-loader

%description
WordCraft is an open-source, pure-Rust word processor with a familiar
workflow: the ribbon, styles, tables, track changes, references and mail
merge. It reads and writes .docx documents and runs natively on Linux.

%prep
%autosetup -p1 -a1
# autosetup honors only the last -a, so the harfbuzz tree is unpacked by hand
tar -xf %{SOURCE2}

# cargo eagerly validates every [patch.crates-io] git entry against its
# source: crates outside the dependency graph are never vendored and the
# offline build dies on them — drop patch lines with no vendor/ crate dir.
# Match the crate's own versioned dir (`<crate>-<digit>`), never a plain
# prefix: `hayro` is not vendored while `hayro-ccitt`/`hayro-syntax` are,
# so `hayro-*` kept the unused patch and cargo aborted (wordcraft 0.20.1).
for crate in $(awk '/^\[patch\.crates-io\]/{f=1;next} /^\[/{f=0} f && /= \{ git/{print $1}' Cargo.toml); do
    compgen -G "vendor/$crate" >/dev/null || compgen -G "vendor/$crate-[0-9]*" >/dev/null || sed -i "/^$crate = { git = /d" Cargo.toml
done

# The vendored harfbuzz-subset-sys still looks for ../../src relative to the
# flattened crate dir (the workspace root here). Make that path resolve to
# the Source2 checkout; editing the crate's build.rs would break cargo's
# checksum. Fail loud if a bump moves the lock pin without updating Source2.
grep -qF "harfbuzz.git?rev=%{harfbuzz_rev}" Cargo.lock \
    || { echo "error: Cargo.lock no longer pins harfbuzz %{harfbuzz_rev}; update harfbuzz_rev" >&2
         exit 1; }
test ! -e src
ln -s harfbuzz-%{harfbuzz_rev}/src src

%build
# zbus-lockstep's validate macro looks for ../xml relative to the crate
# being compiled: in a vendored tree that resolves to the vendored "xml"
# crate (whose extensionless LICENSE panics the macro) instead of
# atspi-common's D-Bus XML dir
for d in vendor/atspi-common-*/xml; do
    [ -d "$d" ] && export LOCKSTEP_XML_PATH="$PWD/$d"
done
export CARGO_PROFILE_RELEASE_LTO=false
export CARGO_PROFILE_RELEASE_CODEGEN_UNITS=16
%{cargo_build} -p %{name}

%install
install -Dpm 0755 target/release/%{name} %{buildroot}%{_bindir}/%{name}

install -Dpm 0644 %{SOURCE3} %{buildroot}%{_datadir}/applications/%{desktop_id}.desktop

# ship whatever sizes upstream provides (they change between releases);
# glob the desktop id, not everything: variant icons (e.g. a -nightly
# PNG) would land unpackaged
for icon in assets/app-icon/hicolor/*/apps/%{desktop_id}.*; do
    install -Dpm 0644 "$icon" "%{buildroot}%{_datadir}/icons/hicolor/${icon#assets/app-icon/hicolor/}"
done

%check
desktop-file-validate %{buildroot}%{_datadir}/applications/%{desktop_id}.desktop

%files
%license LICENSE-APACHE LICENSE-MIT NOTICE
%doc README.md
%{_bindir}/wordcraft
%{_datadir}/applications/%{desktop_id}.desktop
# OBS check-filelist FAILs on unowned hicolor dirs
%dir %{_datadir}/icons/hicolor
%dir %{_datadir}/icons/hicolor/*
%dir %{_datadir}/icons/hicolor/*/apps
%{_datadir}/icons/hicolor/*/apps/%{desktop_id}.*

%changelog
