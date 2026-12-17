#!/usr/bin/env python3
"""Generate a repeatable footprint for public repositories owned or contributed to."""
from __future__ import annotations

import concurrent.futures
import datetime as dt
import json
from html import escape as escape_html
import os
import re
import subprocess
import tempfile
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path, PurePosixPath

OWNER = os.environ.get("GITHUB_OWNER", "VireonNoctis")
TOKEN = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
README_PATH = Path(os.environ.get("README_PATH", "README.md"))
STATS_JSON_PATH = Path(os.environ.get("STATS_JSON_PATH", "code-stats.json"))
STATS_SVG_PATH = Path(os.environ.get("STATS_SVG_PATH", "assets/profile/stats.svg"))
REPO_CONFIG_PATH = Path(os.environ.get("REPO_CONFIG_PATH", ".github/code_stats_repositories.json"))
START = "<!-- AUTO-CODE-STATS:START -->"
END = "<!-- AUTO-CODE-STATS:END -->"
API = "https://api.github.com"
MAX_FILE_BYTES = 1_000_000
MAX_OWNED_REPOSITORIES = 100
MAX_AUTO_DISCOVERED_REPOSITORIES = 15
MAX_TOTAL_REPOSITORIES = 120
REPO_SLUG = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
EXCLUDED_DIRS = {
    ".git", ".next", ".nuxt", ".turbo", ".cache", ".venv", "venv",
    "node_modules", "vendor", "dist", "build", "out", "target", "coverage",
    "__pycache__", "Pods", "DerivedData", "storybook-static", "playwright-report",
    "test-results", "generated", "third_party", "third-party", "site-packages",
}
EXCLUDED_NAMES = {
    "package-lock.json", "pnpm-lock.yaml", "yarn.lock", "bun.lock", "bun.lockb",
    "cargo.lock", "gemfile.lock", "pipfile.lock", "poetry.lock", "uv.lock",
    "composer.lock", "go.sum",
}
TEXT_EXTENSIONS = {
    ".py", ".pyi", ".rs", ".go", ".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs",
    ".java", ".kt", ".kts", ".swift", ".rb", ".php", ".cs", ".cpp", ".cc",
    ".cxx", ".c", ".h", ".hpp", ".hh", ".sh", ".bash", ".zsh", ".ps1", ".bat",
    ".cmd", ".html", ".htm", ".css", ".scss", ".sass", ".less", ".svelte",
    ".vue", ".astro", ".md", ".mdx", ".rst", ".txt", ".json", ".jsonc",
    ".json5", ".yaml", ".yml", ".toml", ".ini", ".cfg", ".conf", ".sql",
    ".graphql", ".gql", ".proto", ".xml", ".svg", ".properties", ".gradle",
    ".r", ".lua", ".pl", ".ex", ".exs", ".erl", ".hrl", ".clj", ".cljs",
    ".cljc", ".scala", ".sc", ".dart", ".m", ".mm", ".vb", ".fs", ".fsx",
    ".xaml", ".tf", ".hcl", ".nix", ".ipynb", ".mod", ".make",
}
TEXT_FILENAMES = {
    "readme", "license", "copying", "dockerfile", "makefile", "justfile",
    "procfile", ".gitignore", ".gitattributes", ".dockerignore", ".editorconfig",
    ".env.example", ".npmrc", ".gitmodules", ".prettierrc", ".eslintrc",
}
WORD_PATTERN = re.compile(r"\S+")
LANGUAGE_BY_EXTENSION = {
    ".rs": "Rust", ".ts": "TypeScript", ".tsx": "TypeScript", ".mts": "TypeScript", ".cts": "TypeScript",
    ".js": "JavaScript", ".jsx": "JavaScript", ".mjs": "JavaScript", ".cjs": "JavaScript",
    ".py": "Python", ".pyi": "Python", ".go": "Go", ".kt": "Kotlin", ".kts": "Kotlin",
    ".java": "Java", ".rb": "Ruby", ".r": "R", ".lua": "Lua", ".swift": "Swift", ".dart": "Dart",
    ".cpp": "C++", ".cc": "C++", ".cxx": "C++", ".hpp": "C++", ".hh": "C++", ".h": "C/C++ header", ".c": "C",
    ".php": "PHP", ".cs": "C#", ".vb": "Visual Basic", ".fs": "F#", ".fsx": "F#",
    ".css": "CSS", ".scss": "SCSS", ".sass": "SCSS", ".less": "Less",
    ".html": "HTML", ".htm": "HTML", ".svelte": "Svelte", ".vue": "Vue", ".astro": "Astro",
    ".json": "JSON", ".jsonc": "JSONC", ".json5": "JSON5", ".yaml": "YAML", ".yml": "YAML",
    ".toml": "TOML", ".ini": "INI / config", ".cfg": "INI / config", ".conf": "Config",
    ".sql": "SQL", ".graphql": "GraphQL", ".gql": "GraphQL", ".proto": "Protocol Buffers",
    ".xml": "XML", ".svg": "SVG", ".xaml": "XAML", ".properties": "Properties",
    ".sh": "Shell", ".bash": "Shell", ".zsh": "Shell", ".ps1": "PowerShell", ".bat": "Batch", ".cmd": "Batch",
    ".md": "Markdown", ".mdx": "MDX", ".rst": "reStructuredText", ".txt": "Plain text",
    ".tf": "Terraform (HCL)", ".hcl": "HCL", ".nix": "Nix", ".ipynb": "Jupyter Notebook",
    ".ex": "Elixir", ".exs": "Elixir", ".erl": "Erlang", ".hrl": "Erlang",
    ".clj": "Clojure", ".cljs": "ClojureScript", ".cljc": "Clojure", ".scala": "Scala", ".sc": "Scala",
    ".pl": "Perl", ".m": "Objective-C", ".mm": "Objective-C++", ".make": "Makefile", ".gradle": "Gradle",
    ".mod": "Go module",
}
LANGUAGE_BY_FILENAME = {
    "readme": "Markdown", "license": "Plain text", "copying": "Plain text",
    "dockerfile": "Dockerfile", "makefile": "Makefile", "justfile": "Justfile",
    "procfile": "Config", ".gitignore": "Git config", ".gitattributes": "Git config",
    ".dockerignore": "Docker config", ".editorconfig": "EditorConfig", ".env.example": "Environment config",
    ".npmrc": "NPM config", ".gitmodules": "Git config", ".prettierrc": "JSON config", ".eslintrc": "JSON config",
}
COUNT_KEYS = ("files", "lines", "nonblankLines", "characters", "words", "stars", "forks")


def request_json(url: str) -> object:
    headers = {
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "vireon-code-footprint",
    }
    if TOKEN:
        headers["Authorization"] = "Bearer " + TOKEN
    request = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.load(response)


def mark_repository(repo: dict, relationship: str, note: str = "", role: str = "") -> dict:
    item = dict(repo)
    item["_stats_relationship"] = relationship
    if note:
        item["_contribution_note"] = note
    item["_contribution_role"] = role or ("Repository owner" if relationship == "owned" else "Contributor")
    return item


def is_scannable_public_repository(repo: dict) -> bool:
    return (
        not repo.get("private")
        and not repo.get("archived")
        and not repo.get("disabled")
        and bool(repo.get("default_branch"))
        and bool(repo.get("clone_url"))
        and bool(repo.get("full_name"))
    )


def owned_public_repositories() -> list[dict]:
    items: list[dict] = []
    for page in range(1, 11):
        query = urllib.parse.urlencode({"per_page": 100, "page": page, "type": "owner", "sort": "updated"})
        batch = request_json(f"{API}/users/{urllib.parse.quote(OWNER)}/repos?{query}")
        if not isinstance(batch, list) or not batch:
            break
        for repo in batch:
            owner = (repo.get("owner") or {}).get("login", "")
            if owner.lower() != OWNER.lower():
                continue
            if repo.get("private") or repo.get("fork") or repo.get("archived") or repo.get("disabled"):
                continue
            if not is_scannable_public_repository(repo):
                continue
            items.append(mark_repository(repo, "owned", "Repository owned by the account."))
        if len(batch) < 100:
            break
    items.sort(key=lambda item: item.get("updated_at", ""), reverse=True)
    return items[:MAX_OWNED_REPOSITORIES]


def configured_contributor_repositories() -> tuple[list[dict], list[str]]:
    if not REPO_CONFIG_PATH.exists():
        print(f"No contributor config found at {REPO_CONFIG_PATH}; using automatic discovery only.")
        return [], []
    try:
        config = json.loads(REPO_CONFIG_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        return [], [f"Contributor config: {type(error).__name__}"]

    configured = config.get("contributorRepositories", []) if isinstance(config, dict) else []
    if not isinstance(configured, list):
        return [], ["Contributor config: contributorRepositories must be a list"]

    items: list[dict] = []
    errors: list[str] = []
    seen: set[str] = set()
    for entry in configured:
        full_name = entry.get("fullName", "") if isinstance(entry, dict) else str(entry)
        note = entry.get("note", "") if isinstance(entry, dict) else ""
        role = entry.get("role", "") if isinstance(entry, dict) else ""
        if not REPO_SLUG.fullmatch(full_name):
            errors.append(f"Invalid configured repository slug: {full_name!r}")
            continue
        key = full_name.lower()
        if key in seen or key.split("/", 1)[0] == OWNER.lower():
            continue
        seen.add(key)
        try:
            owner, name = full_name.split("/", 1)
            repo = request_json(f"{API}/repos/{urllib.parse.quote(owner)}/{urllib.parse.quote(name)}")
            if not isinstance(repo, dict) or not is_scannable_public_repository(repo):
                errors.append(f"{full_name}: repository is private, archived, disabled, or unavailable")
                continue
            items.append(mark_repository(
                repo,
                "contributor",
                str(note).strip() or "Explicitly listed contributor project.",
                str(role).strip() or "Major contributor",
            ))
        except (urllib.error.HTTPError, urllib.error.URLError, TimeoutError, ValueError) as error:
            errors.append(f"{full_name}: {type(error).__name__}")
    return items, errors


def discover_authored_commit_repositories(excluded: set[str]) -> tuple[list[dict], str | None]:
    """Discover public external repositories with commits attributed to the configured GitHub login."""
    discovered: dict[str, dict] = {}
    try:
        for page in range(1, 4):
            query = urllib.parse.urlencode({
                "q": f"author:{OWNER}",
                "per_page": 100,
                "page": page,
                "sort": "committer-date",
                "order": "desc",
            })
            payload = request_json(f"{API}/search/commits?{query}")
            if not isinstance(payload, dict):
                break
            matches = payload.get("items", [])
            if not isinstance(matches, list) or not matches:
                break
            for match in matches:
                repo = match.get("repository") if isinstance(match, dict) else None
                if not isinstance(repo, dict):
                    continue
                full_name = str(repo.get("full_name", ""))
                key = full_name.lower()
                if not REPO_SLUG.fullmatch(full_name) or key in excluded:
                    continue
                if (repo.get("owner") or {}).get("login", "").lower() == OWNER.lower():
                    continue
                if repo.get("private") or repo.get("archived") or repo.get("disabled"):
                    continue
                # Search results normally include the repository's clone URL and default branch.
                if not repo.get("clone_url") or not repo.get("default_branch"):
                    owner, name = full_name.split("/", 1)
                    repo = request_json(f"{API}/repos/{urllib.parse.quote(owner)}/{urllib.parse.quote(name)}")
                if not isinstance(repo, dict) or not is_scannable_public_repository(repo):
                    continue
                discovered[key] = mark_repository(
                    repo,
                    "contributor",
                    f"Public commits attributed to {OWNER} were found by GitHub search.",
                )
                if len(discovered) >= MAX_AUTO_DISCOVERED_REPOSITORIES:
                    break
            if len(discovered) >= MAX_AUTO_DISCOVERED_REPOSITORIES or len(matches) < 100:
                break
    except (urllib.error.HTTPError, urllib.error.URLError, TimeoutError, ValueError, KeyError) as error:
        # Manual contributor entries remain effective even if search is throttled or unavailable.
        return list(discovered.values()), f"{type(error).__name__}: automatic contributor discovery was incomplete"
    return list(discovered.values()), None


def collect_repositories() -> tuple[list[dict], list[str], str | None]:
    owned = owned_public_repositories()
    owned_keys = {str(repo["full_name"]).lower() for repo in owned}
    configured, config_errors = configured_contributor_repositories()
    excluded = owned_keys | {str(repo["full_name"]).lower() for repo in configured}
    discovered, discovery_warning = discover_authored_commit_repositories(excluded)
    candidates = owned + configured + discovered

    # Deduplicate by full repository name, preferring an owned or explicitly configured entry.
    unique: dict[str, dict] = {}
    for repo in candidates:
        key = str(repo.get("full_name", "")).lower()
        if not key:
            continue
        if key not in unique or (
            unique[key].get("_stats_relationship") != "owned"
            and repo.get("_contribution_note", "").startswith("Explicitly listed")
        ):
            unique[key] = repo
    result = list(unique.values())[:MAX_TOTAL_REPOSITORIES]
    return result, config_errors, discovery_warning


def include_path(raw_path: str) -> bool:
    path = PurePosixPath(raw_path)
    if any(part in EXCLUDED_DIRS for part in path.parts[:-1]):
        return False
    name = path.name.lower()
    if name in EXCLUDED_NAMES or name.endswith((".min.js", ".min.css", ".map", ".snap", ".lock", ".sum")):
        return False
    if name in TEXT_FILENAMES:
        return True
    return path.suffix.lower() in TEXT_EXTENSIONS


def language_for_path(raw_path: str) -> str:
    path = PurePosixPath(raw_path)
    filename = path.name.lower()
    if filename in LANGUAGE_BY_FILENAME:
        return LANGUAGE_BY_FILENAME[filename]
    return LANGUAGE_BY_EXTENSION.get(path.suffix.lower(), "Other text/config")


def detect_frameworks(repo_dir: Path) -> list[str]:
    """Detect frameworks from committed package manifests, independently of source languages."""
    package_labels = {
        "next": "Next.js",
        "react": "React",
        "svelte": "Svelte",
        "vue": "Vue",
        "@angular/core": "Angular",
        "astro": "Astro",
        "three": "Three.js",
    }
    detected: set[str] = set()
    for current, directories, filenames in os.walk(repo_dir):
        directories[:] = [name for name in directories if name not in EXCLUDED_DIRS]
        if "package.json" not in filenames:
            continue
        manifest_path = Path(current) / "package.json"
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError, UnicodeDecodeError):
            continue
        if not isinstance(manifest, dict):
            continue
        dependencies: dict[str, object] = {}
        for section in ("dependencies", "devDependencies", "optionalDependencies", "peerDependencies"):
            values = manifest.get(section, {})
            if isinstance(values, dict):
                dependencies.update(values)
        for package_name, label in package_labels.items():
            if package_name in dependencies:
                detected.add(label)
    return sorted(detected)


def count_worktree(repo_dir: Path) -> dict:
    result = subprocess.run(
        ["git", "-C", str(repo_dir), "ls-files", "-z"],
        check=True, capture_output=True, timeout=30,
    )
    counts = {"files": 0, "lines": 0, "nonblankLines": 0, "characters": 0, "words": 0}
    language_counts: dict[str, dict[str, int | str]] = {}
    for encoded_path in result.stdout.split(b"\0"):
        if not encoded_path:
            continue
        relative = os.fsdecode(encoded_path)
        if not include_path(relative):
            continue
        file_path = repo_dir.joinpath(*PurePosixPath(relative).parts)
        try:
            if file_path.is_symlink() or not file_path.is_file():
                continue
            if file_path.stat().st_size > MAX_FILE_BYTES:
                continue
            raw = file_path.read_bytes()
            if b"\0" in raw:
                continue
            text = raw.decode("utf-8-sig")
        except (OSError, UnicodeError):
            continue
        normalized = text.replace("\r\n", "\n").replace("\r", "\n")
        lines = normalized.splitlines()
        file_counts = {
            "files": 1,
            "lines": len(lines),
            "nonblankLines": sum(1 for line in lines if line.strip()),
            "characters": sum(len(line) for line in lines),
            "words": len(WORD_PATTERN.findall(normalized)),
        }
        for key, value in file_counts.items():
            counts[key] += value
        language = language_for_path(relative)
        bucket = language_counts.setdefault(language, {
            "language": language, "files": 0, "lines": 0, "nonblankLines": 0, "characters": 0, "words": 0,
        })
        for key, value in file_counts.items():
            bucket[key] = int(bucket[key]) + value

    languages = sorted(
        language_counts.values(),
        key=lambda item: (int(item["lines"]), int(item["characters"])),
        reverse=True,
    )
    return {**counts, "languages": languages}


def scan_repository(repo: dict, root: Path) -> tuple[dict | None, str | None]:
    full_name = str(repo.get("full_name", repo.get("name", "repository")))
    branch = str(repo.get("default_branch", ""))
    destination_name = re.sub(r"[^A-Za-z0-9_.-]", "_", full_name.replace("/", "--"))
    destination = root / destination_name
    clone_url = str(repo.get("clone_url", ""))
    try:
        subprocess.run(
            ["git", "clone", "--quiet", "--depth=1", "--single-branch", "--branch", branch, clone_url, str(destination)],
            check=True, capture_output=True, timeout=120,
        )
        counts = count_worktree(destination)
        return ({
            "name": str(repo.get("name", full_name.split("/")[-1])),
            "fullName": full_name,
            "url": str(repo.get("html_url", "")),
            "branch": branch,
            "relationship": repo.get("_stats_relationship", "owned"),
            "role": repo.get("_contribution_role", "Repository owner" if repo.get("_stats_relationship", "owned") == "owned" else "Contributor"),
            "contributionNote": repo.get("_contribution_note", ""),
            "frameworks": detect_frameworks(destination),
            **counts,
            "stars": int(repo.get("stargazers_count") or 0),
            "forks": int(repo.get("forks_count") or 0),
        }, None)
    except (OSError, subprocess.SubprocessError) as error:
        return (None, f"{full_name}: {type(error).__name__}")


def sum_counts(repositories: list[dict]) -> dict[str, int]:
    return {key: sum(int(item.get(key, 0)) for item in repositories) for key in COUNT_KEYS}


def aggregate_languages(repositories: list[dict]) -> list[dict]:
    totals: dict[str, dict[str, int | str]] = {}
    for repo in repositories:
        for language in repo.get("languages", []):
            name = str(language.get("language", "Other text/config"))
            bucket = totals.setdefault(name, {
                "language": name, "files": 0, "lines": 0, "nonblankLines": 0, "characters": 0, "words": 0,
            })
            for key in ("files", "lines", "nonblankLines", "characters", "words"):
                bucket[key] = int(bucket[key]) + int(language.get(key, 0))
    return sorted(totals.values(), key=lambda item: (int(item["lines"]), int(item["characters"])), reverse=True)


def load_manual_project_estimates() -> list[dict]:
    try:
        config = json.loads(REPO_CONFIG_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []
    estimates = config.get("manualProjectEstimates", []) if isinstance(config, dict) else []
    if not isinstance(estimates, list):
        return []
    valid: list[dict] = []
    for estimate in estimates:
        if not isinstance(estimate, dict) or not isinstance(estimate.get("areas"), list):
            continue
        areas = []
        for area in estimate["areas"]:
            if not isinstance(area, dict):
                continue
            try:
                line_count = int(area.get("lines"))
            except (TypeError, ValueError):
                continue
            if line_count < 0:
                continue
            normalized_area = {
                "name": str(area.get("name", "Unnamed area")),
                "stack": str(area.get("stack", "Unspecified")),
                "lines": line_count,
            }
            try:
                chars_per_line = int(area.get("estimatedCharactersPerLine"))
            except (TypeError, ValueError):
                chars_per_line = -1
            if chars_per_line >= 0:
                normalized_area["estimatedCharactersPerLine"] = chars_per_line
                normalized_area["characters"] = line_count * chars_per_line
            areas.append(normalized_area)
        if areas:
            valid.append({
                "id": str(estimate.get("id", "manual-estimate")),
                "name": str(estimate.get("name", "Unpublished project")),
                "url": str(estimate.get("url", "")),
                "classification": str(estimate.get("classification", "User-provided estimate; not scanned automatically.")),
                "areas": areas,
            })
    return valid


def number(value: int) -> str:
    return f"{value:,}"


def markdown_cell(value: object) -> str:
    return " ".join(str(value or "").replace("|", r"\|").split())



def build_readme_block(stats: dict) -> str:
    """Keep the live stats display in one generated SVG."""
    return "\n".join([
        '<div align="center">',
        '  <img src="assets/profile/stats.svg" width="100%" alt="GitHub statistics" />',
        '</div>',
    ])


def graphql_request(query: str, variables: dict) -> dict:
    """Execute an authenticated GitHub GraphQL request."""
    if not TOKEN:
        raise RuntimeError("GitHub token is not configured")
    payload = json.dumps({"query": query, "variables": variables}).encode("utf-8")
    request = urllib.request.Request(
        f"{API}/graphql",
        data=payload,
        headers={
            "Accept": "application/vnd.github+json",
            "Content-Type": "application/json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "vireon-profile-stats",
            "Authorization": "Bearer " + TOKEN,
        },
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        result = json.load(response)
    if result.get("errors"):
        message = result["errors"][0].get("message", "Unknown GraphQL error")
        raise RuntimeError(f"GitHub GraphQL request failed: {message}")
    data = result.get("data")
    if not isinstance(data, dict):
        raise RuntimeError("GitHub GraphQL response did not contain data")
    return data


def calculate_contribution_streaks(
    contribution_days: list[dict],
    today: dt.date | None = None,
) -> dict[str, int]:
    """Calculate current and longest consecutive days with at least one contribution."""
    today = today or dt.datetime.now(dt.timezone.utc).date()
    active_days = {
        dt.date.fromisoformat(str(day["date"]))
        for day in contribution_days
        if int(day.get("contributionCount", 0)) > 0
    }
    if not active_days:
        return {"currentStreakDays": 0, "longestStreakDays": 0}

    current_anchor = today if today in active_days else today - dt.timedelta(days=1)
    current = 0
    cursor = current_anchor
    while cursor in active_days:
        current += 1
        cursor -= dt.timedelta(days=1)

    longest = 0
    run = 0
    previous = None
    for contribution_date in sorted(active_days):
        if previous is not None and contribution_date == previous + dt.timedelta(days=1):
            run += 1
        else:
            run = 1
        longest = max(longest, run)
        previous = contribution_date

    return {"currentStreakDays": current, "longestStreakDays": longest}


def collect_github_activity() -> dict:
    """Collect all-time GitHub-recognized commits and contribution-calendar streaks."""
    profile_query = """
        query ProfileCreatedAt($login: String!) {
          user(login: $login) {
            createdAt
          }
        }
    """
    profile_data = graphql_request(profile_query, {"login": OWNER})
    user = profile_data.get("user")
    if not isinstance(user, dict) or not user.get("createdAt"):
        raise RuntimeError(f"GitHub user {OWNER} was not found")

    created_at = dt.datetime.fromisoformat(str(user["createdAt"]).replace("Z", "+00:00"))
    today = dt.datetime.now(dt.timezone.utc).date()
    start_date = created_at.date()
    commit_total = 0
    contribution_days: list[dict] = []

    contribution_query = """
        query ProfileContributions($login: String!, $from: DateTime!, $to: DateTime!) {
          user(login: $login) {
            contributionsCollection(from: $from, to: $to) {
              totalCommitContributions
              contributionCalendar {
                weeks {
                  contributionDays {
                    date
                    contributionCount
                  }
                }
              }
            }
          }
        }
    """

    # GitHub limits a contributionsCollection time range to one year.
    # Use non-overlapping 365-day windows to cover the account's full history.
    while start_date <= today:
        end_date = min(start_date + dt.timedelta(days=364), today)
        start_at = dt.datetime.combine(start_date, dt.time.min, tzinfo=dt.timezone.utc)
        end_at = dt.datetime.combine(
            end_date,
            dt.time(23, 59, 59),
            tzinfo=dt.timezone.utc,
        )
        data = graphql_request(
            contribution_query,
            {
                "login": OWNER,
                "from": start_at.isoformat(timespec="seconds").replace("+00:00", "Z"),
                "to": end_at.isoformat(timespec="seconds").replace("+00:00", "Z"),
            },
        )
        account = data.get("user")
        if not isinstance(account, dict):
            raise RuntimeError(f"GitHub user {OWNER} was not found while reading contributions")
        collection = account.get("contributionsCollection") or {}
        commit_total += int(collection.get("totalCommitContributions", 0))
        calendar = collection.get("contributionCalendar") or {}
        for week in calendar.get("weeks", []):
            contribution_days.extend(week.get("contributionDays", []))
        start_date = end_date + dt.timedelta(days=1)

    return {
        "available": True,
        "totalCommits": commit_total,
        **calculate_contribution_streaks(contribution_days, today),
        "streakBasis": "GitHub contribution calendar",
    }


def build_stats_svg(stats: dict) -> str:
    """Render the profile's daily monochrome activity and language panel."""
    totals = stats.get("totals", {})
    activity = stats.get("githubActivity", {})
    activity_available = bool(activity.get("available"))

    def activity_value(key: str) -> str:
        value = activity.get(key)
        if not activity_available or value is None:
            return "—"
        return number(int(value))

    ignored_languages = {
        "Markdown", "Plain text", "JSON", "JSONC", "JSON5", "YAML",
        "TOML", "INI / config", "Config", "XML", "SVG", "Properties",
        "Other text/config", "Jupyter Notebook",
    }
    languages = [
        item for item in stats.get("languages", [])
        if item.get("language") not in ignored_languages and int(item.get("lines", 0)) > 0
    ][:4]
    maximum_lines = max((int(item.get("lines", 0)) for item in languages), default=1)

    language_rows: list[str] = []
    for index, item in enumerate(languages):
        y = 252 + index * 36
        line_count = int(item.get("lines", 0))
        bar_width = max(4, min(640, round((line_count / maximum_lines) * 640 / 4) * 4))
        language_name = escape_html(str(item.get("language", "Unknown")))
        language_rows.extend([
            f'<text x="36" y="{y + 12}" fill="#E8E8E8" font-family="system-ui, sans-serif" font-size="13">{language_name}</text>',
            f'<rect x="256" y="{y}" width="640" height="8" rx="4" fill="#282828"/>',
            f'<rect x="256" y="{y}" width="{bar_width}" height="8" rx="4" fill="#E8E8E8"/>',
            f'<text x="1084" y="{y + 12}" text-anchor="end" fill="#A8A8A8" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" font-size="10">{number(line_count)}</text>',
        ])

    if not language_rows:
        language_rows.append(
            '<text x="36" y="276" fill="#A8A8A8" font-family="system-ui, sans-serif" font-size="13">No language data</text>'
        )

    repository_count = number(int(totals.get("repositories", 0)))
    source_lines = number(int(totals.get("lines", 0)))

    return "\n".join([
        '<svg xmlns="http://www.w3.org/2000/svg" width="1120" height="416" viewBox="0 0 1120 416" role="img" aria-labelledby="profile-stats-title profile-stats-desc">',
        '  <title id="profile-stats-title">GitHub statistics</title>',
        '  <desc id="profile-stats-desc">Total commits, current and longest contribution streaks, and the most used programming languages.</desc>',
        '  <rect x="1" y="1" width="1118" height="414" rx="8" fill="#111111" stroke="#383838" stroke-width="1"/>',
        '  <text x="36" y="36" fill="#A8A8A8" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" font-size="10" letter-spacing="2">GITHUB / ACTIVITY</text>',
        '  <path d="M36 56H1084" stroke="#383838" stroke-width="1"/>',
        '  <path d="M372 76V168M744 76V168" stroke="#383838" stroke-width="1"/>',
        '  <text x="36" y="96" fill="#A8A8A8" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" font-size="10" letter-spacing="1.6">TOTAL COMMITS</text>',
        f'  <text x="36" y="154" fill="#F4F4F4" font-family="system-ui, sans-serif" font-size="46" font-weight="600">{activity_value("totalCommits")}</text>',
        '  <text x="404" y="96" fill="#A8A8A8" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" font-size="10" letter-spacing="1.6">STREAK / DAYS</text>',
        f'  <text x="404" y="154" fill="#F4F4F4" font-family="system-ui, sans-serif" font-size="46" font-weight="600">{activity_value("currentStreakDays")}</text>',
        '  <text x="776" y="96" fill="#A8A8A8" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" font-size="10" letter-spacing="1.6">MAX STREAK / DAYS</text>',
        f'  <text x="776" y="154" fill="#F4F4F4" font-family="system-ui, sans-serif" font-size="46" font-weight="600">{activity_value("longestStreakDays")}</text>',
        '  <path d="M36 192H1084" stroke="#383838" stroke-width="1"/>',
        '  <text x="36" y="228" fill="#A8A8A8" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" font-size="10" letter-spacing="1.6">MOST USED LANGUAGES</text>',
        *[f"  {row}" for row in language_rows],
        '  <path d="M36 392H1084" stroke="#383838" stroke-width="1"/>',
        f'  <text x="36" y="408" fill="#A8A8A8" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" font-size="9" letter-spacing="1.2">REPOSITORIES  {repository_count}</text>',
        f'  <text x="1084" y="408" text-anchor="end" fill="#A8A8A8" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" font-size="9" letter-spacing="1.2">SOURCE LINES  {source_lines}</text>',
        '</svg>',
    ])

def main() -> None:
    if not TOKEN:
        raise SystemExit("GH_TOKEN or GITHUB_TOKEN is required")
    repos, config_errors, discovery_warning = collect_repositories()
    if not repos:
        raise SystemExit("No eligible public repositories were returned; refusing to publish zeroed metrics")

    errors: list[str] = list(config_errors)
    scanned: list[dict] = []
    with tempfile.TemporaryDirectory(prefix="vireon-code-stats-") as temporary:
        root = Path(temporary)
        with concurrent.futures.ThreadPoolExecutor(max_workers=5) as pool:
            futures = [pool.submit(scan_repository, repo, root) for repo in repos]
            for future in concurrent.futures.as_completed(futures):
                result, error = future.result()
                if result:
                    scanned.append(result)
                    print(
                        f"Counted {result['fullName']} ({result['relationship']}): "
                        f"{result['files']} files, {result['lines']} lines"
                    )
                elif error:
                    errors.append(error)
                    print(f"Skipped {error}")

    try:
        github_activity = collect_github_activity()
    except Exception as error:
        github_activity = {
            "available": False,
            "totalCommits": None,
            "currentStreakDays": None,
            "longestStreakDays": None,
        }
        print(f"GitHub activity metrics unavailable: {type(error).__name__}: {error}")

    scanned.sort(key=lambda item: item.get("characters", 0), reverse=True)
    owned_scanned = [item for item in scanned if item.get("relationship") == "owned"]
    contributed_scanned = [item for item in scanned if item.get("relationship") == "contributor"]
    totals = sum_counts(scanned)
    totals["repositories"] = len(scanned)
    totals["ownedRepositories"] = len(owned_scanned)
    totals["contributorRepositories"] = len(contributed_scanned)
    totals["failedRepositories"] = len(errors)

    all_keys = ("files", "lines", "nonblankLines", "characters", "words", "stars", "forks")
    def category_totals(items: list[dict]) -> dict[str, int]:
        result = sum_counts(items)
        result["repositories"] = len(items)
        return result

    stats = {
        "schemaVersion": 4,
        "owner": OWNER,
        "generatedAt": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
        "scope": (
            f"Current default-branch snapshots of eligible public repositories owned by {OWNER} plus public external "
            "repositories explicitly listed as contributor projects or discovered through commits attributed to the "
            "GitHub login. Counts cover tracked text-based source, configuration, and documentation; dependency/build/"
            "generated directories, lockfiles, binary files, and files over 1 MB are excluded. These repository-wide "
            "footprint totals are not line-by-line authorship attribution. Language counts follow tracked file "
            "extensions; detected frameworks are stored separately; manually supplied project estimates are kept separate from repository scans."
        ),
        "discoveryWarning": discovery_warning,
        "totals": totals,
        "ownedTotals": category_totals(owned_scanned),
        "contributedTotals": category_totals(contributed_scanned),
        "languages": aggregate_languages(scanned),
        "githubActivity": github_activity,
        "manualProjectEstimates": load_manual_project_estimates(),
        "repositories": scanned,
        "scanErrors": len(errors),
        "scanErrorDetails": errors,
    }
    STATS_JSON_PATH.write_text(json.dumps(stats, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    STATS_SVG_PATH.parent.mkdir(parents=True, exist_ok=True)
    STATS_SVG_PATH.write_text(build_stats_svg(stats) + "\n", encoding="utf-8", newline="\n")
    if not README_PATH.exists():
        raise SystemExit(f"README not found: {README_PATH}")
    readme = README_PATH.read_text(encoding="utf-8")
    if START not in readme or END not in readme:
        raise SystemExit("README code-stat markers are missing; refusing to overwrite unrelated content")
    before, remainder = readme.split(START, 1)
    _, after = remainder.split(END, 1)
    updated = before + START + "\n" + build_readme_block(stats) + "\n" + END + after
    README_PATH.write_text(updated, encoding="utf-8", newline="\n")
    print(
        f"Published footprint for {totals['repositories']} repositories "
        f"({totals['ownedRepositories']} owned, {totals['contributorRepositories']} contributed); "
        f"{totals['failedRepositories']} scan failures."
    )


if __name__ == "__main__":
    main()
