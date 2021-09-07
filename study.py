INFO = ("series", "days_to_expiry", "info_basis", "info_volume")


def info_only(rule):
    """Pass a rule nothing except the columns known at 07:00."""
    return lambda held, rows, day: rule(held, [{k: r[k] for k in INFO} for r in rows], day)
