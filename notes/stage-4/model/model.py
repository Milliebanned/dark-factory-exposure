import hashlib
import json
import os
import re
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

from versions import (
    ECOSYSTEMS,
    compare_versions,
    parse_version,
    sort_versions,
)

STAGE = int(os.environ.get("MODEL_STAGE", "4"))
SCAN_LATE = 14
ID_RE = re.compile(r"^[A-Za-z0-9_.:-]{1,64}$")
NAME_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,63}$")
EXPORT_MARKER = "band-exposure-model-v1"


class Fail(Exception):
    def __init__(self, status, code, message="refused"):
        self.status = status
        self.code = code
        self.message = message
        self.body = {"error": {"code": code, "message": message}}


class Replay(Exception):
    def __init__(self, status, body):
        self.status = status
        self.body = body


class Handled(Exception):
    pass


def is_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


def need_int(value, low=None, high=None):
    if not is_int(value):
        raise Fail(422, "validation_failed")
    if low is not None and value < low:
        raise Fail(422, "validation_failed")
    if high is not None and value > high:
        raise Fail(422, "validation_failed")
    return value


def need_str(value):
    if not isinstance(value, str):
        raise Fail(422, "validation_failed")
    return value


def need_token(value):
    if not isinstance(value, str) or value == "":
        raise Fail(422, "validation_failed")
    return value


def need_id(value):
    if not isinstance(value, str) or not ID_RE.match(value):
        raise Fail(422, "validation_failed")
    return value


def need_name(value):
    if not isinstance(value, str) or not NAME_RE.match(value):
        raise Fail(422, "validation_failed")
    return value


def need_ecosystem(value):
    if value is None:
        return "plain"
    if value not in ECOSYSTEMS:
        raise Fail(422, "validation_failed")
    return value


def check_keys(obj, allowed, required):
    if not isinstance(obj, dict):
        raise Fail(422, "validation_failed")
    for key in obj:
        if key not in allowed:
            raise Fail(422, "validation_failed")
    for key in required:
        if key not in obj:
            raise Fail(422, "validation_failed")


def check_windows(value):
    if not isinstance(value, list) or not value:
        raise Fail(422, "validation_failed")
    seen = set()
    out = []
    for item in value:
        need_int(item, 0, 6)
        if item in seen:
            raise Fail(422, "validation_failed")
        seen.add(item)
        out.append(item)
    return out


def eco_fields():
    return ("ecosystem",) if STAGE >= 2 else ()


def package_allowed():
    return ("package", "version") + eco_fields()


def canon(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"))


def package_sort_key(entry):
    return (entry["ecosystem"], entry["package"])


class State:
    def __init__(self):
        self.reset_blank()

    def reset_blank(self):
        self.teams = {}
        self.tokens = {}
        self.ever_tokens = set()
        self.deployments = {}
        self.releases = {}
        self.advisories = {}
        self.exposures = []
        self.plans = {}
        self.highest_day = 0
        self.idem = {}
        self.history_floor = 0
        self.events = []
        self.next_seq = 0
        self._replay_cache = {}

    def caller_of(self, token):
        return self.tokens.get(token)

    def log_event(self, day, kind, **data):
        if STAGE < 4:
            return
        event = {"seq": self.next_seq, "day": day, "type": kind}
        event.update(data)
        self.next_seq += 1
        self.events.append(event)
        self._replay_cache = {}

    def known_cutoff(self, known):
        if known is None:
            return None
        for event in self.events:
            if event["day"] > known:
                return event["seq"]
        return None

    def _ranges_match(self, adv_state, version):
        eco = adv_state["ecosystem"]
        for rng in adv_state["ranges"]:
            if rng["introduced"] is not None:
                if compare_versions(eco, version, rng["introduced"]) < 0:
                    continue
            if rng["fixed"] is not None:
                if compare_versions(eco, version, rng["fixed"]) >= 0:
                    continue
            return True
        return False

    def replay(self, read_day, cutoff_seq=None):
        key = (read_day, cutoff_seq)
        cached = self._replay_cache.get(key)
        if cached is not None:
            return cached
        prefix = self.events
        if cutoff_seq is not None:
            prefix = [e for e in self.events if e["seq"] < cutoff_seq]
        coverage = sorted(
            (e for e in prefix if e["day"] <= read_day),
            key=lambda e: (e["day"], e["seq"]),
        )
        running = {}
        advs = {}
        active = {}
        done = []
        acceptances = []

        def current_match(dep_id, adv_id):
            dep_state = running.get(dep_id)
            adv_state = advs.get(adv_id)
            if dep_state is None or adv_state is None or adv_state["withdrawn"]:
                return False
            version = dep_state["pkgs"].get((adv_state["ecosystem"], adv_state["package"]))
            if version is None:
                return False
            return self._ranges_match(adv_state, version)

        def set_match(dep_id, adv_id, day):
            pair = (dep_id, adv_id)
            matches = current_match(dep_id, adv_id)
            if matches and pair not in active:
                active[pair] = {
                    "deployment_id": dep_id,
                    "advisory_id": adv_id,
                    "ecosystem": advs[adv_id]["ecosystem"],
                    "package": advs[adv_id]["package"],
                    "opened_day": day,
                    "closed_day": None,
                }
            elif not matches and pair in active:
                interval = active.pop(pair)
                interval["closed_day"] = day
                done.append(interval)

        def recompute_dep(dep_id, day):
            for adv_id in advs:
                set_match(dep_id, adv_id, day)

        def recompute_adv(adv_id, day):
            for dep_id in running:
                set_match(dep_id, adv_id, day)

        for event in coverage:
            kind = event["type"]
            day = event["day"]
            if kind == "advisory_publish":
                adv_id = event["advisory_id"]
                advs[adv_id] = {
                    "ecosystem": event["ecosystem"],
                    "package": event["package"],
                    "ranges": [dict(r) for r in event["ranges"]],
                    "severity": event["severity"],
                    "published_day": day,
                    "exploited_day": None,
                    "withdrawn": False,
                    "amended_day": None,
                    "withdrawn_day": None,
                }
                recompute_adv(adv_id, day)
            elif kind == "advisory_amend":
                adv_id = event["advisory_id"]
                adv_state = advs.get(adv_id)
                if adv_state is not None:
                    adv_state["ranges"] = [dict(r) for r in event["ranges"]]
                    adv_state["severity"] = event["severity"]
                    adv_state["amended_day"] = day
                    recompute_adv(adv_id, day)
            elif kind == "advisory_withdraw":
                adv_id = event["advisory_id"]
                adv_state = advs.get(adv_id)
                if adv_state is not None:
                    adv_state["withdrawn"] = True
                    adv_state["withdrawn_day"] = day
                    recompute_adv(adv_id, day)
            elif kind == "scan":
                dep_id = event["deployment_id"]
                packages = [dict(p) for p in event["packages"]]
                running[dep_id] = {
                    "pkgs": {(p["ecosystem"], p["package"]): p["version"] for p in packages},
                    "raw": packages,
                    "last_scan_day": day,
                }
                recompute_dep(dep_id, day)
            elif kind == "acceptance":
                acceptances.append(
                    {
                        "deployment_id": event["deployment_id"],
                        "advisory_id": event["advisory_id"],
                        "from": day,
                        "until": event["until"],
                    }
                )
        for event in prefix:
            if event["type"] == "exploit":
                adv_state = advs.get(event["advisory_id"])
                if adv_state is not None:
                    adv_state["exploited_day"] = event["exploited_day"]
        deployments = {}
        for dep_id in self.deployments:
            dep_state = running.get(dep_id)
            if dep_state is None:
                deployments[dep_id] = {"packages": [], "last_scan_day": None}
            else:
                deployments[dep_id] = {
                    "packages": [dict(p) for p in dep_state["raw"]],
                    "last_scan_day": dep_state["last_scan_day"],
                }
        result = {
            "intervals": done + list(active.values()),
            "open_intervals": list(active.values()),
            "deployments": deployments,
            "advisories": advs,
            "acceptances": acceptances,
        }
        self._replay_cache[key] = result
        return result

    def ensure_current(self):
        if STAGE < 4:
            return
        rep = self.replay(self.highest_day, None)
        self.exposures = rep["intervals"]
        for dep_id, snap in rep["deployments"].items():
            dep = self.deployments.get(dep_id)
            if dep is not None:
                dep["packages"] = [dict(p) for p in snap["packages"]]
                dep["last_scan_day"] = snap["last_scan_day"]

    def accepted_until_for(self, acceptances, dep_id, adv_id, day):
        best = None
        for item in acceptances:
            if (
                item["deployment_id"] == dep_id
                and item["advisory_id"] == adv_id
                and item["from"] <= day <= item["until"]
            ):
                if best is None or item["until"] > best:
                    best = item["until"]
        return best

    def is_accepted_on(self, dep_id, adv_id, day):
        acceptances = []
        for event in self.events:
            if event["type"] == "acceptance":
                acceptances.append(
                    {
                        "deployment_id": event["deployment_id"],
                        "advisory_id": event["advisory_id"],
                        "from": event["day"],
                        "until": event["until"],
                    }
                )
        return self.accepted_until_for(acceptances, dep_id, adv_id, day) is not None

    def scan_snapshot(self, dep_id, day):
        dep = self.deployments[dep_id]
        if STAGE >= 3:
            scans = dep.get("scans") or []
            for scan in reversed(scans):
                if scan["day"] <= day:
                    return [dict(p) for p in scan["packages"]], scan["day"]
            return [], None
        if dep["last_scan_day"] is None:
            return [], None
        return [dict(p) for p in dep["packages"]], dep["last_scan_day"]

    def deployment_record(self, dep_id, day, replay_result=None):
        dep = self.deployments[dep_id]
        crit, windows = dep_values(dep, day)
        if STAGE >= 4:
            rep = replay_result if replay_result is not None else self.replay(day, None)
            snap = rep["deployments"][dep_id]
            raw_packages, last_scan = snap["packages"], snap["last_scan_day"]
        elif STAGE >= 3:
            raw_packages, last_scan = self.scan_snapshot(dep_id, day)
        else:
            raw_packages, last_scan = dep["packages"], dep["last_scan_day"]
        packages = sorted(
            [dict(p) for p in raw_packages], key=package_sort_key
        )
        if STAGE == 1:
            for p in packages:
                p.pop("ecosystem", None)
        return {
            "deployment_id": dep_id,
            "team_id": dep["team_id"],
            "criticality": crit,
            "windows": list(windows),
            "packages": packages,
            "last_scan_day": last_scan,
        }

    def release_entries(self, eco, package):
        return self.releases.get((eco, package), [])

    def find_release(self, eco, package, version):
        for entry in self.release_entries(eco, package):
            if compare_versions(eco, entry["version"], version) == 0:
                return entry
        return None

    def package_released(self, eco, package, version):
        return self.find_release(eco, package, version) is not None

    def advisory_matches(self, adv, version):
        eco = adv["ecosystem"]
        for rng in adv["ranges"]:
            if rng["introduced"] is not None:
                if compare_versions(eco, version, rng["introduced"]) < 0:
                    continue
            if rng["fixed"] is not None:
                if compare_versions(eco, version, rng["fixed"]) >= 0:
                    continue
            return True
        return False

    def requires_of(self, eco, package, version):
        if STAGE < 3:
            return []
        entry = self.find_release(eco, package, version)
        if entry is None:
            return []
        return entry.get("requires", [])

    def in_range(self, eco, version, rng):
        if rng["introduced"] is not None:
            if compare_versions(eco, version, rng["introduced"]) < 0:
                return False
        if rng["fixed"] is not None:
            if compare_versions(eco, version, rng["fixed"]) >= 0:
                return False
        return True

    def via_for(self, packages, eco, package):
        running = {(p["ecosystem"], p["package"]): p["version"] for p in packages}
        target = (eco, package)
        if target not in running:
            return []
        edges = {}
        for key, version in running.items():
            edges[key] = []
            for req in self.requires_of(key[0], key[1], version):
                other = (key[0], req["package"])
                if other in running:
                    edges[key].append(other)
        required_by_other = set()
        for key, outs in edges.items():
            for other in outs:
                required_by_other.add(other)
        top = sorted(
            (key for key in running if key not in required_by_other),
            key=lambda k: (k[0], k[1]),
        )
        via = []
        for start in top:
            seen = set()
            stack = [start]
            reached = False
            while stack:
                node = stack.pop()
                if node == target:
                    reached = True
                    break
                if node in seen:
                    continue
                seen.add(node)
                stack.extend(edges.get(node, []))
            if reached:
                via.append(start[1])
        return via

    def exposure_version_at(self, record, day):
        packages, _ = self.scan_snapshot(record["deployment_id"], day)
        for p in packages:
            if (p["ecosystem"], p["package"]) == (record["ecosystem"], record["package"]):
                return p["version"]
        return record["version"]

    def rule3_ok(self, dep_id, upgrades):
        dep = self.deployments[dep_id]
        running = {(p["ecosystem"], p["package"]): p["version"] for p in dep["packages"]}
        up = {}
        for u in upgrades:
            key = (u["ecosystem"], u["package"])
            if key not in running or key in up:
                return False
            entry = self.find_release(u["ecosystem"], u["package"], u["version"])
            if entry is None or entry.get("yanked"):
                return False
            if compare_versions(u["ecosystem"], entry["version"], running[key]) <= 0:
                return False
            up[key] = entry["version"]
        post = dict(running)
        post.update(up)
        upgraded = set(up)
        for key in upgraded:
            eco, pkg = key
            for req in self.requires_of(eco, pkg, up[key]):
                bv = post.get((eco, req["package"]))
                if bv is None or not self.in_range(eco, bv, req["range"]):
                    return False
        for (eco, pkg), version in post.items():
            for req in self.requires_of(eco, pkg, version):
                b = (eco, req["package"])
                if b in upgraded:
                    if not self.in_range(eco, post[b], req["range"]):
                        return False
        return True

    def slot_count(self, upgrades):
        return len(
            set(
                slot_group(u["deployment_id"], u["ecosystem"], u["package"], u["version"])
                for u in upgrades
            )
        )

    def dep_upgrades(self, upgrades, dep_id):
        return [u for u in upgrades if u["deployment_id"] == dep_id]

    def candidate_versions(self, dep_id, eco, package):
        dep = self.deployments[dep_id]
        running = None
        for p in dep["packages"]:
            if (p["ecosystem"], p["package"]) == (eco, package):
                running = p["version"]
                break
        if running is None:
            return []
        out = []
        for entry in self.release_entries(eco, package):
            if entry.get("yanked"):
                continue
            if compare_versions(eco, entry["version"], running) <= 0:
                continue
            out.append(entry["version"])
        return sort_versions(eco, out)

    def closing_versions(self, dep_id, record):
        eco = record["ecosystem"]
        adv = self.advisories[record["advisory_id"]]
        out = []
        for version in self.candidate_versions(dep_id, eco, record["package"]):
            if not self.advisory_matches(adv, version):
                out.append(version)
        return out

    def find_min_set(self, dep_id, target_record, plan_upgrades, slots):
        """Smallest set S of upgrades for dep_id so plan_upgrades+S together obeys
        rule 3 and the slot budget and S closes target_record. None if none."""
        dep = self.deployments[dep_id]
        fixed = self.dep_upgrades(plan_upgrades, dep_id)
        fixed_keys = {(u["ecosystem"], u["package"]) for u in fixed}
        tkey = (target_record["ecosystem"], target_record["package"])
        if tkey in fixed_keys:
            return None
        adv = self.advisories[target_record["advisory_id"]]
        closing = self.closing_versions(dep_id, target_record)
        if not closing:
            return None
        cand_map = {}
        for p in sorted(dep["packages"], key=package_sort_key):
            key = (p["ecosystem"], p["package"])
            if key in fixed_keys:
                continue
            versions = self.candidate_versions(dep_id, key[0], key[1])
            if versions:
                cand_map[key] = versions
        if tkey not in cand_map:
            return None
        tversions = [v for v in closing if v in cand_map[tkey]]
        other = sorted(
            ((k, v) for k, v in cand_map.items() if k != tkey),
            key=lambda kv: (kv[0][0], kv[0][1]),
        )

        def valid(selected):
            ups = fixed + selected
            if self.slot_count(plan_upgrades + selected) > slots:
                return False
            if not self.rule3_ok(dep_id, ups):
                return False
            for u in selected:
                if (u["ecosystem"], u["package"]) == tkey:
                    if self.advisory_matches(adv, u["version"]):
                        return False
            return True

        def search(remaining, idx_start, chosen, t_up):
            if remaining == 0:
                return list(chosen) if valid([t_up] + chosen) else None
            for i in range(idx_start, len(other)):
                key, versions = other[i]
                for v in versions:
                    up = {"deployment_id": dep_id, "ecosystem": key[0], "package": key[1], "version": v}
                    chosen.append(up)
                    if self.slot_count(plan_upgrades + [t_up] + chosen) <= slots:
                        res = search(remaining - 1, i + 1, chosen, t_up)
                        if res is not None:
                            return res
                    chosen.pop()
            return None

        for t_v in tversions:
            t_up = {"deployment_id": dep_id, "ecosystem": tkey[0], "package": tkey[1], "version": t_v}
            if self.slot_count(plan_upgrades + [t_up]) > slots:
                continue
            if valid([t_up]):
                return [t_up]
            for k in range(1, len(other) + 1):
                res = search(k, 0, [], t_up)
                if res is not None:
                    return [t_up] + res
        return None

    def build_plan_stage3(self, day, slots):
        candidates = []
        if STAGE >= 4:
            self.ensure_current()
            rep = self.replay(self.highest_day, None)
            acceptances = rep["acceptances"]
            advs = rep["advisories"]
        for record in self.exposures:
            if record["closed_day"] is not None:
                continue
            dep_id = record["deployment_id"]
            dep = self.deployments[dep_id]
            crit, windows = dep_values(dep, day)
            if day % 7 not in windows:
                continue
            if self.is_frozen(dep_id, day):
                continue
            if STAGE >= 4:
                if self.accepted_until_for(acceptances, dep_id, record["advisory_id"], day) is not None:
                    continue
                adv_state = advs.get(record["advisory_id"])
                if adv_state is None:
                    continue
                fix_by = record["opened_day"] + days_for_severity(adv_state["severity"])
                weight = crit * adv_state["severity"]
                if adv_state["exploited_day"] is not None and adv_state["exploited_day"] <= day:
                    weight *= 10
                if day > fix_by:
                    weight *= 5
            else:
                weight = self.exposure_weight(record, day)
            if not self.closing_versions(dep_id, record):
                continue
            candidates.append(
                (-weight, dep_id, record["advisory_id"], record)
            )
        candidates.sort(key=lambda item: (item[0], item[1], item[2]))
        planned = []
        while True:
            added = False
            for _, dep_id, _, record in candidates:
                key = (dep_id, record["ecosystem"], record["package"])
                if any(
                    (u["deployment_id"], u["ecosystem"], u["package"]) == key
                    for u in planned
                ):
                    continue
                for version in self.closing_versions(dep_id, record):
                    up = {
                        "deployment_id": dep_id,
                        "ecosystem": record["ecosystem"],
                        "package": record["package"],
                        "version": version,
                    }
                    if self.slot_count(planned + [up]) > slots:
                        continue
                    dep_ups = self.dep_upgrades(planned, dep_id) + [up]
                    if self.rule3_ok(dep_id, dep_ups):
                        planned.append(up)
                        added = True
                        break
                if added:
                    break
            if added:
                continue
            fallback = False
            for _, dep_id, _, record in candidates:
                found = self.find_min_set(dep_id, record, planned, slots)
                if found is not None:
                    planned.extend(found)
                    fallback = True
                    break
            if not fallback:
                break
        upgrades = []
        for u in planned:
            item = dict(u)
            if STAGE == 1:
                item.pop("ecosystem", None)
            upgrades.append(item)
        return {"day": day, "slots": slots, "upgrades": upgrades}

    def open_exposure(self, dep_id, adv_id, version, opened_day, adv):
        severity = adv["severity"]
        if severity >= 90:
            fix_by = opened_day + 7
        elif severity >= 70:
            fix_by = opened_day + 30
        elif severity >= 40:
            fix_by = opened_day + 90
        else:
            fix_by = opened_day + 180
        record = {
            "deployment_id": dep_id,
            "advisory_id": adv_id,
            "ecosystem": adv["ecosystem"],
            "package": adv["package"],
            "version": version,
            "opened_day": opened_day,
            "closed_day": None,
            "fix_by": fix_by,
        }
        self.exposures.append(record)
        return record

    def open_for(self, dep_id, adv_id):
        for record in self.exposures:
            if (
                record["closed_day"] is None
                and record["deployment_id"] == dep_id
                and record["advisory_id"] == adv_id
            ):
                return record
        return None

    def reconcile_deployment(self, dep_id, day):
        dep = self.deployments[dep_id]
        running = {(p["ecosystem"], p["package"]): p["version"] for p in dep["packages"]}
        for adv_id, adv in self.advisories.items():
            key = (adv["ecosystem"], adv["package"])
            version = running.get(key)
            matches = version is not None and self.advisory_matches(adv, version)
            record = self.open_for(dep_id, adv_id)
            if matches:
                if record is None:
                    self.open_exposure(dep_id, adv_id, version, day, adv)
                else:
                    record["version"] = version
            elif record is not None:
                record["closed_day"] = day

    def open_from_advisory(self, adv_id, day):
        adv = self.advisories[adv_id]
        key = (adv["ecosystem"], adv["package"])
        for dep_id, dep in self.deployments.items():
            for p in dep["packages"]:
                if (p["ecosystem"], p["package"]) != key:
                    continue
                if self.advisory_matches(adv, p["version"]):
                    if self.open_for(dep_id, adv_id) is None:
                        self.open_exposure(dep_id, adv_id, p["version"], day, adv)

    def exposure_weight(self, record, day):
        dep = self.deployments[record["deployment_id"]]
        crit, _ = dep_values(dep, day)
        adv = self.advisories[record["advisory_id"]]
        weight = crit * adv["severity"]
        if adv["exploited_day"] is not None and adv["exploited_day"] <= day:
            weight *= 10
        if day > record["fix_by"]:
            weight *= 5
        return weight

    def exposure_view(self, record, day=None):
        adv = self.advisories[record["advisory_id"]]
        view = {
            "deployment_id": record["deployment_id"],
            "advisory_id": record["advisory_id"],
        }
        if STAGE >= 2:
            view["ecosystem"] = record["ecosystem"]
        if STAGE >= 3:
            if day is None:
                day = self.highest_day
            version = self.exposure_version_at(record, day)
            packages, _ = self.scan_snapshot(record["deployment_id"], day)
            via = self.via_for(packages, record["ecosystem"], record["package"])
            view.update(
                {
                    "package": record["package"],
                    "version": version,
                    "via": via,
                    "opened_day": record["opened_day"],
                    "fix_by": record["fix_by"],
                    "exploited": adv["exploited_day"] is not None and adv["exploited_day"] <= day,
                    "overdue": day > record["fix_by"],
                }
            )
            return view
        view.update(
            {
                "package": record["package"],
                "version": record["version"],
                "opened_day": record["opened_day"],
                "fix_by": record["fix_by"],
                "exploited": adv["exploited_day"] is not None,
                "overdue": self.highest_day > record["fix_by"],
            }
        )
        return view

    def exposure_facts_stage4(self, interval, read_day, rep):
        dep_id = interval["deployment_id"]
        adv_id = interval["advisory_id"]
        adv_state = rep["advisories"][adv_id]
        fix_by = interval["opened_day"] + days_for_severity(adv_state["severity"])
        exploited = (
            adv_state["exploited_day"] is not None
            and adv_state["exploited_day"] <= read_day
        )
        accepted_until = self.accepted_until_for(
            rep["acceptances"], dep_id, adv_id, read_day
        )
        accepted = accepted_until is not None
        overdue = read_day > fix_by and not accepted
        if accepted:
            weight = 0
        else:
            crit, _ = dep_values(self.deployments[dep_id], read_day)
            weight = crit * adv_state["severity"]
            if exploited:
                weight *= 10
            if overdue:
                weight *= 5
        return {
            "fix_by": fix_by,
            "exploited": exploited,
            "overdue": overdue,
            "accepted_until": accepted_until,
            "accepted": accepted,
            "weight": weight,
        }

    def exposure_view_stage4(self, interval, read_day, rep):
        dep_id = interval["deployment_id"]
        adv_id = interval["advisory_id"]
        facts = self.exposure_facts_stage4(interval, read_day, rep)
        packages = rep["deployments"][dep_id]["packages"]
        version = None
        for p in packages:
            if (p["ecosystem"], p["package"]) == (interval["ecosystem"], interval["package"]):
                version = p["version"]
                break
        via = self.via_for(packages, interval["ecosystem"], interval["package"])
        return {
            "deployment_id": dep_id,
            "advisory_id": adv_id,
            "ecosystem": interval["ecosystem"],
            "package": interval["package"],
            "version": version,
            "via": via,
            "opened_day": interval["opened_day"],
            "fix_by": facts["fix_by"],
            "exploited": facts["exploited"],
            "overdue": facts["overdue"],
            "accepted_until": facts["accepted_until"],
        }

    def is_frozen(self, dep_id, day):
        for freeze in self.deployments[dep_id]["freezes"]:
            if freeze["from"] <= day <= freeze["until"]:
                return True
        return False

    def build_plan(self, day, slots):
        if STAGE >= 3:
            return self.build_plan_stage3(day, slots)
        return self.build_plan_legacy(day, slots)

    def build_plan_legacy(self, day, slots):
        candidates = []
        upgraded = set()
        for record in self.exposures:
            if record["closed_day"] is not None:
                continue
            dep_id = record["deployment_id"]
            dep = self.deployments[dep_id]
            crit, windows = dep_values(dep, day)
            if day % 7 not in windows:
                continue
            if self.is_frozen(dep_id, day):
                continue
            key = (record["ecosystem"], record["package"])
            running = None
            for p in dep["packages"]:
                if (p["ecosystem"], p["package"]) == key:
                    running = p["version"]
                    break
            if running is None:
                continue
            adv = self.advisories[record["advisory_id"]]
            choices = []
            for entry in self.release_entries(*key):
                if entry["yanked"]:
                    continue
                if compare_versions(record["ecosystem"], entry["version"], running) <= 0:
                    continue
                if self.advisory_matches(adv, entry["version"]):
                    continue
                choices.append(entry["version"])
            if not choices:
                continue
            choices = sort_versions(record["ecosystem"], choices)
            candidates.append(
                (
                    -self.exposure_weight(record, day),
                    dep_id,
                    record["advisory_id"],
                    record,
                    choices,
                )
            )
        candidates.sort(key=lambda item: (item[0], item[1], item[2]))
        used = {}
        upgrades = []
        for _, dep_id, _, record, choices in candidates:
            package_key = (dep_id, record["ecosystem"], record["package"])
            if package_key in upgraded:
                continue
            for version in choices:
                group = slot_group(dep_id, record["ecosystem"], record["package"], version)
                if group in used:
                    new_used = used
                else:
                    new_used = dict(used)
                    new_used[group] = True
                if len(new_used) > slots:
                    continue
                used = new_used
                upgraded.add(package_key)
                upgrade = {
                    "deployment_id": dep_id,
                    "ecosystem": record["ecosystem"],
                    "package": record["package"],
                    "version": version,
                }
                if STAGE == 1:
                    upgrade.pop("ecosystem")
                upgrades.append(upgrade)
                break
        view = {"day": day, "slots": slots, "upgrades": upgrades}
        return view

    def export_payload(self):
        if STAGE >= 4:
            self.ensure_current()
        payload = {
            "teams": self.teams,
            "tokens": self.tokens,
            "ever_tokens": sorted(self.ever_tokens),
            "deployments": self.deployments,
            "releases": [
                {"ecosystem": eco, "package": package, "entries": entries}
                for (eco, package), entries in self.releases.items()
            ],
            "advisories": self.advisories,
            "exposures": self.exposures,
            "plans": [plan for _, plan in sorted(self.plans.items())],
            "highest_day": self.highest_day,
            "idem": [
                {"caller": key[0], "key": key[1], **value}
                for key, value in self.idem.items()
            ],
        }
        if STAGE >= 3:
            payload["history_floor"] = self.history_floor
        if STAGE >= 4:
            payload["events"] = [dict(e) for e in self.events]
            payload["next_seq"] = self.next_seq
        return payload

    def export_document(self):
        payload = self.export_payload()
        body = canon(payload)
        digest = hashlib.sha256(body.encode()).hexdigest()
        return {"marker": EXPORT_MARKER, "digest": digest, "payload": payload}

    def import_document(self, document):
        if not isinstance(document, dict):
            raise Fail(422, "validation_failed")
        if set(document.keys()) != {"marker", "digest", "payload"}:
            raise Fail(422, "validation_failed")
        if document["marker"] != EXPORT_MARKER:
            raise Fail(422, "validation_failed")
        payload = document["payload"]
        if not isinstance(payload, dict):
            raise Fail(422, "validation_failed")
        body = canon(payload)
        digest = hashlib.sha256(body.encode()).hexdigest()
        if digest != document["digest"]:
            raise Fail(422, "validation_failed")
        fresh = State.from_payload(payload)
        self.__dict__.update(fresh.__dict__)

    @classmethod
    def from_payload(cls, payload):
        fresh = cls()
        fresh.teams = json.loads(json.dumps(payload["teams"]))
        fresh.tokens = json.loads(json.dumps(payload["tokens"]))
        fresh.ever_tokens = set(payload["ever_tokens"])
        fresh.deployments = json.loads(json.dumps(payload["deployments"]))
        fresh.releases = {
            (item["ecosystem"], item["package"]): item["entries"]
            for item in json.loads(json.dumps(payload["releases"]))
        }
        if STAGE >= 3:
            for entries in fresh.releases.values():
                for entry in entries:
                    entry.setdefault("requires", [])
        fresh.advisories = json.loads(json.dumps(payload["advisories"]))
        fresh.exposures = json.loads(json.dumps(payload["exposures"]))
        fresh.plans = {plan["day"]: plan for plan in json.loads(json.dumps(payload["plans"]))}
        fresh.highest_day = payload["highest_day"]
        fresh.idem = {
            (item["caller"], item["key"]): {
                "path": item["path"],
                "canon": item["canon"],
                "status": item["status"],
                "body": item["body"],
            }
            for item in payload["idem"]
        }
        if STAGE >= 3:
            own_history = "history_floor" in payload
            fresh.history_floor = payload["history_floor"] if own_history else payload["highest_day"]
            for dep in fresh.deployments.values():
                if "freezes" not in dep:
                    dep["freezes"] = []
                if "scans" in dep:
                    continue
                if dep.get("last_scan_day") is not None:
                    dep["scans"] = [{"day": dep["last_scan_day"], "packages": [dict(p) for p in dep["packages"]]}]
                else:
                    dep["scans"] = []
        if STAGE >= 4:
            fresh._replay_cache = {}
            for dep in fresh.deployments.values():
                for scan in dep.get("scans", []):
                    for p in scan["packages"]:
                        p.setdefault("ecosystem", "plain")
                for p in dep.get("packages", []):
                    p.setdefault("ecosystem", "plain")
            for adv in fresh.advisories.values():
                adv.setdefault("ecosystem", "plain")
                adv.setdefault("amended_day", None)
                adv.setdefault("withdrawn_day", None)
            if "events" in payload:
                fresh.events = json.loads(json.dumps(payload["events"]))
                if payload.get("next_seq") is not None:
                    fresh.next_seq = payload["next_seq"]
                else:
                    fresh.next_seq = max([e.get("seq", -1) for e in fresh.events] + [-1]) + 1
            else:
                fresh.events = build_legacy_events(fresh)
                fresh.next_seq = len(fresh.events)
                fresh.history_floor = payload["highest_day"]
            fresh.exposures = []
            fresh.ensure_current()
        return fresh


def build_legacy_events(state):
    items = []
    order = 0
    for adv_id, adv in state.advisories.items():
        items.append(
            (
                adv["published_day"],
                0,
                order,
                {
                    "day": adv["published_day"],
                    "type": "advisory_publish",
                    "advisory_id": adv_id,
                    "ecosystem": adv.get("ecosystem", "plain"),
                    "package": adv["package"],
                    "ranges": [dict(r) for r in adv["ranges"]],
                    "severity": adv["severity"],
                },
            )
        )
        order += 1
        if adv.get("exploited_day") is not None:
            items.append(
                (
                    adv["exploited_day"],
                    2,
                    order,
                    {
                        "day": adv["exploited_day"],
                        "type": "exploit",
                        "advisory_id": adv_id,
                        "exploited_day": adv["exploited_day"],
                    },
                )
            )
            order += 1
    for dep_id, dep in state.deployments.items():
        for scan in dep.get("scans", []):
            items.append(
                (
                    scan["day"],
                    1,
                    order,
                    {
                        "day": scan["day"],
                        "type": "scan",
                        "deployment_id": dep_id,
                        "packages": [
                            {
                                "ecosystem": p.get("ecosystem", "plain"),
                                "package": p["package"],
                                "version": p["version"],
                            }
                            for p in scan["packages"]
                        ],
                    },
                )
            )
            order += 1
    items.sort(key=lambda item: (item[0], item[1], item[2]))
    events = []
    for seq, (_, _, _, event) in enumerate(items):
        event["seq"] = seq
        events.append(event)
    return events


def days_for_severity(severity):
    if severity >= 90:
        return 7
    if severity >= 70:
        return 30
    if severity >= 40:
        return 90
    return 180


def dep_values(dep, day):
    crit = dep["base_criticality"]
    windows = dep["base_windows"]
    for change in dep["changes"]:
        if change["day"] <= day:
            if change["criticality"] is not None:
                crit = change["criticality"]
            if change["windows"] is not None:
                windows = change["windows"]
    return crit, windows


def slot_group(dep_id, eco, package, version):
    if eco == "plain":
        return ("plain", dep_id, package, version)
    parsed_key = canon(parse_version(eco, version)[1:])
    return ("shared", eco, package, parsed_key)


class App:
    def __init__(self):
        self.state = State()
        self.lock = threading.Lock()

    def reset(self, body):
        state = State()
        check_keys(body, {"teams", "deployments", "feed_token", "scanner_token", "ops_token"}, {"teams", "deployments", "feed_token", "scanner_token", "ops_token"})
        teams = body["teams"]
        if not isinstance(teams, list):
            raise Fail(422, "validation_failed")
        seen_team_ids = set()
        all_tokens = []
        for item in teams:
            check_keys(item, {"team_id", "token"}, {"team_id", "token"})
            team_id = need_id(item["team_id"])
            token = need_token(item["token"])
            if team_id in seen_team_ids:
                raise Fail(422, "validation_failed")
            seen_team_ids.add(team_id)
            state.teams[team_id] = token
            all_tokens.append(token)
        deployments = body["deployments"]
        if not isinstance(deployments, list):
            raise Fail(422, "validation_failed")
        seen_deps = set()
        for item in deployments:
            check_keys(item, {"deployment_id", "team_id", "criticality", "windows"}, {"deployment_id", "team_id", "criticality", "windows"})
            dep_id = need_id(item["deployment_id"])
            team_id = need_id(item["team_id"])
            if dep_id in seen_deps:
                raise Fail(422, "validation_failed")
            seen_deps.add(dep_id)
            if team_id not in state.teams:
                raise Fail(422, "validation_failed")
            crit = need_int(item["criticality"], 1, 5)
            windows = check_windows(item["windows"])
            state.deployments[dep_id] = {
                "team_id": team_id,
                "base_criticality": crit,
                "base_windows": windows,
                "changes": [],
                "packages": [],
                "last_scan_day": None,
                "freezes": [],
            }
            if STAGE >= 3:
                state.deployments[dep_id]["scans"] = []
        for field, caller in (("feed_token", "feed"), ("scanner_token", "scanner"), ("ops_token", "ops")):
            token = need_token(body[field])
            all_tokens.append(token)
            state.tokens[token] = caller
        if len(set(all_tokens)) != len(all_tokens):
            raise Fail(422, "validation_failed")
        for team_id, token in state.teams.items():
            state.tokens[token] = "team:" + team_id
        state.ever_tokens = set(all_tokens)
        state.highest_day = 0
        self.state = state

    def authenticate(self, headers):
        value = headers.get("Authorization")
        if not value or not value.startswith("Bearer "):
            raise Fail(401, "unauthenticated")
        token = value[len("Bearer "):]
        caller = self.state.caller_of(token)
        if caller is None:
            raise Fail(401, "unauthenticated")
        return caller

    def gate(self, caller, allowed):
        if caller in allowed:
            return
        if caller.startswith("team:") and "team" in allowed:
            return
        raise Fail(403, "forbidden")

    def require_id(self, value, kind):
        if not isinstance(value, str) or not ID_RE.match(value):
            raise Fail(404, "not_found")
        table = self.state.deployments if kind == "deployment" else self.state.advisories
        if value not in table:
            raise Fail(404, "not_found")
        return value

    def idem_gate(self, caller, path, body):
        key = self.headers.get("Idempotency-Key")
        if key is None:
            raise Fail(422, "validation_failed")
        if len(key.encode()) < 1 or len(key.encode()) > 200:
            raise Fail(422, "validation_failed")
        body_text = canon(body)
        stored = self.state.idem.get((caller, key))
        if stored is not None:
            if stored["path"] == path and stored["canon"] == body_text:
                raise Replay(stored["status"], stored["body"])
            raise Fail(409, "idempotency_key_reuse")
        return (caller, key, path, body_text)

    def record_idem(self, marker, status, body):
        caller, key, path, body_text = marker
        self.state.idem[(caller, key)] = {
            "path": path,
            "canon": body_text,
            "status": status,
            "body": body,
        }

    def check_stale(self, day):
        if day < self.state.highest_day:
            raise Fail(409, "stale_time")
        return day

    def check_stale_record(self, marker, day):
        if day < self.state.highest_day:
            response = (409, {"error": {"code": "stale_time", "message": "refused"}})
            self.record_idem(marker, *response)
            raise Replay(*response)
        return day

    def bump_day(self, day):
        if day > self.state.highest_day:
            self.state.highest_day = day


def read_body(handler):
    length = handler.headers.get("Content-Length")
    if length is None:
        raw = b""
    else:
        try:
            amount = int(length)
        except ValueError:
            raise Fail(422, "validation_failed")
        if amount < 0 or amount > 400 * 1024 * 1024:
            raise Fail(422, "validation_failed")
        raw = handler.rfile.read(amount)
    try:
        return json.loads(raw.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        raise Fail(422, "validation_failed")


def validate_ranges(raw, eco):
    if not isinstance(raw, list) or not (1 <= len(raw) <= 10):
        raise Fail(422, "validation_failed")
    ranges = []
    for item in raw:
        check_keys(item, {"introduced", "fixed"}, {"introduced", "fixed"})
        introduced = item["introduced"]
        fixed = item["fixed"]
        if introduced is not None:
            need_str(introduced)
            if parse_version(eco, introduced) is None:
                raise Fail(422, "validation_failed")
        if fixed is not None:
            need_str(fixed)
            if parse_version(eco, fixed) is None:
                raise Fail(422, "validation_failed")
        if introduced is not None and fixed is not None:
            if compare_versions(eco, introduced, fixed) >= 0:
                raise Fail(422, "validation_failed")
        ranges.append({"introduced": introduced, "fixed": fixed})
    return ranges


def validate_requires(raw, eco, own_package):
    if not isinstance(raw, list):
        raise Fail(422, "validation_failed")
    if len(raw) > 10:
        raise Fail(422, "validation_failed")
    seen = set()
    out = []
    for item in raw:
        check_keys(item, {"package", "range"}, {"package", "range"})
        package = need_name(item["package"])
        if package == own_package or package in seen:
            raise Fail(422, "validation_failed")
        seen.add(package)
        rng = item["range"]
        check_keys(rng, {"introduced", "fixed"}, {"introduced", "fixed"})
        introduced = rng["introduced"]
        fixed = rng["fixed"]
        if introduced is not None:
            need_str(introduced)
            if parse_version(eco, introduced) is None:
                raise Fail(422, "validation_failed")
        if fixed is not None:
            need_str(fixed)
            if parse_version(eco, fixed) is None:
                raise Fail(422, "validation_failed")
        if introduced is not None and fixed is not None:
            if compare_versions(eco, introduced, fixed) >= 0:
                raise Fail(422, "validation_failed")
        out.append({"package": package, "range": {"introduced": introduced, "fixed": fixed}})
    return out


def parse_as_of(app, query):
    if STAGE < 3 or "as_of" not in query:
        return None
    raw = query["as_of"][-1]
    if not re.match(r"^[0-9]+$", raw):
        raise Fail(422, "validation_failed")
    value = int(raw)
    if value < 0 or value > app.state.highest_day:
        raise Fail(422, "validation_failed")
    if value < app.state.history_floor:
        raise Fail(422, "validation_failed")
    return value


def parse_time(app, query):
    if STAGE < 4:
        return parse_as_of(app, query), None
    if "as_of" not in query:
        if "known" in query:
            raise Fail(422, "validation_failed")
        return None, None
    as_of = parse_as_of(app, query)
    known = None
    if "known" in query:
        raw = query["known"][-1]
        if not re.match(r"^[0-9]+$", raw):
            raise Fail(422, "validation_failed")
        value = int(raw)
        if value < as_of or value > app.state.highest_day:
            raise Fail(422, "validation_failed")
        if value < app.state.history_floor:
            raise Fail(422, "validation_failed")
        known = value
    return as_of, known


def dashboard_html():
    return """<!doctype html>
<html><head><meta charset="utf-8"><title>Exposure dashboard</title>
<style>body{font-family:sans-serif;margin:1rem}#exposures div{margin:.2rem 0}</style>
</head><body>
<label>Ops token <input data-testid="dashboard-token" id="token"></label>
<button data-testid="dashboard-open" id="open">Open</button>
<button data-testid="dashboard-refresh" id="refresh">Refresh</button>
<div data-testid="dashboard-error" id="error" style="color:#b00;display:none"></div>
<dl id="summary" style="display:none">
<dt>Day</dt><dd data-testid="summary-day" id="s-day">0</dd>
<dt>Open exposures</dt><dd data-testid="summary-open-exposures" id="s-open">0</dd>
<dt>Overdue</dt><dd data-testid="summary-overdue" id="s-overdue">0</dd>
<dt>Exploited open</dt><dd data-testid="summary-exploited-open" id="s-exploited">0</dd>
<dt>Risk</dt><dd data-testid="summary-risk" id="s-risk">0</dd>
</dl>
<select data-testid="exposures-ecosystem" id="eco">
<option value=""></option><option value="plain">plain</option>
<option value="wren">wren</option><option value="heron">heron</option>
<option value="crane">crane</option></select>
<div data-testid="exposures" id="exposures"></div>
<script>
let token="";
function setText(id,v){document.getElementById(id).textContent=String(v);}
function fail(msg){const e=document.getElementById("error");e.textContent=msg;e.style.display="block";document.getElementById("summary").style.display="none";document.getElementById("exposures").textContent="";}
function clearError(){const e=document.getElementById("error");e.textContent="";e.style.display="none";}
async function load(){
 const eco=document.getElementById("eco").value;
 const q=new URLSearchParams({limit:"50"});if(eco)q.set("ecosystem",eco);
 const h={Authorization:"Bearer "+token};
 const [sr,er]=await Promise.all([fetch("/summary",{headers:h}),fetch("/exposures?"+q,{headers:h})]);
 if(!sr.ok||!er.ok){fail("Not authorised");return;}
 const s=await sr.json();const e=await er.json();
 clearError();
 setText("s-day",s.day);setText("s-open",s.open_exposures);setText("s-overdue",s.overdue);
 setText("s-exploited",s.exploited_open);setText("s-risk",s.risk);
 document.getElementById("summary").style.display="block";
 const box=document.getElementById("exposures");box.textContent="";
 for(const x of e.exposures){
  const row=document.createElement("div");
  row.setAttribute("data-testid","exposure-"+x.deployment_id+"/"+x.advisory_id);
  const p=document.createElement("span");p.setAttribute("data-testid",row.getAttribute("data-testid")+"-package");p.textContent=x.ecosystem+" "+x.package;
  const v=document.createElement("span");v.setAttribute("data-testid",row.getAttribute("data-testid")+"-version");v.textContent=x.version;
  const d=document.createElement("span");d.setAttribute("data-testid",row.getAttribute("data-testid")+"-due");d.textContent=String(x.fix_by);
  const st=document.createElement("span");st.setAttribute("data-testid",row.getAttribute("data-testid")+"-state");st.textContent=x.exploited?"exploited":(x.overdue?"overdue":"open");
  row.append(p,v,d,st);box.append(row);
 }
}
document.getElementById("open").onclick=()=>{token=document.getElementById("token").value;load();};
document.getElementById("refresh").onclick=()=>{load();};
document.getElementById("eco").onchange=load;
</script></body></html>"""


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):
        pass

    def send_payload(self, status, body):
        if body is None:
            data = b""
        else:
            data = json.dumps(body).encode()
        self.send_response(status)
        if data:
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
        else:
            self.send_header("Content-Length", "0")
        self.end_headers()
        if data:
            self.wfile.write(data)

    def do_GET(self):
        self.handle_request("GET")

    def do_POST(self):
        self.handle_request("POST")

    def do_PUT(self):
        self.handle_request("PUT")

    def do_DELETE(self):
        self.handle_request("DELETE")

    def handle_request(self, method):
        app = self.server.app
        parts = urlsplit(self.path)
        path = parts.path
        query = parse_qs(parts.query, keep_blank_values=True)
        with app.lock:
            try:
                status, body = self.route(app, method, path, query)
            except Fail as err:
                status, body = err.status, err.body
            except Replay as replay:
                status, body = replay.status, replay.body
            except Handled:
                return
            except Exception:
                status, body = 500, {"error": {"code": "internal", "message": "internal error"}}
        self.send_payload(status, body)

    def route(self, app, method, path, query):
        app.headers = self.headers
        if path == "/health" and method == "GET":
            return 200, {"status": "ok"}
        if path == "/dashboard":
            if method != "GET":
                raise Fail(404, "not_found")
            if STAGE == 1:
                raise Fail(404, "not_found")
            data = dashboard_html().encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
            raise Handled()
        if path == "/_test/reset":
            if method != "POST":
                raise Fail(404, "not_found")
            body = read_body(self)
            app.reset(body)
            return 204, None
        if path == "/_test/export":
            if method != "GET":
                raise Fail(404, "not_found")
            return 200, app.state.export_document()
        if path == "/_test/import":
            if method != "POST":
                raise Fail(404, "not_found")
            body = read_body(self)
            app.state.import_document(body)
            return 204, None
        segments = [s for s in path.split("/") if s]
        if not segments:
            raise Fail(404, "not_found")
        head = segments[0]
        if head == "tokens":
            if method != "POST" or len(segments) != 1:
                raise Fail(404, "not_found")
            return app.tokens(self, query)
        if head == "releases":
            if method != "POST" or len(segments) != 1:
                raise Fail(404, "not_found")
            return app.releases(self, query)
        if head == "advisories":
            return app.advisories(self, method, segments, query)
        if head == "deployments":
            return app.deployments(self, method, segments, query)
        if head == "exposures":
            if method != "GET" or len(segments) != 1:
                raise Fail(404, "not_found")
            return app.exposures(self, query)
        if head == "plans":
            if method != "POST" or len(segments) != 1:
                raise Fail(404, "not_found")
            return app.plans(self, query)
        if head == "summary":
            if method != "GET" or len(segments) != 1:
                raise Fail(404, "not_found")
            return app.summary(self, query)
        if head == "yanks":
            if method != "POST" or len(segments) != 1:
                raise Fail(404, "not_found")
            if STAGE == 1:
                raise Fail(404, "not_found")
            return app.yanks(self, query)
        if head == "freezes":
            if method != "POST" or len(segments) != 1:
                raise Fail(404, "not_found")
            if STAGE == 1:
                raise Fail(404, "not_found")
            return app.freezes(self, query)
        if head == "acceptances":
            if method != "POST" or len(segments) != 1:
                raise Fail(404, "not_found")
            if STAGE < 4:
                raise Fail(404, "not_found")
            return app.acceptances(self, query)
        raise Fail(404, "not_found")


def bind_handlers():
    def tokens(app, handler, query):
        caller = app.authenticate(handler.headers)
        app.gate(caller, {"ops"})
        body = read_body(handler)
        check_keys(body, {"token", "day", "role", "team_id"}, {"token", "day"})
        token = need_token(body["token"])
        day = need_int(body["day"], 0)
        has_role = "role" in body
        has_team = "team_id" in body
        if has_role == has_team:
            raise Fail(422, "validation_failed")
        if has_role:
            role = body["role"]
            if role not in ("feed", "scanner"):
                raise Fail(422, "validation_failed")
            target = role
            view = {"role": role}
        else:
            team_id = need_id(body["team_id"])
            target = "team:" + team_id
            view = {"team_id": team_id}
        header = getattr(handler, "_idem", None)
        app.headers = handler.headers
        marker = app.idem_gate(caller, "/tokens", body)
        app.check_stale_record(marker, day)
        if has_team and team_id not in app.state.teams:
            response = (404, {"error": {"code": "not_found", "message": "refused"}})
            app.record_idem(marker, *response)
            return response
        if token in app.state.ever_tokens:
            response = (409, {"error": {"code": "token_taken", "message": "refused"}})
            app.record_idem(marker, *response)
            return response
        old = app.state.teams.get(team_id) if has_team else None
        if has_team:
            if old is not None:
                app.state.tokens.pop(old, None)
            app.state.teams[team_id] = token
        else:
            for existing, who in list(app.state.tokens.items()):
                if who == target:
                    app.state.tokens.pop(existing, None)
        app.state.tokens[token] = target
        app.state.ever_tokens.add(token)
        app.bump_day(day)
        app.state.log_event(day, "other")
        response = (200, {"token": {**view, "day": day}})
        app.record_idem(marker, *response)
        return response

    def releases(app, handler, query):
        caller = app.authenticate(handler.headers)
        app.gate(caller, {"feed"})
        body = read_body(handler)
        allowed = package_allowed() + ("day",) + (("requires",) if STAGE >= 3 else ())
        check_keys(body, allowed, ("package", "version", "day"))
        eco = need_ecosystem(body.get("ecosystem"))
        package = need_name(body["package"])
        version = need_str(body["version"])
        if parse_version(eco, version) is None:
            raise Fail(422, "validation_failed")
        requires = []
        if STAGE >= 3:
            if "requires" in body:
                requires = validate_requires(body["requires"], eco, package)
        day = need_int(body["day"], 0)
        marker = app.idem_gate(caller, "/releases", body)
        app.check_stale_record(marker, day)
        if app.state.find_release(eco, package, version) is not None:
            response = (409, {"error": {"code": "already_released", "message": "refused"}})
            app.record_idem(marker, *response)
            return response
        record = {"version": version, "day": day, "yanked": False}
        if STAGE >= 3:
            record["requires"] = requires
        app.state.releases.setdefault((eco, package), []).append(record)
        app.bump_day(day)
        app.state.log_event(day, "other")
        view = {"package": package, "version": version, "day": day}
        if STAGE >= 2:
            view = {"ecosystem": eco, **view}
        if STAGE >= 3:
            view["requires"] = [{"package": r["package"], "range": dict(r["range"])} for r in requires]
        response = (201, {"release": view})
        app.record_idem(marker, *response)
        return response

    def advisories(app, handler, method, segments, query):
        if len(segments) == 1 and method == "POST":
            caller = app.authenticate(handler.headers)
            app.gate(caller, {"feed"})
            body = read_body(handler)
            check_keys(body, ("advisory_id", "package", "ranges", "severity", "likelihood", "day") + eco_fields(), ("advisory_id", "package", "ranges", "severity", "likelihood", "day"))
            eco = need_ecosystem(body.get("ecosystem"))
            advisory_id = need_id(body["advisory_id"])
            package = need_name(body["package"])
            ranges = validate_ranges(body["ranges"], eco)
            severity = need_int(body["severity"], 0, 100)
            likelihood = need_int(body["likelihood"], 0, 1000)
            day = need_int(body["day"], 0)
            marker = app.idem_gate(caller, "/advisories", body)
            app.check_stale_record(marker, day)
            if advisory_id in app.state.advisories:
                response = (409, {"error": {"code": "already_exists", "message": "refused"}})
                app.record_idem(marker, *response)
                return response
            record = {
                "ecosystem": eco,
                "package": package,
                "ranges": ranges,
                "severity": severity,
                "likelihood": likelihood,
                "published_day": day,
                "exploited_day": None,
            }
            if STAGE >= 4:
                record["amended_day"] = None
                record["withdrawn_day"] = None
            app.state.advisories[advisory_id] = record
            if STAGE >= 4:
                app.state.log_event(
                    day,
                    "advisory_publish",
                    advisory_id=advisory_id,
                    ecosystem=eco,
                    package=package,
                    ranges=[dict(r) for r in ranges],
                    severity=severity,
                )
            else:
                app.state.open_from_advisory(advisory_id, day)
            app.bump_day(day)
            response = (201, {"advisory": advisory_view(advisory_id, record)})
            app.record_idem(marker, *response)
            return response
        if len(segments) == 2 and method == "GET":
            caller = app.authenticate(handler.headers)
            app.gate(caller, {"ops"})
            advisory_id = app.require_id(segments[1], "advisory")
            record = app.state.advisories[advisory_id]
            return 200, {"advisory": advisory_view(advisory_id, record)}
        if len(segments) == 3 and segments[2] == "exploited" and method == "POST":
            caller = app.authenticate(handler.headers)
            app.gate(caller, {"feed"})
            advisory_id = app.require_id(segments[1], "advisory")
            body = read_body(handler)
            allowed = {"day", "since"} if STAGE >= 4 else {"day"}
            check_keys(body, allowed, {"day"})
            day = need_int(body["day"], 0)
            since = None
            if STAGE >= 4 and "since" in body:
                since = need_int(body["since"], 0, day)
            marker = app.idem_gate(caller, "/advisories/" + segments[1] + "/exploited", body)
            app.check_stale_record(marker, day)
            record = app.state.advisories[advisory_id]
            if STAGE >= 4 and record.get("withdrawn_day") is not None:
                response = (409, {"error": {"code": "withdrawn", "message": "refused"}})
                app.record_idem(marker, *response)
                return response
            if STAGE >= 4 and since is not None and since < record["published_day"]:
                response = (409, {"error": {"code": "before_publication", "message": "refused"}})
                app.record_idem(marker, *response)
                return response
            if record["exploited_day"] is not None:
                response = (409, {"error": {"code": "already_exploited", "message": "refused"}})
                app.record_idem(marker, *response)
                return response
            exploited_day = since if since is not None else day
            record["exploited_day"] = exploited_day
            if STAGE >= 4:
                app.state.log_event(
                    day,
                    "exploit",
                    advisory_id=advisory_id,
                    exploited_day=exploited_day,
                )
            app.bump_day(day)
            response = (200, {"advisory": advisory_view(advisory_id, record)})
            app.record_idem(marker, *response)
            return response
        if STAGE >= 4 and len(segments) == 3 and segments[2] == "amendments" and method == "POST":
            caller = app.authenticate(handler.headers)
            app.gate(caller, {"feed"})
            advisory_id = app.require_id(segments[1], "advisory")
            record = app.state.advisories[advisory_id]
            body = read_body(handler)
            check_keys(body, {"day", "ranges", "severity"}, {"day"})
            if "ranges" not in body and "severity" not in body:
                raise Fail(422, "validation_failed")
            day = need_int(body["day"], 0)
            ranges = None
            if "ranges" in body:
                ranges = validate_ranges(body["ranges"], record["ecosystem"])
            severity = None
            if "severity" in body:
                severity = need_int(body["severity"], 0, 100)
            marker = app.idem_gate(caller, "/advisories/" + segments[1] + "/amendments", body)
            app.check_stale_record(marker, day)
            if record.get("withdrawn_day") is not None:
                response = (409, {"error": {"code": "withdrawn", "message": "refused"}})
                app.record_idem(marker, *response)
                return response
            if ranges is not None:
                record["ranges"] = ranges
            if severity is not None:
                record["severity"] = severity
            record["amended_day"] = day
            app.state.log_event(
                day,
                "advisory_amend",
                advisory_id=advisory_id,
                ranges=[dict(r) for r in record["ranges"]],
                severity=record["severity"],
            )
            app.bump_day(day)
            response = (200, {"advisory": advisory_view(advisory_id, record)})
            app.record_idem(marker, *response)
            return response
        if STAGE >= 4 and len(segments) == 3 and segments[2] == "withdrawal" and method == "POST":
            caller = app.authenticate(handler.headers)
            app.gate(caller, {"feed"})
            advisory_id = app.require_id(segments[1], "advisory")
            record = app.state.advisories[advisory_id]
            body = read_body(handler)
            check_keys(body, {"day"}, {"day"})
            day = need_int(body["day"], 0)
            marker = app.idem_gate(caller, "/advisories/" + segments[1] + "/withdrawal", body)
            app.check_stale_record(marker, day)
            if record.get("withdrawn_day") is not None:
                response = (409, {"error": {"code": "withdrawn", "message": "refused"}})
                app.record_idem(marker, *response)
                return response
            record["withdrawn_day"] = day
            app.state.log_event(day, "advisory_withdraw", advisory_id=advisory_id)
            app.bump_day(day)
            response = (200, {"advisory": advisory_view(advisory_id, record)})
            app.record_idem(marker, *response)
            return response
        raise Fail(404, "not_found")

    def advisory_view(advisory_id, record):
        view = {"advisory_id": advisory_id}
        if STAGE >= 2:
            view["ecosystem"] = record["ecosystem"]
        view.update(
            {
                "package": record["package"],
                "ranges": [dict(r) for r in record["ranges"]],
                "severity": record["severity"],
                "likelihood": record["likelihood"],
                "published_day": record["published_day"],
                "exploited_day": record["exploited_day"],
            }
        )
        if STAGE >= 4:
            view["amended_day"] = record.get("amended_day")
            view["withdrawn_day"] = record.get("withdrawn_day")
        return view

    def deployments(app, handler, method, segments, query):
        if len(segments) == 2 and method == "GET":
            caller = app.authenticate(handler.headers)
            app.gate(caller, {"ops", "team"})
            dep_id = app.require_id(segments[1], "deployment")
            dep = app.state.deployments[dep_id]
            if caller.startswith("team:") and caller != "team:" + dep["team_id"]:
                raise Fail(404, "not_found")
            as_of = parse_as_of(app, query)
            day = as_of if as_of is not None else app.state.highest_day
            return 200, {"deployment": app.state.deployment_record(dep_id, day)}
        if len(segments) == 3 and segments[2] == "scans" and method == "POST":
            caller = app.authenticate(handler.headers)
            app.gate(caller, {"scanner"})
            dep_id = app.require_id(segments[1], "deployment")
            body = read_body(handler)
            check_keys(body, {"day", "packages"}, {"day", "packages"})
            day = need_int(body["day"], 0)
            raw_packages = body["packages"]
            if not isinstance(raw_packages, list):
                raise Fail(422, "validation_failed")
            packages = []
            seen = set()
            for item in raw_packages:
                check_keys(item, package_allowed(), ("package", "version"))
                eco = need_ecosystem(item.get("ecosystem"))
                package = need_name(item["package"])
                version = need_str(item["version"])
                if parse_version(eco, version) is None:
                    raise Fail(422, "validation_failed")
                if (eco, package) in seen:
                    raise Fail(422, "validation_failed")
                seen.add((eco, package))
                packages.append({"ecosystem": eco, "package": package, "version": version})
            app.headers = handler.headers
            marker = app.idem_gate(caller, "/deployments/" + segments[1] + "/scans", body)
            if STAGE >= 4:
                if day < app.state.highest_day - SCAN_LATE or day < app.state.history_floor:
                    response = (409, {"error": {"code": "stale_time", "message": "refused"}})
                    app.record_idem(marker, *response)
                    return response
            else:
                app.check_stale_record(marker, day)
            for entry in packages:
                if not app.state.package_released(entry["ecosystem"], entry["package"], entry["version"]):
                    response = (409, {"error": {"code": "unknown_release", "message": "refused"}})
                    app.record_idem(marker, *response)
                    return response
            dep = app.state.deployments[dep_id]
            if STAGE >= 3:
                dep.setdefault("scans", []).append(
                    {"day": day, "packages": [dict(p) for p in packages]}
                )
            if STAGE >= 4:
                app.state.log_event(
                    day,
                    "scan",
                    deployment_id=dep_id,
                    packages=[dict(p) for p in packages],
                )
                app.bump_day(day)
                app.state.ensure_current()
            else:
                dep["packages"] = packages
                dep["last_scan_day"] = day
                app.state.reconcile_deployment(dep_id, day)
                app.bump_day(day)
            response = (200, {"deployment": app.state.deployment_record(dep_id, app.state.highest_day)})
            app.record_idem(marker, *response)
            return response
        if len(segments) == 3 and segments[2] == "changes" and method == "POST":
            caller = app.authenticate(handler.headers)
            app.gate(caller, {"ops"})
            dep_id = app.require_id(segments[1], "deployment")
            body = read_body(handler)
            check_keys(body, {"day", "criticality", "windows"}, {"day"})
            day = need_int(body["day"], 0)
            if "criticality" not in body and "windows" not in body:
                raise Fail(422, "validation_failed")
            crit = None
            windows = None
            if "criticality" in body:
                crit = need_int(body["criticality"], 1, 5)
            if "windows" in body:
                windows = check_windows(body["windows"])
            marker = app.idem_gate(caller, "/deployments/" + segments[1] + "/changes", body)
            app.check_stale_record(marker, day)
            app.state.deployments[dep_id]["changes"].append(
                {"day": day, "criticality": crit, "windows": windows}
            )
            app.bump_day(day)
            app.state.log_event(day, "other")
            response = (200, {"deployment": app.state.deployment_record(dep_id, day)})
            app.record_idem(marker, *response)
            return response
        raise Fail(404, "not_found")

    def exposures(app, handler, query):
        caller = app.authenticate(handler.headers)
        app.gate(caller, {"ops", "team"})
        deployment_filter = None
        if "deployment_id" in query:
            deployment_filter = query["deployment_id"][-1]
        ecosystem_filter = None
        if STAGE >= 2 and "ecosystem" in query:
            ecosystem_filter = query["ecosystem"][-1]
            if ecosystem_filter not in ECOSYSTEMS:
                raise Fail(422, "validation_failed")
        limit = 100
        if "limit" in query:
            raw_limit = query["limit"][-1]
            if not re.match(r"^[0-9]+$", raw_limit):
                raise Fail(422, "validation_failed")
            limit = int(raw_limit)
            if limit < 1 or limit > 500:
                raise Fail(422, "validation_failed")
        after = None
        if "after" in query:
            raw_after = query["after"][-1]
            if raw_after.count("/") != 1:
                raise Fail(422, "validation_failed")
            left, right = raw_after.split("/")
            if not ID_RE.match(left) or not ID_RE.match(right):
                raise Fail(422, "validation_failed")
            after = (left, right)
        as_of, known = parse_time(app, query)
        if deployment_filter is not None:
            if not ID_RE.match(deployment_filter) or deployment_filter not in app.state.deployments:
                raise Fail(404, "not_found")
            dep = app.state.deployments[deployment_filter]
            if caller.startswith("team:") and caller != "team:" + dep["team_id"]:
                raise Fail(404, "not_found")
        day = as_of if as_of is not None else app.state.highest_day
        rep = None
        if STAGE >= 4:
            cutoff = app.state.known_cutoff(known) if known is not None else None
            rep = app.state.replay(day, cutoff)
            rows = list(rep["open_intervals"])
        else:
            rows = []
            for record in app.state.exposures:
                if STAGE >= 3:
                    if record["opened_day"] > day:
                        continue
                    if record["closed_day"] is not None and record["closed_day"] <= day:
                        continue
                elif record["closed_day"] is not None:
                    continue
                rows.append(record)
        filtered = []
        for record in rows:
            dep_id = record["deployment_id"]
            if deployment_filter is not None and dep_id != deployment_filter:
                continue
            if ecosystem_filter is not None and record["ecosystem"] != ecosystem_filter:
                continue
            dep = app.state.deployments[dep_id]
            if caller.startswith("team:") and caller != "team:" + dep["team_id"]:
                continue
            filtered.append(record)
        filtered.sort(key=lambda r: (r["deployment_id"], r["advisory_id"]))
        if after is not None:
            filtered = [r for r in filtered if (r["deployment_id"], r["advisory_id"]) > after]
        has_more = len(filtered) > limit
        filtered = filtered[:limit]
        if STAGE >= 4:
            views = [app.state.exposure_view_stage4(r, day, rep) for r in filtered]
        elif STAGE >= 3:
            views = [app.state.exposure_view(r, day) for r in filtered]
        else:
            views = [app.state.exposure_view(r) for r in filtered]
        return 200, {"exposures": views, "has_more": has_more}

    def plans(app, handler, query):
        caller = app.authenticate(handler.headers)
        app.gate(caller, {"ops"})
        body = read_body(handler)
        check_keys(body, {"day", "slots"}, {"day", "slots"})
        day = need_int(body["day"], 0)
        slots = need_int(body["slots"], 0, 1000)
        marker = app.idem_gate(caller, "/plans", body)
        app.check_stale_record(marker, day)
        if day in app.state.plans:
            response = (409, {"error": {"code": "already_planned", "message": "refused"}})
            app.record_idem(marker, *response)
            return response
        view = app.state.build_plan(day, slots)
        app.state.plans[day] = view
        app.bump_day(day)
        app.state.log_event(day, "other")
        response = (201, {"plan": view})
        app.record_idem(marker, *response)
        return response

    def summary(app, handler, query):
        caller = app.authenticate(handler.headers)
        app.gate(caller, {"ops"})
        as_of, known = parse_time(app, query)
        day = as_of if as_of is not None else app.state.highest_day
        open_count = 0
        overdue = 0
        exploited_open = 0
        risk = 0
        if STAGE >= 4:
            cutoff = app.state.known_cutoff(known) if known is not None else None
            rep = app.state.replay(day, cutoff)
            records = rep["open_intervals"]
            for record in records:
                facts = app.state.exposure_facts_stage4(record, day, rep)
                open_count += 1
                if facts["exploited"]:
                    exploited_open += 1
                if facts["overdue"]:
                    overdue += 1
                risk += facts["weight"]
            return 200, {
                "day": day,
                "open_exposures": open_count,
                "overdue": overdue,
                "exploited_open": exploited_open,
                "risk": risk,
            }
        for record in app.state.exposures:
            if STAGE >= 3:
                if record["opened_day"] > day:
                    continue
                if record["closed_day"] is not None and record["closed_day"] <= day:
                    continue
            elif record["closed_day"] is not None:
                continue
            open_count += 1
            adv = app.state.advisories[record["advisory_id"]]
            if STAGE >= 3:
                exploited_now = adv["exploited_day"] is not None and adv["exploited_day"] <= day
            else:
                exploited_now = adv["exploited_day"] is not None
            if exploited_now:
                exploited_open += 1
            if day > record["fix_by"]:
                overdue += 1
            risk += app.state.exposure_weight(record, day)
        return 200, {
            "day": day,
            "open_exposures": open_count,
            "overdue": overdue,
            "exploited_open": exploited_open,
            "risk": risk,
        }

    def yanks(app, handler, query):
        caller = app.authenticate(handler.headers)
        app.gate(caller, {"feed"})
        body = read_body(handler)
        check_keys(body, package_allowed() + ("day",), ("package", "version", "day"))
        eco = need_ecosystem(body.get("ecosystem"))
        package = need_name(body["package"])
        version = need_str(body["version"])
        if parse_version(eco, version) is None:
            raise Fail(422, "validation_failed")
        day = need_int(body["day"], 0)
        marker = app.idem_gate(caller, "/yanks", body)
        app.check_stale_record(marker, day)
        entry = app.state.find_release(eco, package, version)
        if entry is None:
            response = (409, {"error": {"code": "unknown_release", "message": "refused"}})
            app.record_idem(marker, *response)
            return response
        if entry["yanked"]:
            response = (409, {"error": {"code": "already_yanked", "message": "refused"}})
            app.record_idem(marker, *response)
            return response
        entry["yanked"] = True
        app.bump_day(day)
        app.state.log_event(day, "other")
        view = {"ecosystem": eco, "package": package, "version": entry["version"], "day": day}
        response = (200, {"yank": view})
        app.record_idem(marker, *response)
        return response

    def freezes(app, handler, query):
        caller = app.authenticate(handler.headers)
        app.gate(caller, {"ops", "team"})
        body = read_body(handler)
        check_keys(body, {"deployment_id", "from", "until", "day"}, {"deployment_id", "from", "until", "day"})
        dep_id = need_id(body["deployment_id"])
        start = need_int(body["from"], 0)
        until = need_int(body["until"], 0)
        day = need_int(body["day"], 0)
        if start < day or until < start:
            raise Fail(422, "validation_failed")
        marker = app.idem_gate(caller, "/freezes", body)
        app.check_stale_record(marker, day)
        if dep_id not in app.state.deployments:
            response = (404, {"error": {"code": "not_found", "message": "refused"}})
            app.record_idem(marker, *response)
            return response
        dep = app.state.deployments[dep_id]
        if caller.startswith("team:") and caller != "team:" + dep["team_id"]:
            response = (404, {"error": {"code": "not_found", "message": "refused"}})
            app.record_idem(marker, *response)
            return response
        dep["freezes"].append({"from": start, "until": until, "day": day})
        app.bump_day(day)
        app.state.log_event(day, "other")
        view = {"deployment_id": dep_id, "from": start, "until": until, "day": day}
        response = (201, {"freeze": view})
        app.record_idem(marker, *response)
        return response

    def acceptances(app, handler, query):
        caller = app.authenticate(handler.headers)
        app.gate(caller, {"ops", "team"})
        body = read_body(handler)
        check_keys(
            body,
            {"deployment_id", "advisory_id", "until", "day"},
            {"deployment_id", "advisory_id", "until", "day"},
        )
        dep_id = need_id(body["deployment_id"])
        adv_id = need_id(body["advisory_id"])
        until = need_int(body["until"], 0)
        day = need_int(body["day"], 0)
        if until < day:
            raise Fail(422, "validation_failed")
        marker = app.idem_gate(caller, "/acceptances", body)
        app.check_stale_record(marker, day)
        if dep_id not in app.state.deployments:
            response = (404, {"error": {"code": "not_found", "message": "refused"}})
            app.record_idem(marker, *response)
            return response
        dep = app.state.deployments[dep_id]
        if caller.startswith("team:") and caller != "team:" + dep["team_id"]:
            response = (404, {"error": {"code": "not_found", "message": "refused"}})
            app.record_idem(marker, *response)
            return response
        rep = app.state.replay(app.state.highest_day, None)
        open_now = any(
            record["deployment_id"] == dep_id and record["advisory_id"] == adv_id
            for record in rep["open_intervals"]
        )
        if not open_now:
            response = (409, {"error": {"code": "not_exposed", "message": "refused"}})
            app.record_idem(marker, *response)
            return response
        app.state.log_event(
            day,
            "acceptance",
            deployment_id=dep_id,
            advisory_id=adv_id,
            until=until,
        )
        app.bump_day(day)
        view = {
            "deployment_id": dep_id,
            "advisory_id": adv_id,
            "from": day,
            "until": until,
        }
        response = (201, {"acceptance": view})
        app.record_idem(marker, *response)
        return response

    return {
        "tokens": tokens,
        "releases": releases,
        "advisories": advisories,
        "deployments": deployments,
        "exposures": exposures,
        "plans": plans,
        "summary": summary,
        "yanks": yanks,
        "freezes": freezes,
        "acceptances": acceptances,
    }


def build_app():
    app = App()
    handlers = bind_handlers()
    for name, func in handlers.items():
        setattr(App, name, func)
    return app


def main():
    port = int(os.environ.get("PORT", "8200"))
    app = build_app()
    server = ThreadingHTTPServer(("0.0.0.0", port), Handler)
    server.app = app
    server.serve_forever()


if __name__ == "__main__":
    main()
