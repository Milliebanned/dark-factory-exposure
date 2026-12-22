"""The arithmetic of an exposure: fix-by day and weight."""


def fix_by(severity, opened_day):
    if severity >= 90:
        return opened_day + 7
    if severity >= 70:
        return opened_day + 30
    if severity >= 40:
        return opened_day + 90
    return opened_day + 180


def weight(criticality, advisory, fix_by_day, day):
    exploited = advisory.exploited_day is not None and advisory.exploited_day <= day
    return criticality * advisory.severity * (10 if exploited else 1) * (5 if day > fix_by_day else 1)


def weight_on(criticality, severity, exploited_day, fix_by_day, day, accepted=False):
    """The weight on `day` of an exposure, with what was known of it then."""
    if accepted:
        return 0
    exploited = exploited_day is not None and exploited_day <= day
    return criticality * severity * (10 if exploited else 1) * (5 if day > fix_by_day else 1)
