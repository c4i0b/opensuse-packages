Name:           fish-abbreviation-tips
Version:        0.7.0
Release:        0
Summary:        Help you remember your fish abbreviations and aliases
License:        MIT
URL:            https://github.com/gazorby/fish-abbreviation-tips
Source0:        fish-abbreviation-tips-%{version}.tar.gz
BuildArch:      noarch

Requires:       fish

%description
Helps you remember your fish abbreviations and aliases: after you use an
abbreviation, a tip showing the underlying command is displayed for a few
seconds so the full syntax eventually sticks.

%prep
%setup -q -n fish-abbreviation-tips-%{version}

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
%license LICENSE
%doc README.md
%dir %{_datadir}/fish

%changelog
