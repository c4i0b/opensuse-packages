# No upstream tags/releases: version is a pinned commit snapshot (manual bumps).
Name:           fish-hydro
Version:        2026.02.23
Release:        0
Summary:        Fast async git prompt for fish (hydro)
License:        MIT
URL:            https://github.com/jorgebucaran/hydro
Source0:        fish-hydro-%{version}.tar.gz
BuildArch:      noarch

Requires:       fish

# Mutually exclusive with other prompts: they all own
# vendor_functions.d/fish_prompt.fish, and only one prompt can.
Provides:       fish-prompt = %{version}-%{release}
Conflicts:      fish-prompt

%description
Fast async git prompt for fish: hydro renders the prompt in the
background so interactive sessions never block on git status.

%prep
%setup -q -n hydro-f130b55ee3eaf099eccf588e2a62e5447068d120

%build

%install
install_vendor() {
  # $2: vendor subdir; conf.d already ends in .d, the others do not
  [ -d "$1" ] || return 0
  for f in "$1"/*.fish; do
    install -Dpm644 "$f" "%{buildroot}%{_datadir}/fish/vendor_$2/$(basename "$f")"
  done
}
install_vendor conf.d conf.d
install_vendor functions functions.d
install_vendor completions completions.d

# upstream drops vendor dirs between releases (autopair 2.1.0 ships only
# conf.d): derive the packaged file list from what %install actually placed
# in the buildroot instead of globbing dirs that may be gone
filelist=%{_builddir}/%{name}-files.txt
fishdir=%{buildroot}%{_datadir}/fish
[ -d "$fishdir" ] || { echo "error: upstream ships no fish files" >&2; exit 1; }
find "$fishdir" -mindepth 1 | sort | while IFS= read -r path; do
  rel="${path#%{buildroot}}"
  if [ -d "$path" ]; then echo "%dir $rel"; else echo "$rel"; fi
done > "$filelist"
[ -s "$filelist" ] || { echo "error: upstream ships no fish files" >&2; exit 1; }

%files -f %{_builddir}/%{name}-files.txt
%license LICENSE.md
%doc README.md
%dir %{_datadir}/fish

%changelog
