"""An independent reading of rules 3 and 4 by brute force, for small deployments.

It does not use the service's version order or its search: versions here are "1.N.0" and
compare as the number N, and every set of upgrades of a deployment is tried.
"""

import itertools


class World:
    """What a test fed the service: releases, requirements, yanks, advisories and scans."""

    def __init__(self):
        self.releases = {}  # (ecosystem, package) -> {N: [(package, low, high)]}
        self.yanked = set()  # (ecosystem, package, N)
        self.advisories = []  # (ecosystem, package, [(low, high)])
        self.running = {}  # deployment -> {(ecosystem, package): N}
        self.windows = {}
        self.frozen = set()


def number(text):
    return int(text.split(".")[1])


def covered(advisory, package, version):
    ecosystem, name, ranges = advisory
    return (ecosystem, name) == package and any(
        (low is None or version >= low) and (high is None or version < high) for low, high in ranges
    )


def holds(world, final, package):
    """Whether every requirement of this package's release in `final` holds."""
    for needed, low, high in world.releases[package][final[package]]:
        other = (package[0], needed)
        if other not in final:
            return False
        if not ((low is None or final[other] >= low) and (high is None or final[other] < high)):
            return False
    return True


def allowed(world, deployment, upgrades):
    """Rule 3's third sentence for one deployment's upgrades together."""
    final = {**world.running[deployment], **upgrades}
    for package in upgrades:
        if not holds(world, final, package):
            return False
        for other in final:
            for needed, low, high in world.releases[other][final[other]]:
                if (other[0], needed) == package and not (
                    (low is None or final[package] >= low) and (high is None or final[package] < high)
                ):
                    return False
    return True


def choices(world, deployment, package):
    now = world.running[deployment][package]
    return [
        n
        for n in sorted(world.releases[package])
        if n > now and (package[0], package[1], n) not in world.yanked
    ]


def exposed(world, deployment, package):
    return any(covered(a, package, world.running[deployment][package]) for a in world.advisories)


def closes(world, deployment, upgrades):
    return any(
        exposed(world, deployment, package)
        and not any(covered(a, package, n) for a in world.advisories if (a[0], a[1]) == package)
        for package, n in upgrades.items()
    ) and any(
        any(covered(a, package, world.running[deployment][package]) and not covered(a, package, n) for a in world.advisories)
        for package, n in upgrades.items()
    )


def slots_of(plan):
    """The slots a set of {(deployment, package): N} takes: plain one each, shared per version."""
    taken = set()
    for (deployment, package), n in plan.items():
        taken.add((deployment, package, n) if package[0] == "plain" else (package, n))
    return len(taken)


def check(world, plan, slots):
    """None if the plan obeys rules 3 and 4, else a sentence saying how it does not."""
    by_deployment = {}
    for (deployment, package), n in plan.items():
        by_deployment.setdefault(deployment, {})[package] = n
    for deployment, upgrades in by_deployment.items():
        for package, n in upgrades.items():
            if package not in world.running[deployment]:
                return f"{deployment} does not run {package}"
            if n not in choices(world, deployment, package):
                return f"{deployment} {package} to {n} is not a newer released version"
        if not allowed(world, deployment, upgrades):
            return f"{deployment} upgrades {upgrades} break a requirement"
    used = slots_of(plan)
    if used > slots:
        return f"{used} slots used of {slots}"
    if used == slots:
        return None
    bought = {(p, n) for (_d, p), n in plan.items() if p[0] != "plain"}
    for deployment in world.running:
        mine = by_deployment.get(deployment, {})
        free = [p for p in world.running[deployment] if p not in mine]
        for count in range(1, len(free) + 1):
            for chosen in itertools.combinations(free, count):
                for versions in itertools.product(*(choices(world, deployment, p) for p in chosen)):
                    extra = dict(zip(chosen, versions))
                    cost = sum(1 for p, n in extra.items() if p[0] == "plain" or (p, n) not in bought)
                    if used + cost > slots:
                        continue
                    if closes(world, deployment, extra) and allowed(world, deployment, {**mine, **extra}):
                        return f"{deployment} could still close with {extra} ({used} of {slots} slots used)"
    return None
