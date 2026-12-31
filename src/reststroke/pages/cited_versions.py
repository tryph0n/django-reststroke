"""The stored versions of the rules that audit entries cite."""

from collections.abc import Iterable

from reststroke.models import AuditEntry, RuleVersion


def cited_versions(
    entries: Iterable[AuditEntry],
) -> dict[tuple[str, int | None], RuleVersion]:
    """Return the version that each entry cites, in one query, when it is stored.

    The key is the rule and the version number, as the entry cites them.
    """
    cited = {
        (entry.rule, entry.rule_version)
        for entry in entries
        if entry.rule_version is not None
    }
    if not cited:
        return {}
    return {
        (row.rule, row.number): row
        for row in RuleVersion.objects.filter(
            rule__in={rule for rule, _ in cited},
            number__in={number for _, number in cited},
        )
        if (row.rule, row.number) in cited
    }
