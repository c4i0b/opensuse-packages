#!/usr/bin/env python3
"""Upstream version resolver for the autoupdate bot.

Reads `packages/<name>/upstream` file paths on stdin (one per line),
resolves each source's latest version, and writes one file per package
into the directory given as argv[1] with the exact TSV contract the
autoupdate orchestration consumes:

    latest\t<pkg>\t<version>[\t<sha>]

The trailing sha field only appears for commit:-tracked packages. GitHub
Actions annotations (::warning / ::notice) go to stdout.

Source forms, parsed by parse_source() into (kind, forge, ident):

    owner/repo            (github) releases, tags fallback
    gitlab:o/r            GitLab releases, tags fallback
    codeberg:o/r          Codeberg (Gitea API) releases, tags fallback
    forgejo:o/r           Forgejo at FORGEJO_API, same as codeberg
    tags:<[forge:]o/r>    newest version-shaped git tag (ls-remote,
                          forge-agnostic, zero API quota)
    commit:<[forge:]o/r>  HEAD commit date as version (YYYY.MM.DD) plus
                          the sha, for upstreams with no releases and no
                          tags; bump also rewrites the _service sha pin
    npm:<package>         npm dist-tag latest

Forge knowledge lives ONLY in the FORGES registry: adding a forge is one
entry, not edits scattered through the dispatch. All parsing lives in
pure functions (unit-tested without network); only the registry's
resolvers and resolve() perform I/O.
"""
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from glob import glob

FORGEJO_HOME = os.environ.get("FORGEJO_HOME", "https://codeberg.org")
FORGEJO_API = os.environ.get("FORGEJO_API", "https://codeberg.org/api/v1")

# a resolvable release must be version-shaped once sanitized; RPM forbids
# '-' in Version (the bump stage replaces [- ] with '.')
TAG_SHAPE = re.compile(r"^[0-9][A-Za-z0-9._+~-]*$")
PREFIXED = re.compile(r"^.+-v([0-9])")
BARE_SOURCE = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")


# ---- pure helpers ---------------------------------------------------------

def normalize(tag):
    """Strip a leading v and keep the version part of component-prefixed
    tags (openai/codex's rust-v0.163.0)."""
    tag = tag.lstrip("v")
    m = PREFIXED.match(tag)
    return m.group(1) + tag[m.end():] if m else tag


def first_version_tag(tags):
    """tags: pass — strict first, prefix-stripped second.

    Strict pass: plain v<version> tags only. Component tags
    (anomalyco/opencode's vscode-v1.0.0) pollute the prefix-stripped
    pass and resolve as downgrades, so they only apply when no plain tag
    exists anywhere in the (version-sorted) list."""
    for t in tags:
        v = t.lstrip("v")
        if TAG_SHAPE.match(v):
            return v
    for t in tags:
        v = PREFIXED.sub(r"\1", t)
        if TAG_SHAPE.match(v):
            return v
    return ""


def json_field(body, pattern):
    """Extract the first JSON string field matching a compact-JSON regex
    (single-line responses; never per-line awk-style parsing)."""
    m = re.search(pattern, body)
    return m.group(1) if m else ""


def parse_source(source):
    """: (kind, forge, ident) with kind in
    {releases, tags, commit, npm, unknown}. The bare owner/repo form is
    GitHub; forge-prefixed forms carry their forge through."""
    for prefix in ("tags:", "commit:", "npm:"):
        if source.startswith(prefix):
            rest = source[len(prefix):]
            if prefix != "npm:":
                forge, ident = split_forge(rest)
                return prefix[:-1], forge, ident
            return "npm", "npm", rest
    if source.startswith(("gitlab:", "codeberg:", "forgejo:")):
        forge, ident = split_forge(source)
        return "releases", forge, ident
    if BARE_SOURCE.match(source):
        return "releases", "github", source
    return "unknown", "", source


def split_forge(rest):
    """: (forge, ident) from an optionally forge-prefixed rest, GitHub
    being the default."""
    for f in ("gitlab", "codeberg", "forgejo"):
        if rest.startswith(f + ":"):
            return f, rest[len(f) + 1:]
    return "github", rest


def date_to_version(date):
    """: YYYY.MM.DD from ISO-8601's leading date, '' otherwise."""
    m = re.match(r"^([0-9]{4}-[0-9]{2}-[0-9]{2})", date or "")
    return m.group(1).replace("-", ".") if m else ""


def parse_github_commit(body):
    """: (sha, version) from a GitHub commit payload, else ("", "")."""
    sha = json_field(body, r'"sha": ?"([0-9a-f]{40})"')
    return sha, date_to_version(json_field(body, r'"([0-9]{4}-[0-9]{2}-[0-9]{2})T'))


def parse_commit_list(body):
    """: (sha, version) from the FIRST element of a commit-list payload
    (GitLab /repository/commits and Gitea /repos/../commits both return
    newest-first arrays), else ("", ""). GitLab's list names the sha
    "id"; Gitea's names it "sha"."""
    sha = json_field(body, r'"(?:sha|id)": ?"([0-9a-f]{40})"')
    date = (json_field(body, r'"committed_date": ?"([^"]*)"')
            or json_field(body, r'"created_at": ?"([^"]*)"')
            or json_field(body, r'"created": ?"([^"]*)"')
            or json_field(body, r'"date": ?"([^"]*)"'))
    return sha, date_to_version(date)


def rpm_version(version):
    """Upstream version -> RPM Version; keep in sync with autoupdate.sh's
    `sed 's/[- ]/./g'` (RPM forbids '-' and spaces in Version)."""
    return version.replace("-", ".").replace(" ", ".")


def spec_version(spec_text):
    """Current Version: of a spec (None when absent)."""
    m = re.search(r"^Version:\s+(\S+)", spec_text, re.MULTILINE)
    return m.group(1) if m else None


def spec_tag(spec_text):
    """The raw upstream tag kept in %global tag by date-tagged packages
    (vinceliuice icon themes): RPM Version is dot-sanitized, the archive
    path still carries the dashed tag."""
    m = re.search(r"^%global\s+tag\s+(\S+)", spec_text, re.MULTILINE)
    return m.group(1) if m else ""


def service_asset_urls(service_xml, old_version, new_version,
                       old_tag="", new_tag="", new_sha=""):
    """download_url paths the bump would actually rewrite, as HTTP URLs.

    Mirrors tools/bump.sh (all old-version occurrences) and
    tools/bump-date-tag.sh (dashed tag in the path, dotted version in the
    filename), plus autoupdate.sh's commit-sha sed. The filename param is
    a local OBS name, not part of the request; tar_scm sources are git
    clones keyed by revision, not release assets, so they have no URL
    whose path changes with the version. Only URLs whose path changed are
    returned: probing an unmodified pinned URL adds noise, not signal."""
    try:
        root = ET.fromstring(service_xml)
    except ET.ParseError:
        return []
    urls = []
    for svc in root.findall("service"):
        if svc.get("name") != "download_url":
            continue
        params = {p.get("name"): (p.text or "") for p in svc.findall("param")}
        path = params.get("path", "")
        if not path.startswith("/"):
            continue
        candidate = path
        # autoupdate.sh only replaces a commit sha when the service still
        # pins an older one: probe only then, never for a version bump of
        # an otherwise sha-pinned source (fish-z, crunch).
        if new_sha:
            m = re.search(r"/archive/([0-9a-f]{7,40})", candidate)
            old_sha = m.group(1) if m else ""
            if old_sha and old_sha != new_sha:
                candidate = candidate.replace(old_sha, new_sha)
        if old_tag and new_tag:
            candidate = candidate.replace(old_tag, new_tag)
        if old_version and new_version and old_version != new_version:
            candidate = candidate.replace(old_version, new_version)
        if candidate == path:
            continue
        proto = params.get("protocol") or "https"
        host = params.get("host") or ""
        url = f"{proto}://{host}{candidate}"
        if url.startswith(("http://", "https://")):
            urls.append(url)
    return list(dict.fromkeys(urls))


def missing_asset(statuses):
    """Only a definitive 404/410 means the candidate asset does not exist.
    Throttled (403/429), disallowed (405), server-side (5xx) and transport
    errors are inconclusive: defer to the normal gate rather than silently
    skipping a real release."""
    return any(status in (404, 410) for status in statuses)


# ---- I/O ------------------------------------------------------------------

def ls_remote_tags(repo_url):
    """Newest-first tag names from git ls-remote (server-side version
    sort; annotated-tag deref ^{} lines skipped)."""
    try:
        out = subprocess.run(
            ["git", "ls-remote", "--tags", "--sort=-v:refname", repo_url],
            capture_output=True, text=True, timeout=120).stdout
    except Exception:
        return []
    return [l.split("refs/tags/", 1)[1] for l in out.splitlines()
            if "refs/tags/" in l and "^{}" not in l]


class Http:
    """GET with the resolver's auth/retry conventions (hiccups must not
    fail the whole run; growing backoff). REQ stats go to the file named
    by RESOLVER_STATS (same TSV the bash rate-summary reads)."""

    def __init__(self):
        self.headers = {
            "github": (("Authorization", "Bearer " + os.environ["GITHUB_TOKEN"]),)
            if os.environ.get("GITHUB_TOKEN") else (),
            "gitlab": (("PRIVATE-TOKEN", os.environ["GITLAB_TOKEN"]),)
            if os.environ.get("GITLAB_TOKEN") else (),
        }

    def _stat(self, pkg, code, attempt, rlrem):
        path = os.environ.get("RESOLVER_STATS")
        if path:
            with open(path, "a") as fh:
                fh.write(f"REQ\t{pkg}\t{code}\t{attempt}\t{rlrem}\n")

    def note(self, line):
        """Append a non-request stat line (ASSET/SKIP spend no API quota)."""
        path = os.environ.get("RESOLVER_STATS")
        if path:
            with open(path, "a") as fh:
                fh.write(line + "\n")

    def head(self, pkg, url):
        """HEAD status of a candidate asset URL, 0 on transport failure.
        No auth headers: release assets redirect to codeload/objects, where
        a token-carried redirect is unreliable. 403/429 are retried with
        Retry-After/exponential backoff; anything else is reported once.
        Only 404/410 are definitive — see missing_asset()."""
        base = float(os.environ.get("RETRY_BASE", "3"))
        for attempt in range(1, 6):
            code, hdrs = 0, {}
            try:
                req = urllib.request.Request(url, method="HEAD")
                with urllib.request.urlopen(req, timeout=60) as r:
                    code, hdrs = r.status, r.headers
            except urllib.error.HTTPError as e:
                code, hdrs = e.code, e.headers or {}
            except Exception as e:  # noqa: BLE001 - transport: inconclusive
                print(f"::notice::[asset] pkg={pkg} transport error: {e}")
            self.note(f"ASSET\t{pkg}\t{code}\t{url}")
            if code in (403, 429) and attempt < 5:
                wait = hdrs.get("retry-after") or base * (1 << (attempt - 1))
                print(f"::notice::[asset] pkg={pkg} status={code} "
                      f"retry={attempt} wait={wait}")
                time.sleep(float(wait))
                continue
            if code not in (200, 404, 410):
                print(f"::notice::[asset] pkg={pkg} status={code} "
                      f"inconclusive url={url}")
            return code
        return 0

    def get(self, url, headers=(), tries=3, pkg="-"):
        """Returns the body, or '' after exhausting retries — the bash
        resolver's contract (a failing endpoint downgrades to a
        per-package warning; it must never kill the whole run; red: a
        releases/latest 404 on a tag-only repo crashed the Bump step
        7 s in, before the tags fallback could run)."""
        last = None
        for attempt in range(1, tries + 1):
            try:
                req = urllib.request.Request(url)
                for k, v in headers:
                    req.add_header(k, v)
                try:
                    with urllib.request.urlopen(req, timeout=60) as r:
                        self._stat(pkg, r.status, attempt,
                                   r.headers.get("x-ratelimit-remaining", "-"))
                        return r.read().decode(errors="replace")
                except urllib.error.HTTPError as e:
                    self._stat(pkg, e.code, attempt,
                               e.headers.get("x-ratelimit-remaining", "-"))
                    if 400 <= e.code < 500 and e.code != 429:
                        return ""  # permanent: no retry can fix it
                    raise
            except Exception as e:
                last = e
        print(f"::warning::{pkg}: giving up on {url} ({last})")
        return ""


def preflight_assets(pkg_dir, pkg, version, sha, http):
    """HEAD-probe the download URLs the bump would fetch before writing the
    resolution. A new release can exist while its spec-named asset does not
    (red: ytm-player 2.2.0 landed ungated on a dead asset). Returns False
    only on a definitive 404/410: skip that package with an annotation and
    a SKIP stat line instead of failing the whole autoupdate run. Missing
    spec/_service is left to validate-packages.py, not guessed here."""
    specs = sorted(glob(os.path.join(pkg_dir, "*.spec")))
    svc = os.path.join(pkg_dir, "_service")
    if not specs or not os.path.isfile(svc):
        return True
    with open(specs[0]) as fh:
        spec_text = fh.read()
    current = spec_version(spec_text)
    candidate = rpm_version(version)
    if not current or candidate == current:
        return True  # no bump, so no asset to preflight
    with open(svc) as fh:
        service_xml = fh.read()
    old_tag = spec_tag(spec_text)
    urls = service_asset_urls(
        service_xml, current, candidate,
        old_tag, version if old_tag else "", sha)
    if not urls:
        return True
    statuses = [http.head(pkg, url) for url in urls]
    if missing_asset(statuses):
        bad = next(url for url, code in zip(urls, statuses)
                   if code in (404, 410))
        http.note(f"SKIP\t{pkg}\t{version}")
        print(f"::warning::[asset-missing] pkg={pkg} version={version} "
              f"current={current} url={bad} "
              "(no compatible release asset; keeping current)")
        return False
    return True


# ---- forge registry -------------------------------------------------------
# Every entry: clone base for tags:, release/tag/commit endpoints for the
# bare forms. Adding a forge = adding one entry here.

FORGES = {
    "github": {
        "base": "https://github.com/{}",
        "auth": lambda h: h.headers["github"],
        "releases": "https://api.github.com/repos/{i}/releases/latest",
        "releases_field": r'"tag_name": ?"([^"]*)"',
        "tags": "https://api.github.com/repos/{i}/tags?per_page=1",
        "tags_field": r'"name": ?"([^"]*)"',
        "commit": "https://api.github.com/repos/{i}/commits/HEAD",
        "parse_commit": parse_github_commit,
    },
    "gitlab": {
        "base": "https://gitlab.com/{}",
        "auth": lambda h: h.headers["gitlab"],
        "releases": "https://gitlab.com/api/v4/projects/{e}/releases",
        "releases_field": r'"tag_name": ?"([^"]*)"',
        "tags": "https://gitlab.com/api/v4/projects/{e}"
                "/repository/tags?per_page=1",
        "tags_field": r'"name": ?"([^"]*)"',
        "commit": "https://gitlab.com/api/v4/projects/{e}"
                  "/repository/commits?per_page=1",
        "parse_commit": parse_commit_list,
    },
    "codeberg": {
        "base": "https://codeberg.org/{}",
        "auth": lambda h: (),
        "releases": "https://codeberg.org/api/v1/repos/{i}/releases?limit=1",
        "releases_field": r'"tag_name": ?"([^"]*)"',
        "tags": "https://codeberg.org/api/v1/repos/{i}/tags?limit=1",
        "tags_field": r'"name": ?"([^"]*)"',
        "commit": "https://codeberg.org/api/v1/repos/{i}/commits?limit=1",
        "parse_commit": parse_commit_list,
    },
    "forgejo": {
        "base": FORGEJO_HOME + "/{}",
        "auth": lambda h: (),
        "releases": FORGEJO_API + "/repos/{i}/releases?limit=1",
        "releases_field": r'"tag_name": ?"([^"]*)"',
        "tags": FORGEJO_API + "/repos/{i}/tags?limit=1",
        "tags_field": r'"name": ?"([^"]*)"',
        "commit": FORGEJO_API + "/repos/{i}/commits?limit=1",
        "parse_commit": parse_commit_list,
    },
}

# URL templates with {i} take the plain ident; {e} takes the forge's
# URL-encoded form (GitLab project paths escape every '/')
ENCODERS = {
    "gitlab": lambda i: i.replace("/", "%2f"),
    "github": lambda i: i,
    "codeberg": lambda i: i,
    "forgejo": lambda i: i,
}


def forge_releases(forge, ident, pkg, http):
    f = FORGES[forge]
    enc = ENCODERS[forge](ident)
    version = json_field(http.get(
        f["releases"].format(i=ident, e=enc), f["auth"](http), pkg=pkg),
        f["releases_field"]).lstrip("v")
    if not version:
        version = json_field(http.get(
            f["tags"].format(i=ident, e=enc), f["auth"](http), pkg=pkg),
            f["tags_field"]).lstrip("v")
        if version and forge == "github":
            print(f"::notice::[tags-fallback] pkg={pkg} source={forge}:{ident} "
                  f"resolved={version} (no releases; the releases endpoint "
                  f"is re-checked every run)")
    return normalize(version) if version else ""


def forge_commit(forge, ident, pkg, http):
    f = FORGES[forge]
    enc = ENCODERS[forge](ident)
    try:
        sha, version = f["parse_commit"](http.get(
            f["commit"].format(i=ident, e=enc), f["auth"](http), pkg=pkg))
    except Exception:
        return "", ""
    return (version, sha) if sha and version else ("", "")


# ---- dispatch -------------------------------------------------------------

def resolve(upstream_file, http):
    pkg = os.path.basename(os.path.dirname(upstream_file))
    source = open(upstream_file).read().strip()
    kind, forge, ident = parse_source(source)

    def w(msg):
        print(f"::warning::{pkg}: {msg}")

    def finish(version, sha=""):
        """Every source form goes through the same asset preflight before
        its TSV line is written: a missing release asset is a per-package
        skip, never a failed run."""
        if not preflight_assets(os.path.dirname(upstream_file), pkg,
                                version, sha, http):
            return None
        return version, sha

    if kind == "unknown":
        w(f"unrecognized upstream source: {source}")
        return None

    if kind == "tags":
        version = first_version_tag(
            ls_remote_tags(FORGES[forge]["base"].format(ident)))
        if not version:
            w(f"could not resolve latest tag of {source}")
            return None
        return finish(version)

    if kind == "commit":
        version, sha = forge_commit(forge, ident, pkg, http)
        if not sha:
            w(f"could not resolve HEAD commit of {forge}:{ident}")
            return None
        return finish(version, sha)

    if kind == "npm":
        slug = ident.replace("/", "%2f")
        version = json_field(http.get(
            f"https://registry.npmjs.org/{slug}/latest", pkg=pkg),
            r'"version": ?"([^"]*)"')
        if version:
            return finish(version)
        w(f"could not resolve latest release of {source}")
        return None

    # releases
    version = forge_releases(forge, ident, pkg, http)
    if version:
        return finish(version)
    w(f"could not resolve latest release of {source}")
    return None


def main():
    resolved_dir = sys.argv[1]
    files = [l.strip() for l in sys.stdin if l.strip()]
    http = Http()
    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(lambda f: (f, resolve(f, http)), files))
    for f, r in results:
        if r is None:
            continue
        pkg = os.path.basename(os.path.dirname(f))
        version, sha = r
        line = f"latest\t{pkg}\t{version}"
        if sha:
            line += f"\t{sha}"
        with open(os.path.join(resolved_dir, pkg), "w") as fh:
            fh.write(line + "\n")


if __name__ == "__main__":
    main()
