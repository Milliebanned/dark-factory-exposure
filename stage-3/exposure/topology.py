"""Which top-level packages bring each running package in."""

from .packages import split
from .versions import parse


def requirements(state, package, text):
    """The (package, range) pairs the release of this version lists."""
    return state.packages[package].requires.get(parse(split(package)[0], text), ())


def via(state, found):
    """For each package a deployment runs, the names of the top-level packages that reach it."""
    if found.via is None:
        running = found.packages
        lists = {
            name: [needed for needed, _spans in requirements(state, name, text) if needed in running]
            for name, text in running.items()
        }
        required = {needed for listed in lists.values() for needed in listed}
        reached = {name: [] for name in running}
        for top in sorted(running.keys() - required, key=split):
            seen, waiting = {top}, [top]
            while waiting:
                for needed in lists[waiting.pop()]:
                    if needed not in seen:
                        seen.add(needed)
                        waiting.append(needed)
            for name in seen:
                reached[name].append(split(top)[1])
        found.via = reached
    return found.via
