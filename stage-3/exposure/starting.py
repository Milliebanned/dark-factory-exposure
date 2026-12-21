"""The starting policy of the objective: what a plan would be without any tuning.

Walk the exposures, heaviest first; add an upgrade to the oldest allowed release that closes
the exposure, when it fits in the slots, and walk again. When a walk adds nothing, take the
first exposure that some allowed set of upgrades of its deployment would close, add the set
with the fewest upgrades (the first found, searching releases oldest first and following the
first broken requirement) and walk again; stop when none is left.

The planner follows this exactly on small fleets, see planner.SMALL_FLEET.
"""
from .catalog import catalog_of, index_of
from .packages import split
from .risk import weight

WORK = 100_000  # requirement checks one plan may make; more and the planner takes over
LEFT = [0]  # of the plan being made, for tests that measure it


class TooLong(Exception):
    pass


class Dep:
    def __init__(self, cat, d, work):
        self.cat = cat
        self.work = work
        self.run = {n: index_of(cat, n, t) for n, t in d.packages.items()}
        self.memo = {}

    def req(self, name, index):
        key = (name, index)
        found = self.memo.get(key)
        if found is None:
            found = self.memo[key] = tuple(self.cat.needs(name, index).items())
        return found

    def cands(self, name):
        table = self.cat.table(name)
        return [k for k in range(self.run[name] + 1, len(table.keys)) if table.offered >> k & 1]

    def broken(self, final, upgraded):
        self.work[0] -= 1
        if self.work[0] < 0:
            raise TooLong()
        for w in self.run:
            for u, mask in self.req(w, final[w]):
                if (w in upgraded or u in upgraded) and not (u in self.run and mask >> final[u] & 1):
                    return w, u
        return None


def search(dep, fixed, cost, closes, remaining, max_size=None):
    seen = set()
    run = dep.run
    limit = max_size if max_size is not None else len(run)

    def grow(new, spent):
        key = frozenset(new.items())
        if key in seen:
            return None
        seen.add(key)
        final = {**run, **fixed, **new}
        upgraded = set(fixed) | set(new)
        bad = dep.broken(final, upgraded)
        if bad is None:
            return dict(new)
        w, u = bad
        if len(new) >= limit:
            return None
        if w not in upgraded:
            move = w
            fits = lambda k: all(o != u or (u in run and mask2 >> final[u] & 1) for o, mask2 in dep.req(w, k))
        elif u not in upgraded and u in run:
            move = u
            accepts = [mask for o, mask in dep.req(w, final[w]) if o == u]
            fits = lambda k: all(mask >> k & 1 for mask in accepts)
        else:
            return None
        for k in dep.cands(move):
            if not fits(k):
                continue
            c = spent + cost(move, k)
            if c > remaining:
                continue
            new[move] = k
            found = grow(new, c)
            del new[move]
            if found:
                return found
        return None

    for p in run:
        if p in fixed:
            continue
        for k in dep.cands(p):
            if closes(p, k) and cost(p, k) <= remaining:
                found = grow({p: k}, cost(p, k))
                if found:
                    return found
    return None


def smallest(dep, fixed, cost, closes, remaining):
    if search(dep, fixed, cost, closes, remaining) is None:
        return None
    for size in range(1, len(dep.run) + 1):
        found = search(dep, fixed, cost, closes, remaining, max_size=size)
        if found:
            return found
    return None


def plan(state, day, slots):
    global LEFT
    work = LEFT = [WORK]
    cat = catalog_of(state)
    deps = {d.id: Dep(cat, d, work) for d in state.deployments.values()}
    found = {d.id: d for d in state.deployments.values()}
    ranked = []
    for i, d in found.items():
        if day % 7 not in d.windows or d.frozen(day):
            continue
        dep = deps[i]
        for a, (_o, fix_by) in d.exposures.items():
            adv = state.advisories[a]
            name = adv.package
            table = cat.table(name)
            cur = dep.run.get(name)
            if cur is None:
                continue
            if any(table.offered >> k & 1 and not adv.contains(table.keys[k]) for k in range(cur + 1, len(table.keys))):
                ranked.append((-weight(d.criticality, adv, fix_by, day), i, a))
    ranked.sort()
    per, bought, used = {}, set(), 0

    def cost(p, k):
        return 0 if split(p)[0] != "plain" and (p, k) in bought else 1

    def take(i, ups):
        nonlocal used
        for p, k in ups.items():
            if split(p)[0] == "plain" or (p, k) not in bought:
                used += 1
            if split(p)[0] != "plain":
                bought.add((p, k))
            per.setdefault(i, {})[p] = k

    dead = set()
    while True:
        added = False
        for _w, i, a in ranked:
            work[0] -= 1
            if work[0] < 0:
                raise TooLong()
            adv = state.advisories[a]
            p = adv.package
            taken = per.get(i, {})
            if p in taken:
                continue
            dep = deps[i]
            table = cat.table(p)
            for k in range(dep.run[p] + 1, len(table.keys)):
                if not (table.offered >> k & 1) or adv.contains(table.keys[k]):
                    continue
                if used + cost(p, k) <= slots and dep.broken({**dep.run, **taken, p: k}, set(taken) | {p}) is None:
                    take(i, {p: k})
                    added = True
                    break
            if added:
                break
        if added:
            continue
        for _w, i, a in ranked:
            adv = state.advisories[a]
            p = adv.package
            taken = per.get(i, {})
            if p in taken or (i, a) in dead:
                continue
            dep = deps[i]
            table = cat.table(p)
            closes = lambda q, k, p=p, adv=adv, table=table: q == p and not adv.contains(table.keys[k])
            ups = smallest(dep, taken, cost, closes, slots - used)
            if ups:
                take(i, ups)
                added = True
                break
            dead.add((i, a))
        if not added:
            break
    out = []
    for i, ups in per.items():
        for name, index in ups.items():
            eco, plain = split(name)
            out.append({"deployment_id": i, "ecosystem": eco, "package": plain, "version": cat.table(name).texts[index]})
    return out
