"""
ghomb - GitHub issue caching and conversion tool

Licensed under GPLv3 or later
"""

import json
import os
from pathlib import Path
from typing import Optional
from glob import glob

import click
from github import Github, Auth
import jinja2


def get_cache_dir() -> Path:
    """Get the cache directory using XDG_CACHE_HOME or fallback to $HOME/.cache"""
    xdg_cache = os.environ.get("XDG_CACHE_HOME")
    if xdg_cache:
        return Path(xdg_cache) / "ghomb"
    else:
        home = os.environ.get("HOME")
        if not home:
            raise RuntimeError(
                "Neither XDG_CACHE_HOME nor HOME environment variable is set"
            )
        return Path(home) / ".cache" / "ghomb"


@click.group()
def main():
    """GitHub issue caching and conversion tool"""
    pass


@main.command("cache-issues")
@click.argument("project")
@click.option(
    "--limit",
    default=0,
    type=int,
    help="Maximum number of issues to fetch (0 = no limit)",
)
def cache_issues(project: str, limit: int):
    """
    Cache all issues and comments from a GitHub repository.

    PROJECT should be in the format namespace/projectname (e.g., torvalds/linux)
    """
    # Get GitHub token from environment
    token = os.environ.get("GHOMB_GITHUB_TOKEN")
    if not token:
        click.echo("Error: GHOMB_GITHUB_TOKEN environment variable not set", err=True)
        raise click.Abort()

    # Authenticate with GitHub
    auth = Auth.Token(token)
    g = Github(auth=auth)

    try:
        # Get the repository
        repo = g.get_repo(project)

        # Set up base cache directory
        base_cache_dir = get_cache_dir() / project

        click.echo(f"Caching issues from {project}...")

        # Get all issues (sorted by creation date, newest first)
        # Note: In GitHub API, "issues" includes pull requests
        issues = repo.get_issues(state="all", sort="created", direction="desc")

        # Cache each issue
        issue_count = 0
        for issue in issues:
            issue_count += 1

            # Determine prefix and cache directory based on whether this is a pull request or issue
            if issue.pull_request is not None:
                prefix = "mr"
                cache_dir = base_cache_dir / "merge_requests"
            else:
                prefix = "issue"
                cache_dir = base_cache_dir / "issues"

            # Ensure cache directory exists
            cache_dir.mkdir(parents=True, exist_ok=True)

            # Cache the issue itself
            issue_file = cache_dir / f"{prefix}-{issue.number}.json"
            issue_data = {
                "id": issue.id,
                "number": issue.number,
                "title": issue.title,
                "state": issue.state,
                "created_at": issue.created_at.isoformat()
                if issue.created_at
                else None,
                "updated_at": issue.updated_at.isoformat()
                if issue.updated_at
                else None,
                "closed_at": issue.closed_at.isoformat() if issue.closed_at else None,
                "user": {
                    "login": issue.user.login,
                    "id": issue.user.id,
                }
                if issue.user
                else None,
                "body": issue.body,
                "labels": [
                    {"name": label.name, "color": label.color} for label in issue.labels
                ],
                "assignees": [{"login": a.login, "id": a.id} for a in issue.assignees],
                "comments_count": issue.comments,
                "html_url": issue.html_url,
                "is_pull_request": issue.pull_request is not None,
            }

            with issue_file.open("w") as f:
                json.dump(issue_data, f, indent=2)

            # Cache comments for this issue
            _cache_issue_comments(issue, cache_dir, prefix)

            if issue_count % 10 == 0:
                click.echo(f"  Cached {issue_count} issues...")

            # Check if we've reached the limit
            if limit > 0 and issue_count >= limit:
                click.echo(f"Reached limit of {limit} issues")
                break

        click.echo(f"Successfully cached {issue_count} issues from {project}")

    except Exception as e:
        click.echo(f"Error: {e}", err=True)
        raise click.Abort()
    finally:
        g.close()


def _cache_issue_comments(issue, cache_dir: Path, prefix: str):
    """Cache all comments for a given issue or pull request"""
    comments_file = cache_dir / f"{prefix}-{issue.number}-notes.json"

    # Load existing comments if they exist
    existing_comments = {}
    if comments_file.exists():
        with comments_file.open("r") as f:
            existing_data = json.load(f)
            # Create a dict keyed by comment ID for easy lookup
            existing_comments = {c["id"]: c for c in existing_data}

    # Fetch all comments for this issue
    comments = issue.get_comments()

    for comment in comments:
        comment_data = {
            "id": comment.id,
            "created_at": comment.created_at.isoformat()
            if comment.created_at
            else None,
            "updated_at": comment.updated_at.isoformat()
            if comment.updated_at
            else None,
            "user": {
                "login": comment.user.login,
                "id": comment.user.id,
            }
            if comment.user
            else None,
            "body": comment.body,
            "html_url": comment.html_url,
        }

        # Update or add the comment (keyed by ID)
        existing_comments[comment.id] = comment_data

    # Write all comments back to file as an array
    all_comments = list(existing_comments.values())
    with comments_file.open("w") as f:
        json.dump(all_comments, f, indent=2)


@main.command("convert-issues")
@click.argument("project")
@click.option("--issue", type=int, help="Convert a single issue by ID")
@click.option("--issue-range", type=str, help="Convert a range of issues (e.g., 1:10)")
@click.option(
    "-o", "--output", type=click.Path(), help="Output directory for converted files"
)
def convert_issues(
    project: str,
    issue: Optional[int],
    issue_range: Optional[str],
    output: Optional[str],
):
    """
    Convert cached issues using Jinja2 templates.

    PROJECT should be in the format namespace/projectname (e.g., torvalds/linux)
    """
    # Determine which issues to process
    base_cache_dir = get_cache_dir() / project
    issues_cache_dir = base_cache_dir / "issues"
    mrs_cache_dir = base_cache_dir / "merge_requests"

    # Find template directory
    template_dir = Path.cwd() / "templates"
    if not template_dir.exists():
        # Fall back to package templates
        template_dir = Path(__file__).parent.parent.parent / "templates"

    if not template_dir.exists():
        click.echo(f"Error: No templates directory found", err=True)
        raise click.Abort()

    # Collect issue IDs to process
    issue_ids = []
    if issue is not None:
        issue_ids = [issue]
    elif issue_range is not None:
        try:
            lower, upper = issue_range.split(":")
            issue_ids = list(range(int(lower), int(upper) + 1))
        except ValueError:
            click.echo(
                f"Error: Invalid range format. Use lower:upper (e.g., 1:10)", err=True
            )
            raise click.Abort()
    else:
        # Process all cached issues
        if issues_cache_dir.exists():
            for issue_file in issues_cache_dir.glob("issue-*.json"):
                issue_num = int(issue_file.stem.split("-")[1])
                issue_ids.append(issue_num)
        if mrs_cache_dir.exists():
            for mr_file in mrs_cache_dir.glob("mr-*.json"):
                mr_num = int(mr_file.stem.split("-")[1])
                issue_ids.append(mr_num)

    if not issue_ids:
        click.echo("No issues found to convert")
        return

    # Set up output directory
    if output:
        output_dir = Path(output)
    else:
        output_dir = Path.cwd() / project
    output_dir.mkdir(parents=True, exist_ok=True)

    # Process each issue
    converted_count = 0
    for issue_id in sorted(set(issue_ids)):
        # Try to find the issue in either cache directory
        issue_file = issues_cache_dir / f"issue-{issue_id}.json"
        notes_file = issues_cache_dir / f"issue-{issue_id}-notes.json"
        prefix = "issue"

        if not issue_file.exists():
            # Try merge requests
            issue_file = mrs_cache_dir / f"mr-{issue_id}.json"
            notes_file = mrs_cache_dir / f"mr-{issue_id}-notes.json"
            prefix = "mr"

        if not issue_file.exists():
            click.echo(f"Warning: Issue/MR {issue_id} not found in cache, skipping")
            continue

        try:
            # Load issue data
            with issue_file.open("r") as f:
                issue_data = json.load(f)

            # Load notes data if it exists
            notes = []
            if notes_file.exists():
                with notes_file.open("r") as f:
                    notes = json.load(f)

            # Render templates
            _render_templates(
                issue_data, notes, template_dir, output_dir, prefix, issue_id
            )
            converted_count += 1

        except Exception as e:
            click.echo(f"Error converting issue {issue_id}: {e}", err=True)

    click.echo(f"Successfully converted {converted_count} issue(s) to {output_dir}")


def _render_templates(
    issue: dict,
    notes: list,
    template_dir: Path,
    output_dir: Path,
    prefix: str,
    issue_id: int,
):
    """Render all templates for a given issue"""
    # Find all issue.jinja.* templates
    template_files = glob("issue.jinja.*", root_dir=template_dir, recursive=False)

    if not template_files:
        raise Exception(
            f"No templates matching 'issue.jinja.*' found in {template_dir}"
        )

    # Set up Jinja2 environment
    env = jinja2.Environment(
        loader=jinja2.FileSystemLoader(template_dir),
        trim_blocks=True,
        lstrip_blocks=True,
        keep_trailing_newline=True,
    )

    # Prepare template data
    template_data = {
        "issue": issue,
        "notes": notes,
    }

    # Render each template
    for template_name in template_files:
        template = env.get_template(template_name)
        rendered = template.render(template_data)

        # Extract suffix (everything after .jinja.)
        suffix = Path(template_name).suffix
        output_file = output_dir / f"{prefix}-{issue_id}.{suffix}"

        with output_file.open("w") as f:
            f.write(rendered)

        click.echo(f"  Wrote {output_file}")


if __name__ == "__main__":
    main()
