"""CLI entry point for Skill Forge."""

import click
from pathlib import Path

from .registry import Registry
from .importer import import_skills
from .validator import validate_all as validate_all_skills, validate_skill


def _get_registry(db_path: str) -> Registry:
    """Get a Registry instance, creating the DB directory if needed."""
    return Registry(db_path)


@click.group()
@click.version_option(version="0.1.0")
def main():
    """Skill Forge — Agent Skill Registry with Quality Gates.

    Manage agent skills: import, register, validate, search, and inspect.
    Database: ~/.hermes/skill-forge/forge.db
    """


@main.command()
@click.option(
    "--skills-dir",
    default=str(Path.home() / ".hermes" / "skills"),
    help="Directory containing Hermes skills (default: ~/.hermes/skills)",
)
@click.option(
    "--db-path",
    default=str(Path.home() / ".hermes" / "skill-forge" / "forge.db"),
    help="Database path",
)
@click.option("-v", "--verbose", is_flag=True, help="Show per-skill progress")
def import_hermes(skills_dir, db_path, verbose):
    """Import all skills from a Hermes skills directory."""
    registry = _get_registry(db_path)

    click.echo(f"Importing from: {skills_dir}")
    result = import_skills(registry, skills_dir, verbose=verbose)

    click.echo(f"\n  Imported: {result['imported']}")
    click.echo(f"  Skipped:  {result['skipped']}")
    click.echo(f"  Failed:   {result['failed']}")
    click.echo(f"  Total:    {result['total']}")


@main.command()
@click.argument("path")
@click.option(
    "--db-path",
    default=str(Path.home() / ".hermes" / "skill-forge" / "forge.db"),
    help="Database path",
)
def register(path, db_path):
    """Register a single SKILL.md file."""
    from .importer import _parse_skill_file

    registry = _get_registry(db_path)
    skill_path = Path(path).resolve()

    if not skill_path.exists():
        click.echo(f"✗ File not found: {path}", err=True)
        raise SystemExit(1)

    skill = _parse_skill_file(skill_path)
    if skill is None:
        click.echo(f"✗ Failed to parse SKILL.md: {path}", err=True)
        raise SystemExit(1)

    registry.upsert_skill(
        name=skill["name"],
        category=skill.get("category"),
        version=skill.get("version"),
        path=skill["path"],
        body=skill["body"],
        description=skill.get("description", ""),
    )
    click.echo(f"✓ Registered: {skill['name']} (v{skill['version']})")


@main.command()
@click.option("--name", "-n", default=None, help="Validate a specific skill by name")
@click.option("--skills-dir", default=None, help="Path to skills directory (for --all)")
@click.option(
    "--db-path",
    default=str(Path.home() / ".hermes" / "skill-forge" / "forge.db"),
    help="Database path",
)
def validate(name, skills_dir, db_path):
    """Run quality gates on skills."""
    registry = _get_registry(db_path)

    if name:
        # Validate a specific registered skill
        skill = registry.get_skill(name)
        if not skill:
            click.echo(f"✗ Skill not found: {name}", err=True)
            raise SystemExit(1)

        click.echo(f"Validating: {name}")
        results = validate_skill(skill["path"])
        for r in results:
            icon = "✓" if r["passed"] else "✗"
            click.echo(f"  {icon} {r['check_name']}: {r['details']}")

        # Record results
        skill_id = skill["id"]
        for r in results:
            registry.record_quality_check(skill_id, r["check_name"], r["passed"], r["details"])

    elif skills_dir:
        # Validate all skills in a directory
        results = validate_all_skills(skills_dir)
        if not results:
            click.echo("No skills found.")
            return

        passed_count = sum(1 for r in results if r["all_passed"])
        click.echo(f"Validated {len(results)} skills: {passed_count} passed, {len(results) - passed_count} failed\n")

        for r in results:
            status = "✓" if r["all_passed"] else "✗"
            click.echo(f"  {status} {r['name']}")
            for c in r["checks"]:
                icon = "  ✓" if c["passed"] else "  ✗"
                if not c["passed"]:
                    click.echo(f"    {icon} {c['check_name']}: {c['details']}")

    else:
        # Validate ALL registered skills
        skills = registry.list_skills()
        if not skills:
            click.echo("No skills registered. Run 'forge import-hermes' first.")
            return

        passed_count = 0
        failed_count = 0
        for s in skills:
            results = validate_skill(s["path"])
            all_ok = all(r["passed"] for r in results)
            if all_ok:
                passed_count += 1
            else:
                failed_count += 1

            skill_id = s["id"]
            for r in results:
                registry.record_quality_check(skill_id, r["check_name"], r["passed"], r["details"])

        click.echo(f"Validated {len(skills)} skills: {passed_count} passed, {failed_count} failed")


@main.command()
@click.argument("query")
@click.option(
    "--db-path",
    default=str(Path.home() / ".hermes" / "skill-forge" / "forge.db"),
    help="Database path",
)
@click.option("--limit", "-n", default=20, help="Max results")
def search(query, db_path, limit):
    """Full-text search for skills."""
    registry = _get_registry(db_path)
    results = registry.search(query, limit=limit)

    if not results:
        click.echo(f"No skills found for: {query}")
        return

    click.echo(f"Found {len(results)} skill(s) matching '{query}':\n")
    for r in results:
        status = r["status"]
        cat = r["category"] or "—"
        ver = r["version"] or "—"
        click.echo(f"  {r['name']}  [{cat}]  v{ver}  ({status})")
        if r["description"]:
            click.echo(f"    {r['description']}")


@main.command()
@click.option("--category", "-c", default=None, help="Filter by category")
@click.option("--status", "-s", default=None, help="Filter by status (active/deprecated/broken)")
@click.option(
    "--db-path",
    default=str(Path.home() / ".hermes" / "skill-forge" / "forge.db"),
    help="Database path",
)
def list(category, status, db_path):
    """List registered skills."""
    registry = _get_registry(db_path)
    skills = registry.list_skills(category=category, status=status)

    if not skills:
        click.echo("No skills registered.")
        return

    filters = []
    if category:
        filters.append(f"category={category}")
    if status:
        filters.append(f"status={status}")
    filter_str = ", ".join(filters) if filters else "all"
    click.echo(f"Skills ({filter_str}): {len(skills)}\n")

    for s in skills:
        cat = s["category"] or "—"
        ver = s["version"] or "—"
        status_str = "" if s["status"] == "active" else f" ({s['status']})"
        click.echo(f"  {s['name']}  [{cat}]  v{ver}{status_str}")


@main.command()
@click.option(
    "--db-path",
    default=str(Path.home() / ".hermes" / "skill-forge" / "forge.db"),
    help="Database path",
)
def status(db_path):
    """Show registry health overview."""
    registry = _get_registry(db_path)
    stats = registry.get_stats()

    click.echo("Skill Forge Registry Status")
    click.echo("===========================")
    click.echo(f"  Database: {stats['db_path']}")
    click.echo(f"  Total skills: {stats['total_skills']}")

    if stats["by_status"]:
        click.echo(f"\n  By status:")
        for s, count in sorted(stats["by_status"].items()):
            click.echo(f"    {s}: {count}")

    if stats["by_category"]:
        click.echo(f"\n  By category:")
        for cat, count in stats["by_category"].items():
            click.echo(f"    {cat}: {count}")

    click.echo(f"\n  Quality checks run: {stats['total_quality_checks']}")
    if stats["skills_with_failures"] > 0:
        click.echo(f"  Skills with failures: {stats['skills_with_failures']} ⚠️")
    else:
        click.echo(f"  Skills with failures: 0 ✓")


@main.command()
@click.argument("name")
@click.option(
    "--db-path",
    default=str(Path.home() / ".hermes" / "skill-forge" / "forge.db"),
    help="Database path",
)
def inspect(name, db_path):
    """Show detailed information for a skill."""
    registry = _get_registry(db_path)
    skill = registry.get_skill(name)

    if not skill:
        click.echo(f"✗ Skill not found: {name}", err=True)
        raise SystemExit(1)

    click.echo(f"Name:        {skill['name']}")
    click.echo(f"Category:    {skill['category'] or '—'}")
    click.echo(f"Version:     {skill['version'] or '—'}")
    click.echo(f"Status:      {skill['status']}")
    click.echo(f"Description: {skill['description'] or '—'}")
    click.echo(f"Path:        {skill['path']}")
    click.echo(f"Installed:   {skill['installed_at'] or '—'}")
    click.echo(f"Updated:     {skill['updated_at'] or '—'}")

    # Quality checks
    checks = registry.get_latest_checks(skill["id"])
    if checks:
        click.echo(f"\nQuality Checks ({len(checks)}):")
        for c in checks:
            icon = "✓" if c["passed"] else "✗"
            click.echo(f"  {icon} {c['check_name']}")
            if c["details"]:
                click.echo(f"    {c['details']}")


@main.command()
@click.option(
    "--db-path",
    default=str(Path.home() / ".hermes" / "skill-forge" / "forge.db"),
    help="Database path",
)
def prune(db_path):
    """Remove skills whose files no longer exist on disk."""
    registry = _get_registry(db_path)
    count = registry.prune_stale()
    if count:
        click.echo(f"✓ Pruned {count} stale skill(s)")
    else:
        click.echo("No stale skills found.")


@main.command()
@click.option(
    "--db-path",
    default=str(Path.home() / ".hermes" / "skill-forge" / "forge.db"),
    help="Database path",
)
@click.option("-o", "--output", default=None, help="Write to file instead of stdout")
def export(db_path, output):
    """Export registry as JSON."""
    registry = _get_registry(db_path)
    data = registry.export_json()
    if output:
        Path(output).write_text(data)
        click.echo(f"✓ Exported to {output}")
    else:
        click.echo(data)


@main.command()
@click.option(
    "--skills-dir",
    default=str(Path.home() / ".hermes" / "skills"),
    help="Directory to watch",
)
@click.option(
    "--db-path",
    default=str(Path.home() / ".hermes" / "skill-forge" / "forge.db"),
    help="Database path",
)
@click.option("-i", "--interval", default=300, help="Poll interval in seconds (default: 300)")
@click.option("--once", is_flag=True, help="Run import once and exit (for cron)")
def watch(skills_dir, db_path, interval, once):
    """Watch skills directory and auto-reimport on changes."""
    import time
    from .importer import import_skills

    registry = _get_registry(db_path)

    if once:
        result = import_skills(registry, skills_dir, verbose=True)
        click.echo(f"\nImported: {result['imported']}, Skipped: {result['skipped']}, "
                   f"Failed: {result['failed']}")
        return

    click.echo(f"Watching: {skills_dir}")
    click.echo(f"Poll interval: {interval}s (Ctrl+C to stop)")

    try:
        while True:
            result = import_skills(registry, skills_dir)
            if result["imported"] > 0 or result["failed"] > 0:
                click.echo(f"[{time.strftime('%H:%M:%S')}] "
                           f"imported={result['imported']} "
                           f"skipped={result['skipped']} "
                           f"failed={result['failed']}")
            time.sleep(interval)
    except KeyboardInterrupt:
        click.echo("\nStopped.")


if __name__ == "__main__":
    main()
