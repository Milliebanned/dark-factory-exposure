import argparse
import http.client
import itertools
import functools
import json
import random
import sys
import urllib.parse

from versions import ECOSYSTEMS, compare_versions, parse_version

VERSIONS = {
    "plain": ["1.0.0", "1.2.0", "1.10.0", "2.0.0", "0.9.9"],
    "wren": ["1.0.0-rc.1", "1.0.0", "1.2.0-alpha", "1.2.0", "1.10.0"],
    "heron": ["1.0.dev0", "1.0a1", "1.0", "1.2", "2.0.post1"],
    "crane": ["1.0~rc1", "1.0", "1.2-1", "1.10", "2:0.9-1"],
}


class Client:
    def __init__(self, base):
        parts = urllib.parse.urlsplit(base)
        self.host = parts.hostname
        self.port = parts.port or 80
        self.prefix = parts.path.rstrip("/")

    def request(self, method, path, body=None, token=None, headers=None, raw=None):
        conn = http.client.HTTPConnection(self.host, self.port, timeout=10)
        hdrs = {}
        if token is not None:
            hdrs["Authorization"] = "Bearer " + token
        if body is not None or raw is not None:
            hdrs["Content-Type"] = "application/json"
        if headers:
            hdrs.update(headers)
        if raw is not None:
            payload = raw
        elif body is not None:
            payload = json.dumps(body)
        else:
            payload = None
        conn.request(method, self.prefix + path, body=payload, headers=hdrs)
        resp = conn.getresponse()
        text = resp.read().decode("utf-8", "replace")
        conn.close()
        try:
            parsed = json.loads(text) if text else None
        except ValueError:
            parsed = text
        return resp.status, parsed


def slot_key(upgrade):
    eco = upgrade.get("ecosystem", "plain")
    version = upgrade["version"]
    if eco == "plain":
        return ("plain", upgrade["deployment_id"], upgrade["package"], version)
    parsed = parse_version(eco, version)
    return ("shared", eco, upgrade["package"], json.dumps(parsed[1:], sort_keys=True))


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


def check_plan(plan_view, state_payload, stage):
    if stage >= 3:
        return check_plan3(plan_view, state_payload)
    day = plan_view["day"]
    slots = plan_view["slots"]
    upgrades = plan_view["upgrades"]
    errors = []
    deployments = state_payload["deployments"]
    releases = {
        (item["ecosystem"], item["package"]): item["entries"]
        for item in state_payload["releases"]
    }
    advisories = state_payload["advisories"]
    used = set()
    seen_pairs = set()
    for upgrade in upgrades:
        eco = upgrade.get("ecosystem", "plain")
        dep_id = upgrade.get("deployment_id")
        package = upgrade.get("package")
        version = upgrade.get("version")
        if dep_id not in deployments:
            errors.append("unknown deployment " + str(dep_id))
            continue
        dep = deployments[dep_id]
        crit, windows = dep_values(dep, day)
        if day % 7 not in windows:
            errors.append("window excludes day for " + dep_id)
        for freeze in dep.get("freezes", []):
            if freeze["from"] <= day <= freeze["until"]:
                errors.append("deployment frozen " + dep_id)
        running = None
        for p in dep["packages"]:
            if p.get("ecosystem", "plain") == eco and p["package"] == package:
                running = p["version"]
        if running is None:
            errors.append("package not run " + str(package))
            continue
        pair = (dep_id, eco, package)
        if pair in seen_pairs:
            errors.append("duplicate deployment+package " + str(pair))
        seen_pairs.add(pair)
        entries = releases.get((eco, package), [])
        match = [e for e in entries if compare_versions(eco, e["version"], version) == 0]
        if not match:
            errors.append("upgrade not released " + str(version))
            continue
        entry = match[0]
        released_text = entry["version"]
        if version != released_text:
            errors.append("upgrade version text is not the released text")
        if entry["yanked"]:
            errors.append("upgrade to yanked release")
        if compare_versions(eco, version, running) <= 0:
            errors.append("upgrade not newer than running")
        used.add(slot_key(upgrade))
    if len(used) > slots:
        errors.append("too many slots: %d > %d" % (len(used), slots))
    if not errors and len(used) < slots:
        for record in state_payload["exposures"]:
            if record["closed_day"] is not None:
                continue
            dep_id = record["deployment_id"]
            eco = record.get("ecosystem", "plain")
            package = record["package"]
            pair = (dep_id, eco, package)
            if pair in seen_pairs:
                continue
            dep = deployments[dep_id]
            crit, windows = dep_values(dep, day)
            if day % 7 not in windows:
                continue
            if any(f["from"] <= day <= f["until"] for f in dep.get("freezes", [])):
                continue
            running = None
            for p in dep["packages"]:
                if p.get("ecosystem", "plain") == eco and p["package"] == package:
                    running = p["version"]
            if running is None:
                continue
            adv = advisories[record["advisory_id"]]
            for entry in releases.get((eco, package), []):
                if entry["yanked"]:
                    continue
                if compare_versions(eco, entry["version"], running) <= 0:
                    continue
                inside = False
                for rng in adv["ranges"]:
                    if rng["introduced"] is not None and compare_versions(eco, entry["version"], rng["introduced"]) < 0:
                        continue
                    if rng["fixed"] is not None and compare_versions(eco, entry["version"], rng["fixed"]) >= 0:
                        continue
                    inside = True
                    break
                if inside:
                    continue
                candidate = {"deployment_id": dep_id, "ecosystem": eco, "package": package, "version": entry["version"]}
                if len(used | {slot_key(candidate)}) <= slots:
                    errors.append("rule 4: further closing upgrade exists for %s %s %s" % (dep_id, package, entry["version"]))
                    break
            if errors:
                break
    return errors


def _candidate_upgrades(state, dep_id, fixed_keys, day=None):
    dep = state.deployments[dep_id]
    out = []
    for p in sorted(dep["packages"], key=lambda x: (x.get("ecosystem", "plain"), x["package"])):
        eco = p.get("ecosystem", "plain")
        key = (eco, p["package"])
        if key in fixed_keys:
            continue
        versions = []
        for entry in state.release_entries(eco, p["package"]):
            if entry.get("yanked"):
                continue
            if compare_versions(eco, entry["version"], p["version"]) <= 0:
                continue
            versions.append(entry["version"])
        versions = sorted(set(versions), key=functools.cmp_to_key(lambda a, b: compare_versions(eco, a, b)))
        if versions:
            out.append((key, versions))
    return out


def brute_set_closes(state, dep_id, target_record, plan_norm, slots):
    """Independent brute-force judge: is there a non-empty set of upgrades for dep_id
    which, added to plan_norm together, obeys rule 3 and slot budget and closes target?"""
    dep = state.deployments[dep_id]
    fixed = [u for u in plan_norm if u["deployment_id"] == dep_id]
    fixed_keys = {(u["ecosystem"], u["package"]) for u in fixed}
    tkey = (target_record["ecosystem"], target_record["package"])
    if tkey in fixed_keys:
        return False
    running = {(p.get("ecosystem", "plain"), p["package"]): p["version"] for p in dep["packages"]}
    if tkey not in running:
        return False
    adv = state.advisories[target_record["advisory_id"]]
    cands = _candidate_upgrades(state, dep_id, fixed_keys)
    choices = [[None] + [v for v in versions] for (key, versions) in cands]
    for combo in itertools.product(*choices):
        selected = []
        for (key, versions), v in zip(cands, combo):
            if v is not None:
                selected.append({"deployment_id": dep_id, "ecosystem": key[0], "package": key[1], "version": v})
        if not selected:
            continue
        if state.slot_count(plan_norm + selected) > slots:
            continue
        if not state.rule3_ok(dep_id, fixed + selected):
            continue
        newv = running[tkey]
        for u in selected:
            if (u["ecosystem"], u["package"]) == tkey:
                newv = u["version"]
        if not state.advisory_matches(adv, newv):
            return True
    return False


def check_plan3(plan_view, state_payload):
    from model import State as RefState
    state = RefState.from_payload(state_payload)
    day = plan_view["day"]
    slots = plan_view["slots"]
    upgrades = plan_view["upgrades"]
    errors = []
    norm = []
    for u in upgrades:
        norm.append({
            "deployment_id": u.get("deployment_id"),
            "ecosystem": u.get("ecosystem", "plain"),
            "package": u.get("package"),
            "version": u.get("version"),
        })
    pairs = [(u["deployment_id"], u["ecosystem"], u["package"]) for u in norm]
    if len(set(pairs)) != len(pairs):
        errors.append("duplicate deployment+package upgrade")
    for u in norm:
        dep_id = u["deployment_id"]
        if dep_id not in state.deployments:
            errors.append("unknown deployment " + str(dep_id))
            continue
        dep = state.deployments[dep_id]
        crit, windows = dep_values(dep, day)
        if day % 7 not in windows:
            errors.append("window excludes day for " + dep_id)
        if state.is_frozen(dep_id, day):
            errors.append("deployment frozen " + dep_id)
        running = None
        for pk in dep["packages"]:
            if (pk.get("ecosystem", "plain"), pk["package"]) == (u["ecosystem"], u["package"]):
                running = pk["version"]
        if running is None:
            errors.append("package not run " + str(u["package"]))
            continue
        entry = state.find_release(u["ecosystem"], u["package"], u["version"])
        if entry is None:
            errors.append("upgrade not released " + str(u["version"]))
            continue
        if u["version"] != entry["version"]:
            errors.append("upgrade version text is not the released text")
        if entry.get("yanked"):
            errors.append("upgrade to yanked release")
        if compare_versions(u["ecosystem"], entry["version"], running) <= 0:
            errors.append("upgrade not newer than running")
    if state.slot_count(norm) > slots:
        errors.append("too many slots: %d > %d" % (state.slot_count(norm), slots))
    if errors:
        return errors
    by_dep = {}
    for u in norm:
        by_dep.setdefault(u["deployment_id"], []).append(u)
    for dep_id, ups in by_dep.items():
        if not state.rule3_ok(dep_id, ups):
            errors.append("rule 3 broken on " + dep_id)
    if errors:
        return errors
    if state.slot_count(norm) < slots:
        has_events = "events" in state_payload
        for record in state.exposures:
            if record["closed_day"] is not None:
                continue
            dep_id = record["deployment_id"]
            if has_events and state.is_accepted_on(dep_id, record["advisory_id"], day):
                continue
            dep = state.deployments[dep_id]
            crit, windows = dep_values(dep, day)
            if day % 7 not in windows:
                continue
            if state.is_frozen(dep_id, day):
                continue
            if brute_set_closes(state, dep_id, record, norm, slots):
                errors.append("rule 4: further closing set exists for %s/%s" % (dep_id, record["advisory_id"]))
                break
    return errors


class Driver:
    def __init__(self, model_url, product_url, seed, stage, log_path=None):
        self.model = Client(model_url)
        self.product = Client(product_url)
        self.rng = random.Random(seed)
        self.seed = seed
        self.stage = stage
        self.steps = []
        self.failed = None
        self.log_path = log_path
        self.reset_tokens()

    def reset_tokens(self):
        self.tokens = {
            "feed": "feed-token",
            "scanner": "scan-token",
            "ops": "ops-token",
            "t1": "team-one",
            "t2": "team-two",
        }
        self.highest = 0
        self.advisory_ids = []
        self.releases = []

    def log(self, item):
        self.steps.append(item)
        if self.log_path:
            with open(self.log_path, "a") as handle:
                handle.write(json.dumps(item) + "\n")

    def call(self, label, method, path, body=None, token=None, headers=None, raw=None, kind="normal"):
        step = {
            "label": label,
            "method": method,
            "path": path,
            "body": body,
            "raw": raw,
            "token": token,
            "headers": headers,
            "kind": kind,
        }
        self.log(step)
        m_status, m_body = self.model.request(method, path, body, token, headers, raw)
        p_status, p_body = self.product.request(method, path, body, token, headers, raw)
        if kind == "export":
            if m_status != p_status or m_status != 200:
                self.fail(step, (m_status, m_body), (p_status, p_body), "export status")
            return m_status, m_body
        if kind == "plan":
            self.compare_plan(step, (m_status, m_body), (p_status, p_body))
            return m_status, m_body
        if kind == "skipcompare":
            if m_status != p_status:
                self.fail(step, (m_status, m_body), (p_status, p_body), "status differs")
            return m_status, m_body
        if kind in ("import_own", "import_check"):
            if m_status != p_status:
                self.fail(step, (m_status, m_body), (p_status, p_body), "import status")
            return m_status, m_body
        if m_status != p_status:
            self.fail(step, (m_status, m_body), (p_status, p_body), "status differs")
        elif m_status >= 400:
            m_code = (m_body or {}).get("error", {}).get("code") if isinstance(m_body, dict) else None
            p_code = (p_body or {}).get("error", {}).get("code") if isinstance(p_body, dict) else None
            if m_code != p_code:
                self.fail(step, (m_status, m_body), (p_status, p_body), "error code differs")
        elif m_body != p_body:
            self.fail(step, (m_status, m_body), (p_status, p_body), "answer differs")
        return m_status, m_body

    def fail(self, step, model_ans, product_ans, reason):
        if self.failed is None:
            self.failed = {
                "seed": self.seed,
                "step_index": len(self.steps) - 1,
                "reason": reason,
                "request": step,
                "model": model_ans,
                "product": product_ans,
            }

    def compare_plan(self, step, model_ans, product_ans):
        m_status, m_body = model_ans
        p_status, p_body = product_ans
        if m_status != p_status:
            self.fail(step, model_ans, product_ans, "plan status")
            return
        if m_status != 201:
            m_code = (m_body or {}).get("error", {}).get("code") if isinstance(m_body, dict) else None
            p_code = (p_body or {}).get("error", {}).get("code") if isinstance(p_body, dict) else None
            if m_code != p_code:
                self.fail(step, model_ans, product_ans, "plan refusal differs")
            return
        m_plan = m_body["plan"]
        p_plan = p_body["plan"]
        if m_plan["day"] != p_plan["day"] or m_plan["slots"] != p_plan["slots"]:
            self.fail(step, model_ans, product_ans, "plan day/slots differ")
            return
        status, export = self.model.request("GET", "/_test/export")
        if status != 200:
            self.fail(step, model_ans, product_ans, "model export failed")
            return
        payload = export["payload"]
        m_errors = check_plan(m_plan, payload, self.stage)
        p_errors = check_plan(p_plan, payload, self.stage)
        if m_errors:
            self.fail(step, model_ans, product_ans, "model plan rule errors: " + "; ".join(m_errors))
            return
        if p_errors:
            self.fail(step, model_ans, product_ans, "product plan rule errors: " + "; ".join(p_errors))
            return

    def reset_body(self):
        return {
            "teams": [
                {"team_id": "t1", "token": self.tokens["t1"]},
                {"team_id": "t2", "token": self.tokens["t2"]},
            ],
            "deployments": [
                {"deployment_id": "d1", "team_id": "t1", "criticality": 3, "windows": [0, 3]},
                {"deployment_id": "d2", "team_id": "t1", "criticality": 5, "windows": [1, 4]},
                {"deployment_id": "d3", "team_id": "t2", "criticality": 2, "windows": [2, 5]},
            ],
            "feed_token": self.tokens["feed"],
            "scanner_token": self.tokens["scanner"],
            "ops_token": self.tokens["ops"],
        }

    def expect(self, label, method, path, body=None, token=None, status=None, headers=None, raw=None, kind="normal"):
        got_status, got_body = self.call(label, method, path, body, token, headers, raw, kind)
        if self.failed:
            return got_status, got_body
        if status is not None and got_status != status:
            self.failed = {
                "seed": self.seed,
                "step_index": len(self.steps) - 1,
                "reason": "expected %s got %s" % (status, got_status),
                "request": self.steps[-1],
                "model": [got_status, got_body],
                "product": [got_status, got_body],
            }
        return got_status, got_body

    def bump(self, day):
        if day > self.highest:
            self.highest = day

    def run(self):
        self.expect("reset", "POST", "/_test/reset", self.reset_body(), status=204)
        if self.failed:
            return
        self.expect("health", "GET", "/health", status=200)
        self.expect("reset-invalid-extra", "POST", "/_test/reset", {**self.reset_body(), "extra": 1}, status=422)
        self.expect("no-token", "GET", "/exposures", status=401)
        self.expect("bad-token", "GET", "/exposures", token="nope", status=401)
        self.expect("forbidden", "POST", "/releases", {"package": "libz", "version": "1.0.0", "day": 0}, token=self.tokens["scanner"], headers={"Idempotency-Key": "x1"}, status=403)
        self.expect("route-404", "GET", "/nothing", status=404)
        self.expect("method-404", "GET", "/releases", status=404)
        self.expect("bad-json", "POST", "/releases", token=self.tokens["feed"], raw="{bad", headers={"Idempotency-Key": "x2"}, status=422)
        self.expect("missing-idem", "POST", "/releases", {"package": "libz", "version": "1.0.0", "day": 0}, token=self.tokens["feed"], status=422)
        self.expect("extra-field", "POST", "/releases", {"package": "libz", "version": "1.0.0", "day": 0, "x": 1}, token=self.tokens["feed"], headers={"Idempotency-Key": "x3"}, status=422)
        self.expect("bool-day", "POST", "/releases", {"package": "libz", "version": "1.0.0", "day": True}, token=self.tokens["feed"], headers={"Idempotency-Key": "x4"}, status=422)
        self.expect("float-day", "POST", "/releases", token=self.tokens["feed"], raw='{"package":"libz","version":"1.0.0","day":1.0}', headers={"Idempotency-Key": "x5"}, status=422)
        self.expect("bad-version", "POST", "/releases", {"package": "libz", "version": "1.0", "day": 0}, token=self.tokens["feed"], headers={"Idempotency-Key": "x6"}, status=422)
        self.expect("bad-name", "POST", "/releases", {"package": "LibZ", "version": "1.0.0", "day": 0}, token=self.tokens["feed"], headers={"Idempotency-Key": "x7"}, status=422)
        self.expect("bad-eco", "POST", "/releases", {"ecosystem": "npm", "package": "libz", "version": "1.0.0", "day": 0}, token=self.tokens["feed"], headers={"Idempotency-Key": "x8"}, status=422)

        packages = [
            ("plain", "libz"),
            ("wren", "libz"),
            ("heron", "core"),
            ("crane", "tool"),
        ]
        if self.stage == 1:
            packages = [("plain", "libz"), ("plain", "core"), ("plain", "tool")]
        key_counter = 0
        for eco, package in packages:
            for version in VERSIONS[eco]:
                key_counter += 1
                body = {"package": package, "version": version, "day": 0}
                if self.stage >= 2:
                    body["ecosystem"] = eco
                self.expect("release-%s-%s-%s" % (eco, package, version), "POST", "/releases", body, token=self.tokens["feed"], headers={"Idempotency-Key": "rel-%d" % key_counter}, status=201)
                if self.failed:
                    return
                self.releases.append((eco, package, version))
        first = {"package": "libz", "version": "1.0.0", "day": 0}
        if self.stage >= 2:
            first["ecosystem"] = "plain"
        self.expect("release-repeat-replay", "POST", "/releases", first, token=self.tokens["feed"], headers={"Idempotency-Key": "rel-1"}, status=201)
        self.expect("release-already", "POST", "/releases", first, token=self.tokens["feed"], headers={"Idempotency-Key": "rel-already"}, status=409)
        self.expect("release-repeat-reuse", "POST", "/releases", {**first, "day": 1}, token=self.tokens["feed"], headers={"Idempotency-Key": "rel-1"}, status=409)
        other_path_body = {"advisory_id": "Z1", "package": "libz", "ranges": [{"introduced": "1.0.0", "fixed": "1.2.0"}], "severity": 1, "likelihood": 1, "day": 0, **({"ecosystem": "plain"} if self.stage >= 2 else {})}
        self.expect("release-repeat-path", "POST", "/advisories", other_path_body, token=self.tokens["feed"], headers={"Idempotency-Key": "rel-1"}, status=409)

        advisories = [
            ("A1", "plain", "libz", [{"introduced": "1.0.0", "fixed": "1.2.0"}], 75, 120, 0),
            ("A2", "plain", "libz", [{"introduced": None, "fixed": "1.10.0"}], 95, 50, 0),
            ("A3", "wren", "libz", [{"introduced": "1.0.0-rc.1", "fixed": "1.2.0"}], 45, 200, 0),
            ("A4", "heron", "core", [{"introduced": "1.0a1", "fixed": "1.2"}], 85, 10, 0),
            ("A5", "crane", "tool", [{"introduced": "1.0", "fixed": "1.10"}], 30, 900, 0),
        ]
        if self.stage == 1:
            advisories = [
                ("A1", "plain", "libz", [{"introduced": "1.0.0", "fixed": "1.2.0"}], 75, 120, 0),
                ("A2", "plain", "libz", [{"introduced": None, "fixed": "1.10.0"}], 95, 50, 0),
                ("A3", "plain", "core", [{"introduced": "1.0.0", "fixed": "2.0.0"}], 45, 200, 0),
                ("A4", "plain", "tool", [{"introduced": None, "fixed": None}], 85, 10, 0),
            ]
        for adv_id, eco, package, ranges, severity, likelihood, day in advisories:
            body = {"advisory_id": adv_id, "package": package, "ranges": ranges, "severity": severity, "likelihood": likelihood, "day": day}
            if self.stage >= 2:
                body["ecosystem"] = eco
            self.expect("advisory-" + adv_id, "POST", "/advisories", body, token=self.tokens["feed"], headers={"Idempotency-Key": "adv-" + adv_id}, status=201)
            if self.failed:
                return
            self.advisory_ids.append((adv_id, eco, package))
        self.expect("advisory-dup", "POST", "/advisories", {"advisory_id": "A1", "package": "libz", "ranges": [{"introduced": "1.0.0", "fixed": "1.2.0"}], "severity": 1, "likelihood": 1, "day": 0, **({"ecosystem": "plain"} if self.stage >= 2 else {})}, token=self.tokens["feed"], headers={"Idempotency-Key": "adv-dup"}, status=409)
        self.expect("advisory-bad-range", "POST", "/advisories", {"advisory_id": "B1", "package": "libz", "ranges": [{"introduced": "1.2.0", "fixed": "1.0.0"}], "severity": 1, "likelihood": 1, "day": 0, **({"ecosystem": "plain"} if self.stage >= 2 else {})}, token=self.tokens["feed"], headers={"Idempotency-Key": "adv-bad-range"}, status=422)
        self.expect("advisory-bad-sev", "POST", "/advisories", {"advisory_id": "B2", "package": "libz", "ranges": [{"introduced": "1.0.0", "fixed": "1.2.0"}], "severity": 101, "likelihood": 1, "day": 0, **({"ecosystem": "plain"} if self.stage >= 2 else {})}, token=self.tokens["feed"], headers={"Idempotency-Key": "adv-bad-sev"}, status=422)
        self.expect("advisory-unknown-get", "GET", "/advisories/Z9", token=self.tokens["ops"], status=404)
        self.expect("advisory-get", "GET", "/advisories/A1", token=self.tokens["ops"], status=200)

        plan0 = [("d1", "plain", "libz", "1.0.0"), ("d2", "wren", "libz", "1.0.0-rc.1"), ("d3", "heron", "core", "1.0a1")]
        if self.stage == 1:
            plan0 = [("d1", "plain", "libz", "1.0.0"), ("d2", "plain", "tool", "1.0.0"), ("d3", "plain", "core", "1.0.0")]
        for dep_id, eco, package, version in plan0:
            entry = {"package": package, "version": version}
            if self.stage >= 2:
                entry["ecosystem"] = eco
            self.expect("scan-" + dep_id, "POST", "/deployments/%s/scans" % dep_id, {"day": 0, "packages": [entry]}, token=self.tokens["scanner"], headers={"Idempotency-Key": "scan-" + dep_id}, status=200)
            if self.failed:
                return
        self.expect("scan-unknown-release", "POST", "/deployments/d1/scans", {"day": 0, "packages": [{"package": "libz", "version": "9.9.9", **({"ecosystem": "plain"} if self.stage >= 2 else {})}]}, token=self.tokens["scanner"], headers={"Idempotency-Key": "scan-unknown"}, status=409)
        self.expect("scan-duplicate", "POST", "/deployments/d1/scans", {"day": 0, "packages": [{"package": "libz", "version": "1.0.0", **({"ecosystem": "plain"} if self.stage >= 2 else {})}, {"package": "libz", "version": "1.2.0", **({"ecosystem": "plain"} if self.stage >= 2 else {})}]}, token=self.tokens["scanner"], headers={"Idempotency-Key": "scan-dup"}, status=422)
        self.expect("scan-unknown-dep", "POST", "/deployments/d9/scans", {"day": 0, "packages": []}, token=self.tokens["scanner"], headers={"Idempotency-Key": "scan-nodep"}, status=404)
        self.expect("scan-empty", "POST", "/deployments/d3/scans", {"day": 1, "packages": []}, token=self.tokens["scanner"], headers={"Idempotency-Key": "scan-empty"}, status=200)
        self.bump(1)
        self.expect("release-stale", "POST", "/releases", {"package": "core", "version": "3.0.0", "day": 0, **({"ecosystem": "heron"} if self.stage >= 2 else {})}, token=self.tokens["feed"], headers={"Idempotency-Key": "rel-stale"}, status=409)
        self.expect("release-stale-replay", "POST", "/releases", {"package": "core", "version": "3.0.0", "day": 0, **({"ecosystem": "heron"} if self.stage >= 2 else {})}, token=self.tokens["feed"], headers={"Idempotency-Key": "rel-stale"}, status=409)
        self.expect("team-own", "GET", "/deployments/d1", token=self.tokens["t1"], status=200)
        self.expect("team-other", "GET", "/deployments/d3", token=self.tokens["t1"], status=404)
        self.expect("ops-get", "GET", "/deployments/d1", token=self.tokens["ops"], status=200)
        self.expect("exposures-ops", "GET", "/exposures", token=self.tokens["ops"], status=200)
        self.expect("exposures-team", "GET", "/exposures", token=self.tokens["t1"], status=200)
        self.expect("exposures-team-other", "GET", "/exposures?deployment_id=d3", token=self.tokens["t1"], status=404)
        self.expect("exposures-unknown", "GET", "/exposures?deployment_id=d9", token=self.tokens["ops"], status=404)
        self.expect("exposures-bad-limit", "GET", "/exposures?limit=0", token=self.tokens["ops"], status=422)
        self.expect("exposures-big-limit", "GET", "/exposures?limit=501", token=self.tokens["ops"], status=422)
        self.expect("exposures-bad-after", "GET", "/exposures?after=d1", token=self.tokens["ops"], status=422)
        self.expect("exposures-limit-after", "GET", "/exposures?limit=1&after=d1/A1", token=self.tokens["ops"], status=200)
        if self.stage >= 2:
            self.expect("exposures-bad-eco", "GET", "/exposures?ecosystem=npm", token=self.tokens["ops"], status=422)
            self.expect("exposures-empty-eco", "GET", "/exposures?ecosystem=", token=self.tokens["ops"], status=422)
            self.expect("exposures-eco", "GET", "/exposures?ecosystem=plain", token=self.tokens["ops"], status=200)
        self.expect("summary", "GET", "/summary", token=self.tokens["ops"], status=200)
        self.expect("summary-team", "GET", "/summary", token=self.tokens["t1"], status=403)

        self.expect("exploited", "POST", "/advisories/A1/exploited", {"day": 2}, token=self.tokens["feed"], headers={"Idempotency-Key": "exp-A1"}, status=200)
        self.bump(2)
        self.expect("exploited-again", "POST", "/advisories/A1/exploited", {"day": 3}, token=self.tokens["feed"], headers={"Idempotency-Key": "exp-A1-2"}, status=409)
        self.expect("exploited-replay", "POST", "/advisories/A1/exploited", {"day": 2}, token=self.tokens["feed"], headers={"Idempotency-Key": "exp-A1"}, status=200)
        self.expect("summary-2", "GET", "/summary", token=self.tokens["ops"], status=200)

        self.expect("change", "POST", "/deployments/d1/changes", {"day": 3, "criticality": 5, "windows": [3, 6]}, token=self.tokens["ops"], headers={"Idempotency-Key": "chg-d1"}, status=200)
        self.bump(3)
        self.expect("change-replay", "POST", "/deployments/d1/changes", {"day": 3, "criticality": 5, "windows": [3, 6]}, token=self.tokens["ops"], headers={"Idempotency-Key": "chg-d1"}, status=200)
        self.expect("change-empty", "POST", "/deployments/d1/changes", {"day": 3}, token=self.tokens["ops"], headers={"Idempotency-Key": "chg-empty"}, status=422)
        self.expect("change-bad-window", "POST", "/deployments/d1/changes", {"day": 3, "windows": []}, token=self.tokens["ops"], headers={"Idempotency-Key": "chg-badwin"}, status=422)
        self.expect("change-stale", "POST", "/deployments/d1/changes", {"day": 2, "criticality": 4}, token=self.tokens["ops"], headers={"Idempotency-Key": "chg-stale"}, status=409)
        self.expect("change-stale-replay", "POST", "/deployments/d1/changes", {"day": 2, "criticality": 4}, token=self.tokens["ops"], headers={"Idempotency-Key": "chg-stale"}, status=409)
        self.expect("summary-3", "GET", "/summary", token=self.tokens["ops"], status=200)

        if self.stage >= 2:
            self.expect("freeze-team", "POST", "/freezes", {"deployment_id": "d1", "from": 7, "until": 9, "day": 3}, token=self.tokens["t1"], headers={"Idempotency-Key": "frz-1"}, status=201)
            self.expect("freeze-other", "POST", "/freezes", {"deployment_id": "d3", "from": 7, "until": 9, "day": 3}, token=self.tokens["t1"], headers={"Idempotency-Key": "frz-2"}, status=404)
            self.expect("freeze-bad-range", "POST", "/freezes", {"deployment_id": "d1", "from": 3, "until": 2, "day": 3}, token=self.tokens["ops"], headers={"Idempotency-Key": "frz-3"}, status=422)
            self.expect("freeze-bad-id", "POST", "/freezes", {"deployment_id": "bad/id", "from": 3, "until": 4, "day": 3}, token=self.tokens["ops"], headers={"Idempotency-Key": "frz-4"}, status=422)
            self.expect("yank-before", "POST", "/yanks", {"ecosystem": "heron", "package": "core", "version": "2.0.post1", "day": 3}, token=self.tokens["feed"], headers={"Idempotency-Key": "yank-1"}, status=200)
            self.expect("yank-again", "POST", "/yanks", {"ecosystem": "heron", "package": "core", "version": "2.0.post1", "day": 3}, token=self.tokens["feed"], headers={"Idempotency-Key": "yank-2"}, status=409)
            self.expect("yank-unknown", "POST", "/yanks", {"ecosystem": "heron", "package": "core", "version": "9.9", "day": 3}, token=self.tokens["feed"], headers={"Idempotency-Key": "yank-3"}, status=409)
            self.expect("yank-bad-version", "POST", "/yanks", {"ecosystem": "heron", "package": "core", "version": "nope", "day": 3}, token=self.tokens["feed"], headers={"Idempotency-Key": "yank-4"}, status=422)

        self.expect("plan-small", "POST", "/plans", {"day": 10, "slots": 1}, token=self.tokens["ops"], headers={"Idempotency-Key": "plan-10"}, status=201, kind="plan")
        self.bump(10)
        self.expect("plan-repeat", "POST", "/plans", {"day": 10, "slots": 1}, token=self.tokens["ops"], headers={"Idempotency-Key": "plan-10"}, status=201, kind="plan")
        self.expect("plan-already", "POST", "/plans", {"day": 10, "slots": 5}, token=self.tokens["ops"], headers={"Idempotency-Key": "plan-10b"}, status=409)
        self.expect("plan-zero", "POST", "/plans", {"day": 11, "slots": 0}, token=self.tokens["ops"], headers={"Idempotency-Key": "plan-11"}, status=201, kind="plan")
        self.bump(11)
        self.expect("plan-big", "POST", "/plans", {"day": 12, "slots": 1000}, token=self.tokens["ops"], headers={"Idempotency-Key": "plan-12"}, status=201, kind="plan")
        self.bump(12)
        self.expect("plan-stale", "POST", "/plans", {"day": 9, "slots": 1}, token=self.tokens["ops"], headers={"Idempotency-Key": "plan-stale"}, status=409)
        self.expect("plan-bad-slots", "POST", "/plans", {"day": 13, "slots": 1001}, token=self.tokens["ops"], headers={"Idempotency-Key": "plan-bad"}, status=422)

        self.expect("scan-day12-1", "POST", "/deployments/d1/scans", {"day": 12, "packages": [{"package": "libz", "version": "1.2.0", **({"ecosystem": "plain"} if self.stage >= 2 else {})}]}, token=self.tokens["scanner"], headers={"Idempotency-Key": "scan-d1-12"}, status=200)
        self.expect("scan-day12-2", "POST", "/deployments/d2/scans", {"day": 12, "packages": [{"package": "libz", "version": "1.2.0", **({"ecosystem": "wren"} if self.stage >= 2 else {})}]}, token=self.tokens["scanner"], headers={"Idempotency-Key": "scan-d2-12"}, status=200)
        self.expect("summary-12", "GET", "/summary", token=self.tokens["ops"], status=200)
        self.expect("exposures-12", "GET", "/exposures", token=self.tokens["ops"], status=200)

        self.expect("token-ops-forbidden", "POST", "/tokens", {"team_id": "t1", "token": "new", "day": 12}, token=self.tokens["t1"], headers={"Idempotency-Key": "tok-0"}, status=403)
        self.expect("token-both", "POST", "/tokens", {"team_id": "t1", "role": "feed", "token": "new", "day": 12}, token=self.tokens["ops"], headers={"Idempotency-Key": "tok-1"}, status=422)
        self.expect("token-none", "POST", "/tokens", {"token": "new", "day": 12}, token=self.tokens["ops"], headers={"Idempotency-Key": "tok-2"}, status=422)
        self.expect("token-bad-team", "POST", "/tokens", {"team_id": "bad/id", "token": "new", "day": 12}, token=self.tokens["ops"], headers={"Idempotency-Key": "tok-3"}, status=422)
        self.expect("token-unknown-team", "POST", "/tokens", {"team_id": "t9", "token": "new", "day": 12}, token=self.tokens["ops"], headers={"Idempotency-Key": "tok-4"}, status=404)
        self.expect("token-taken", "POST", "/tokens", {"team_id": "t1", "token": self.tokens["t2"], "day": 12}, token=self.tokens["ops"], headers={"Idempotency-Key": "tok-5"}, status=409)
        old_ops = self.tokens["ops"]
        self.expect("token-rotate-feed", "POST", "/tokens", {"role": "feed", "token": "feed-token-2", "day": 12}, token=self.tokens["ops"], headers={"Idempotency-Key": "tok-6"}, status=200)
        self.expect("old-feed-token", "POST", "/releases", {"package": "libz", "version": "2.0.0", "day": 12, **({"ecosystem": "plain"} if self.stage >= 2 else {})}, token=self.tokens["feed"], headers={"Idempotency-Key": "rel-old"}, status=401)
        self.tokens["feed"] = "feed-token-2"
        self.expect("new-feed-replay-scoped", "POST", "/releases", first, token=self.tokens["feed"], headers={"Idempotency-Key": "rel-1"}, status=201)
        self.expect("new-feed-release", "POST", "/releases", {"package": "libz", "version": "3.0.0", "day": 12, **({"ecosystem": "plain"} if self.stage >= 2 else {})}, token=self.tokens["feed"], headers={"Idempotency-Key": "rel-new"}, status=201)
        self.expect("tokens-keep-ops", "GET", "/summary", token=old_ops, status=200)

        if self.stage >= 2:
            self.expect("dashboard-get", "GET", "/dashboard", status=200, kind="skipcompare")

        for i in range(12):
            day = self.highest + self.rng.choice([0, 0, 1])
            slots = self.rng.choice([0, 1, 2, 3, 50])
            self.expect("fuzz-plan-%d" % i, "POST", "/plans", {"day": day, "slots": slots}, token=self.tokens["ops"], headers={"Idempotency-Key": "fuzz-plan-%d" % i}, status=None, kind="plan")
            if self.failed:
                return
            if self.steps[-1] is None:
                pass
            self.bump(day)

        if self.stage >= 3:
            self.run_stage3_extra()
            if self.failed:
                return

        if self.stage >= 4:
            self.run_stage4_extra()
            if self.failed:
                return

        self.expect("summary-end", "GET", "/summary", token=self.tokens["ops"], status=200)
        self.expect("exposures-end", "GET", "/exposures?limit=500", token=self.tokens["ops"], status=200)

        status, model_export = self.call("export", "GET", "/_test/export", kind="export")
        if self.failed:
            return
        status, product_export = self.product.request("GET", "/_test/export")
        if status != 200:
            self.fail({"label": "product-export"}, [200, None], [status, product_export], "product export failed")
            return
        reset_body = self.reset_body()
        self.expect("reset-before-import", "POST", "/_test/reset", reset_body, status=204)
        m_import_status, m_import_body = self.model.request("POST", "/_test/import", model_export)
        p_import_status, p_import_body = self.product.request("POST", "/_test/import", product_export)
        self.log({"label": "import-own-exports", "method": "POST", "path": "/_test/import", "kind": "import_own", "body": None, "raw": None, "token": None, "headers": None})
        if m_import_status != 204 or p_import_status != 204:
            self.fail({"label": "import-own-exports", "method": "POST", "path": "/_test/import", "kind": "import_own", "body": None, "raw": None, "token": None, "headers": None}, [m_import_status, m_import_body], [p_import_status, p_import_body], "import status")
            return
        if self.stage >= 2:
            self.expect("import-mutated", "POST", "/_test/import", {**model_export, "marker": "changed"}, kind="import_check", status=422)
        self.expect("after-import-summary", "GET", "/summary", token=self.tokens["ops"], status=200)
        self.expect("after-import-exposures", "GET", "/exposures", token=self.tokens["ops"], status=200)
        self.expect("after-import-advisory", "GET", "/advisories/A1", token=self.tokens["ops"], status=200)
        self.expect("after-import-replay", "POST", "/releases", first, token=self.tokens["feed"], headers={"Idempotency-Key": "rel-1"}, status=201)
        if self.stage >= 3:
            for i, day in enumerate([0, 1, 12, self.highest]):
                self.expect("s3-postimport-exp-%d" % i, "GET", "/exposures?limit=500&as_of=%d" % day, token=self.tokens["ops"], status=None)
                self.expect("s3-postimport-sum-%d" % i, "GET", "/summary?as_of=%d" % day, token=self.tokens["ops"], status=None)
                self.expect("s3-postimport-dep-%d" % i, "GET", "/deployments/d1?as_of=%d" % day, token=self.tokens["ops"], status=None)
        if self.stage >= 4:
            for i, day in enumerate([0, 1, 12, self.highest]):
                self.expect("s4-postimport-exp-%d" % i, "GET", "/exposures?limit=500&as_of=%d" % day, token=self.tokens["ops"], status=None)
                self.expect("s4-postimport-sum-%d" % i, "GET", "/summary?as_of=%d" % day, token=self.tokens["ops"], status=None)
                self.expect("s4-postimport-known-%d" % i, "GET", "/exposures?limit=500&as_of=%d&known=%d" % (day, self.highest), token=self.tokens["ops"], status=None)
                self.expect("s4-postimport-sumknown-%d" % i, "GET", "/summary?as_of=%d&known=%d" % (day, self.highest), token=self.tokens["ops"], status=None)

    def run_stage3_extra(self):
        feed = self.tokens["feed"]
        ops = self.tokens["ops"]
        scanner = self.tokens["scanner"]
        d0 = self.highest
        # --- valid releases with requires (wren) ---
        rels = [
            ("wren", "libz", "1.1.0", []),
            ("wren", "libz", "2.0.0", []),
            ("wren", "app", "1.0.0", [{"package": "libz", "range": {"introduced": None, "fixed": "1.1.0"}}]),
            ("wren", "app", "2.0.0", [{"package": "libz", "range": {"introduced": "1.1.0", "fixed": None}}]),
            ("wren", "worker", "1.0.0", [{"package": "libz", "range": {"introduced": None, "fixed": "2.0.0"}}]),
            ("wren", "worker", "2.0.0", [{"package": "libz", "range": {"introduced": "1.1.0", "fixed": "2.0.0"}}]),
            ("wren", "extra", "1.0.0", [{"package": "ghost", "range": {"introduced": None, "fixed": None}}]),
        ]
        for i, (eco, package, version, requires) in enumerate(rels):
            self.expect("s3-rel-%d" % i, "POST", "/releases",
                        {"ecosystem": eco, "package": package, "version": version, "day": d0, "requires": requires},
                        token=feed, headers={"Idempotency-Key": "s3-rel-%d" % i}, status=201)
            if self.failed:
                return
        # invalid requires bodies
        bad_cases = [
            ("null", None),
            ("obj", {}),
            ("eleven", [{"package": "p%d" % i, "range": {"introduced": None, "fixed": None}} for i in range(11)]),
            ("extra-entry-key", [{"package": "libz", "range": {"introduced": None, "fixed": None}, "ecosystem": "wren"}]),
            ("self", [{"package": "app", "range": {"introduced": None, "fixed": None}}]),
            ("dup", [{"package": "libz", "range": {"introduced": None, "fixed": None}},
                     {"package": "libz", "range": {"introduced": None, "fixed": None}}]),
            ("missing-fixed", [{"package": "libz", "range": {"introduced": None}}]),
            ("range-extra", [{"package": "libz", "range": {"introduced": None, "fixed": None, "x": 1}}]),
            ("range-order", [{"package": "libz", "range": {"introduced": "1.2.0", "fixed": "1.1.0"}}]),
            ("range-equal", [{"package": "libz", "range": {"introduced": "1.1.0", "fixed": "1.1.0"}}]),
            ("bad-version", [{"package": "libz", "range": {"introduced": "nope", "fixed": None}}]),
            ("bad-name", [{"package": "Bad", "range": {"introduced": None, "fixed": None}}]),
            ("range-null", [{"package": "libz", "range": None}]),
            ("entry-list", ["libz"]),
        ]
        for i, (label, req) in enumerate(bad_cases):
            self.expect("s3-badreq-" + label, "POST", "/releases",
                        {"ecosystem": "wren", "package": "app", "version": "3.0.%d" % (i + 1), "day": d0, "requires": req},
                        token=feed, headers={"Idempotency-Key": "s3-badreq-%d" % i}, status=422)
            if self.failed:
                return
        # --- dependency scan on d2 (windows [1,4]) ---
        scan_pkgs = [
            {"ecosystem": "wren", "package": "app", "version": "1.0.0"},
            {"ecosystem": "wren", "package": "worker", "version": "1.0.0"},
            {"ecosystem": "wren", "package": "libz", "version": "1.0.0"},
        ]
        self.expect("s3-scan-d2", "POST", "/deployments/d2/scans", {"day": d0, "packages": scan_pkgs},
                    token=scanner, headers={"Idempotency-Key": "s3-scan-d2"}, status=200)
        if self.failed:
            return
        self.expect("s3-exposures-deps", "GET", "/exposures?limit=500", token=ops, status=200)
        self.expect("s3-dep-d2", "GET", "/deployments/d2", token=ops, status=200)
        # as_of history across earlier days
        probes = [0, 1, 2, 3, 6, 10, 12, d0]
        for i, day in enumerate(probes):
            if day > self.highest:
                continue
            self.expect("s3-asof-exp-%d" % day, "GET", "/exposures?limit=500&as_of=%d" % day, token=ops, status=None)
            self.expect("s3-asof-sum-%d" % day, "GET", "/summary?as_of=%d" % day, token=ops, status=None)
            self.expect("s3-asof-dep-%d" % day, "GET", "/deployments/d1?as_of=%d" % day, token=ops, status=None)
        self.expect("s3-asof-exp-team", "GET", "/exposures?as_of=%d" % d0, token=self.tokens["t1"], status=200)
        for i, raw in enumerate(["", "x", "-1", "1.5", str(self.highest + 5), "00", "007"]):
            self.expect("s3-asof-bad-%d" % i, "GET", "/summary?as_of=" + raw, token=ops, status=None)
            self.expect("s3-asof-expbad-%d" % i, "GET", "/exposures?as_of=" + raw, token=ops, status=None)
        self.expect("s3-asof-order-exp", "GET", "/exposures?deployment_id=d9&as_of=x", token=ops, status=422)
        self.expect("s3-asof-order-dep", "GET", "/deployments/d9?as_of=x", token=ops, status=404)
        self.expect("s3-asof-order-dep2", "GET", "/deployments/d1?as_of=x", token=ops, status=422)
        # plans with 1, 2, 3 slots on the dependency state; each on its own fresh day
        for slots in (1, 2, 3):
            pday = self.highest + 1
            while pday % 7 not in (1, 4):
                pday += 1
            self.expect("s3-adv-%d" % slots, "POST", "/deployments/d1/changes",
                        {"day": pday, "criticality": 3}, token=ops,
                        headers={"Idempotency-Key": "s3-adv-%d" % slots}, status=200)
            self.bump(pday)
            if self.failed:
                return
            self.expect("s3-plan-%d" % slots, "POST", "/plans", {"day": pday, "slots": slots},
                        token=ops, headers={"Idempotency-Key": "s3-plan-%d" % slots}, status=201, kind="plan")
            if self.failed:
                return
            self.bump(pday)
            self.expect("s3-after-plan-exp-%d" % slots, "GET", "/exposures?limit=500&as_of=%d" % pday, token=ops, status=None)
            self.expect("s3-after-plan-sum-%d" % slots, "GET", "/summary?as_of=%d" % pday, token=ops, status=None)
            # same-day history changes: scan d3 at this day, then again
        d3day = self.highest
        self.expect("s3-d3-empty", "POST", "/deployments/d3/scans", {"day": d3day, "packages": []},
                    token=scanner, headers={"Idempotency-Key": "s3-d3-empty"}, status=200)
        self.expect("s3-d3-empty-hist", "GET", "/exposures?limit=500&as_of=%d" % d3day, token=ops, status=None)
        self.expect("s3-d3-scan", "POST", "/deployments/d3/scans",
                    {"day": d3day, "packages": [{"ecosystem": "heron", "package": "core", "version": "1.0a1"}]},
                    token=scanner, headers={"Idempotency-Key": "s3-d3-scan"}, status=200)
        self.expect("s3-d3-scan-hist", "GET", "/exposures?limit=500&as_of=%d" % d3day, token=ops, status=None)
        if self.failed:
            return
        # after own export/import (done by run) test as_of history survives
        self.expect("s3-asof-dep-0", "GET", "/deployments/d1?as_of=0", token=ops, status=None)

    def run_stage4_extra(self):
        feed = self.tokens["feed"]
        ops = self.tokens["ops"]
        scanner = self.tokens["scanner"]
        t1 = self.tokens["t1"]
        t2 = self.tokens["t2"]
        h = self.highest
        # baseline reads
        self.expect("s4-base-exp", "GET", "/exposures?limit=500", token=ops, status=200)
        self.expect("s4-base-sum", "GET", "/summary", token=ops, status=200)
        self.expect("s4-base-adv", "GET", "/advisories/A1", token=ops, status=200)
        self.expect("s4-base-dep", "GET", "/deployments/d1", token=ops, status=200)
        # invalid amendment bodies
        self.expect("s4-am-no-day", "POST", "/advisories/A1/amendments", {"severity": 90}, token=feed, headers={"Idempotency-Key": "s4-am-b1"}, status=422)
        self.expect("s4-am-none", "POST", "/advisories/A1/amendments", {"day": h}, token=feed, headers={"Idempotency-Key": "s4-am-b2"}, status=422)
        self.expect("s4-am-extra", "POST", "/advisories/A1/amendments", {"day": h, "severity": 90, "x": 1}, token=feed, headers={"Idempotency-Key": "s4-am-b3"}, status=422)
        self.expect("s4-am-badranges", "POST", "/advisories/A1/amendments", {"day": h, "ranges": [{"introduced": "1.2.0", "fixed": "1.1.0"}]}, token=feed, headers={"Idempotency-Key": "s4-am-b4"}, status=422)
        self.expect("s4-am-emptyranges", "POST", "/advisories/A1/amendments", {"day": h, "ranges": []}, token=feed, headers={"Idempotency-Key": "s4-am-b5"}, status=422)
        self.expect("s4-am-badsev", "POST", "/advisories/A1/amendments", {"day": h, "severity": 101}, token=feed, headers={"Idempotency-Key": "s4-am-b6"}, status=422)
        self.expect("s4-am-badday", "POST", "/advisories/A1/amendments", {"day": True, "severity": 90}, token=feed, headers={"Idempotency-Key": "s4-am-b7"}, status=422)
        self.expect("s4-am-unknown", "POST", "/advisories/Z9/amendments", {"day": h, "severity": 90}, token=feed, headers={"Idempotency-Key": "s4-am-b8"}, status=404)
        self.expect("s4-am-forbidden", "POST", "/advisories/A1/amendments", {"day": h, "severity": 90}, token=scanner, headers={"Idempotency-Key": "s4-am-b9"}, status=403)
        self.expect("s4-am-nokey", "POST", "/advisories/A1/amendments", {"day": h, "severity": 90}, token=feed, status=422)
        # valid amendment: A1 ranges move to [1.2.0, 1.3.0), opening d1/A1 at day h
        amend_body = {"day": h, "ranges": [{"introduced": "1.2.0", "fixed": "1.3.0"}]}
        self.expect("s4-am-A1-ranges", "POST", "/advisories/A1/amendments", amend_body, token=feed, headers={"Idempotency-Key": "s4-am-A1-r"}, status=200)
        self.expect("s4-am-A1-rreplay", "POST", "/advisories/A1/amendments", amend_body, token=feed, headers={"Idempotency-Key": "s4-am-A1-r"}, status=200)
        self.expect("s4-am-A1-rreuse", "POST", "/advisories/A1/amendments", {"day": h, "ranges": [{"introduced": "1.0.0", "fixed": "1.2.0"}]}, token=feed, headers={"Idempotency-Key": "s4-am-A1-r"}, status=409)
        self.expect("s4-am-A1-get", "GET", "/advisories/A1", token=ops, status=200)
        self.expect("s4-am-exp", "GET", "/exposures?limit=500", token=ops, status=200)
        self.expect("s4-am-sum", "GET", "/summary", token=ops, status=200)
        if h > 0:
            self.expect("s4-am-asof-prev", "GET", "/exposures?limit=500&as_of=%d" % (h - 1), token=ops, status=200)
        self.expect("s4-am-A1-sev", "POST", "/advisories/A1/amendments", {"day": h, "severity": 92}, token=feed, headers={"Idempotency-Key": "s4-am-A1-s"}, status=200)
        self.expect("s4-am-A1-sreplay", "POST", "/advisories/A1/amendments", {"day": h, "severity": 92}, token=feed, headers={"Idempotency-Key": "s4-am-A1-s"}, status=200)
        if h > 0:
            self.expect("s4-am-stale", "POST", "/advisories/A1/amendments", {"day": h - 1, "severity": 80}, token=feed, headers={"Idempotency-Key": "s4-am-stale"}, status=409)
            self.expect("s4-am-stale-replay", "POST", "/advisories/A1/amendments", {"day": h - 1, "severity": 80}, token=feed, headers={"Idempotency-Key": "s4-am-stale"}, status=409)
        # A2 severity 95 -> 50 changes fix_by of the open d1/A2 exposure on day h only
        self.expect("s4-am-A2-sev", "POST", "/advisories/A2/amendments", {"day": h, "severity": 50}, token=feed, headers={"Idempotency-Key": "s4-am-A2-s"}, status=200)
        self.expect("s4-am-A2-sum", "GET", "/summary", token=ops, status=200)
        if h > 0:
            self.expect("s4-am-A2-exp-prev", "GET", "/exposures?limit=500&as_of=%d" % (h - 1), token=ops, status=200)
            self.expect("s4-am-A2-sum-prev", "GET", "/summary?as_of=%d" % (h - 1), token=ops, status=200)
        # publish A6 at h; flag with since < published_day is before_publication
        self.expect("s4-pub-A6", "POST", "/advisories", {"advisory_id": "A6", "package": "libz", "ranges": [{"introduced": "2.0.0", "fixed": None}], "severity": 60, "likelihood": 10, "day": h, "ecosystem": "plain"}, token=feed, headers={"Idempotency-Key": "s4-adv-A6"}, status=201)
        if h > 0:
            self.expect("s4-flag-A6-before", "POST", "/advisories/A6/exploited", {"day": h, "since": h - 1}, token=feed, headers={"Idempotency-Key": "s4-flag-A6-bad"}, status=409)
        self.expect("s4-flag-A6", "POST", "/advisories/A6/exploited", {"day": h, "since": h}, token=feed, headers={"Idempotency-Key": "s4-flag-A6"}, status=200)
        self.expect("s4-flag-A6-get", "GET", "/advisories/A6", token=ops, status=200)
        self.expect("s4-flag-A6-again", "POST", "/advisories/A6/exploited", {"day": h, "since": h}, token=feed, headers={"Idempotency-Key": "s4-flag-A6-2"}, status=409)
        self.expect("s4-flag-A6-replay", "POST", "/advisories/A6/exploited", {"day": h, "since": h}, token=feed, headers={"Idempotency-Key": "s4-flag-A6"}, status=200)
        if h > 0:
            # R50: before_publication is checked before already_exploited
            self.expect("s4-flag-A6-before-already", "POST", "/advisories/A6/exploited", {"day": h, "since": h - 1}, token=feed, headers={"Idempotency-Key": "s4-flag-A6-before-already"}, status=409)
        for label, val in [("gt", h + 1), ("neg", -1), ("bool", True), ("str", "3"), ("float", 3.0)]:
            self.expect("s4-flag-bad-" + label, "POST", "/advisories/A5/exploited", {"day": h, "since": val}, token=feed, headers={"Idempotency-Key": "s4-flag-bad-" + label}, status=422)
        self.expect("s4-flag-extra", "POST", "/advisories/A5/exploited", {"day": h, "since": 0, "x": 1}, token=feed, headers={"Idempotency-Key": "s4-flag-extra"}, status=422)
        # flag A2 with since h-2: exploited on days >= h-2 though the flag is accepted at day h
        since_val = h - 2 if h >= 2 else 0
        self.expect("s4-flag-A2", "POST", "/advisories/A2/exploited", {"day": h, "since": since_val}, token=feed, headers={"Idempotency-Key": "s4-flag-A2"}, status=200)
        self.expect("s4-flag-A2-get", "GET", "/advisories/A2", token=ops, status=200)
        self.expect("s4-flag-A2-exp", "GET", "/exposures?limit=500", token=ops, status=200)
        self.expect("s4-flag-A2-sum", "GET", "/summary", token=ops, status=200)
        if since_val > 0:
            self.expect("s4-flag-A2-asof-before", "GET", "/summary?as_of=%d" % (since_val - 1), token=ops, status=200)
            self.expect("s4-flag-A2-exp-before", "GET", "/exposures?limit=500&as_of=%d" % (since_val - 1), token=ops, status=200)
        self.expect("s4-flag-A2-asof-at", "GET", "/summary?as_of=%d" % since_val, token=ops, status=200)
        # withdrawal of A4 closes d3/A4 at day h
        wd_body = {"day": h}
        self.expect("s4-wd-A4", "POST", "/advisories/A4/withdrawal", wd_body, token=feed, headers={"Idempotency-Key": "s4-wd-A4"}, status=200)
        self.expect("s4-wd-A4-replay", "POST", "/advisories/A4/withdrawal", wd_body, token=feed, headers={"Idempotency-Key": "s4-wd-A4"}, status=200)
        self.expect("s4-wd-A4-again", "POST", "/advisories/A4/withdrawal", wd_body, token=feed, headers={"Idempotency-Key": "s4-wd-A4-2"}, status=409)
        self.expect("s4-am-withdrawn", "POST", "/advisories/A4/amendments", {"day": h, "severity": 70}, token=feed, headers={"Idempotency-Key": "s4-am-A4-wd"}, status=409)
        self.expect("s4-flag-withdrawn", "POST", "/advisories/A4/exploited", {"day": h}, token=feed, headers={"Idempotency-Key": "s4-flag-A4-wd"}, status=409)
        self.expect("s4-wd-extra", "POST", "/advisories/A4/withdrawal", {"day": h, "x": 1}, token=feed, headers={"Idempotency-Key": "s4-wd-A4-extra"}, status=422)
        self.expect("s4-wd-A4-get", "GET", "/advisories/A4", token=ops, status=200)
        self.expect("s4-wd-exp", "GET", "/exposures?limit=500", token=ops, status=200)
        self.expect("s4-wd-sum", "GET", "/summary", token=ops, status=200)
        if h > 0:
            self.expect("s4-wd-asof-prev", "GET", "/exposures?limit=500&as_of=%d" % (h - 1), token=ops, status=200)
            self.expect("s4-wd-stale", "POST", "/advisories/A4/withdrawal", {"day": h - 1}, token=feed, headers={"Idempotency-Key": "s4-wd-stale"}, status=409)
        # late scan after a later scan: d2 scans at c+2 (wren libz 1.2.0), then late at c (wren libz 2.0.0)
        c = self.highest
        self.expect("s4-scan-d2-c2", "POST", "/deployments/d2/scans", {"day": c + 2, "packages": [{"ecosystem": "wren", "package": "libz", "version": "1.2.0"}]}, token=scanner, headers={"Idempotency-Key": "s4-scan-d2-c2"}, status=200)
        self.bump(c + 2)
        self.expect("s4-scan-d2-late", "POST", "/deployments/d2/scans", {"day": c, "packages": [{"ecosystem": "wren", "package": "libz", "version": "2.0.0"}]}, token=scanner, headers={"Idempotency-Key": "s4-scan-d2-late"}, status=200)
        self.expect("s4-late-dep-cur", "GET", "/deployments/d2", token=ops, status=200)
        self.expect("s4-late-dep-asof", "GET", "/deployments/d2?as_of=%d" % c, token=ops, status=200)
        self.expect("s4-late-exp-asof", "GET", "/exposures?limit=500&as_of=%d" % c, token=ops, status=200)
        self.expect("s4-late-exp-known", "GET", "/exposures?limit=500&as_of=%d&known=%d" % (c, c + 1), token=ops, status=200)
        self.expect("s4-late-sum-asof", "GET", "/summary?as_of=%d" % c, token=ops, status=200)
        self.expect("s4-late-sum-known", "GET", "/summary?as_of=%d&known=%d" % (c, c + 1), token=ops, status=200)
        self.expect("s4-late-exp-known-at2", "GET", "/exposures?limit=500&as_of=%d&known=%d" % (c, c + 2), token=ops, status=200)
        # known validation
        self.expect("s4-known-no-asof", "GET", "/exposures?known=%d" % c, token=ops, status=422)
        self.expect("s4-known-no-asof-sum", "GET", "/summary?known=%d" % c, token=ops, status=422)
        self.expect("s4-known-lt-asof", "GET", "/exposures?as_of=%d&known=%d" % (c + 2, c + 1), token=ops, status=422)
        self.expect("s4-known-gt-high", "GET", "/exposures?as_of=%d&known=%d" % (c, c + 3), token=ops, status=422)
        for i, raw in enumerate(["", "x", "-1", "1.5"]):
            self.expect("s4-known-bad-%d" % i, "GET", "/exposures?as_of=%d&known=%s" % (c, raw), token=ops, status=422)
            self.expect("s4-known-sumbad-%d" % i, "GET", "/summary?as_of=%d&known=%s" % (c, raw), token=ops, status=422)
        self.expect("s4-known-order", "GET", "/exposures?as_of=x&known=%d" % c, token=ops, status=422)
        self.expect("s4-known-dep-ignored", "GET", "/deployments/d2?as_of=%d&known=%d" % (c, c + 1), token=ops, status=200)
        self.expect("s4-known-team", "GET", "/exposures?as_of=%d&known=%d" % (c, c + 1), token=t1, status=200)
        # raise the day to at least 16 for the 14-day boundary
        high0 = max(self.highest, 16)
        if high0 > self.highest:
            self.expect("s4-bump-day", "POST", "/deployments/d1/changes", {"day": high0, "criticality": 3}, token=ops, headers={"Idempotency-Key": "s4-bump-day"}, status=200)
            self.bump(high0)
        high1 = self.highest
        pkgs_d1_new = [{"ecosystem": "plain", "package": "libz", "version": "1.2.0"}]
        self.expect("s4-scan-d1-cur", "POST", "/deployments/d1/scans", {"day": high1, "packages": pkgs_d1_new}, token=scanner, headers={"Idempotency-Key": "s4-scan-d1-cur"}, status=200)
        self.expect("s4-scan-d3-cur", "POST", "/deployments/d3/scans", {"day": high1, "packages": [{"ecosystem": "heron", "package": "core", "version": "1.0a1"}]}, token=scanner, headers={"Idempotency-Key": "s4-scan-d3-cur"}, status=200)
        self.expect("s4-scan-d1-late5", "POST", "/deployments/d1/scans", {"day": high1 - 5, "packages": [{"ecosystem": "plain", "package": "libz", "version": "1.0.0"}]}, token=scanner, headers={"Idempotency-Key": "s4-scan-d1-late5"}, status=200)
        self.expect("s4-scan-d3-late14", "POST", "/deployments/d3/scans", {"day": high1 - 14, "packages": [{"ecosystem": "heron", "package": "core", "version": "1.0"}]}, token=scanner, headers={"Idempotency-Key": "s4-scan-d3-late14"}, status=200)
        self.expect("s4-scan-d2-late15", "POST", "/deployments/d2/scans", {"day": high1 - 15, "packages": [{"ecosystem": "wren", "package": "libz", "version": "2.0.0"}]}, token=scanner, headers={"Idempotency-Key": "s4-scan-d2-late15"}, status=409)
        self.expect("s4-scan-d2-late15-again", "POST", "/deployments/d2/scans", {"day": high1 - 15, "packages": [{"ecosystem": "wren", "package": "libz", "version": "2.0.0"}]}, token=scanner, headers={"Idempotency-Key": "s4-scan-d2-late15-2"}, status=409)
        self.expect("s4-scan-d2-late15-replay", "POST", "/deployments/d2/scans", {"day": high1 - 15, "packages": [{"ecosystem": "wren", "package": "libz", "version": "2.0.0"}]}, token=scanner, headers={"Idempotency-Key": "s4-scan-d2-late15"}, status=409)
        self.expect("s4-late5-dep-cur", "GET", "/deployments/d1", token=ops, status=200)
        self.expect("s4-late5-dep-asof", "GET", "/deployments/d1?as_of=%d" % (high1 - 5), token=ops, status=200)
        self.expect("s4-late5-exp-asof", "GET", "/exposures?limit=500&as_of=%d" % (high1 - 5), token=ops, status=200)
        self.expect("s4-late5-sum-asof", "GET", "/summary?as_of=%d" % (high1 - 5), token=ops, status=200)
        self.expect("s4-late14-dep-asof", "GET", "/deployments/d3?as_of=%d" % (high1 - 14), token=ops, status=200)
        self.expect("s4-late-cur-exp", "GET", "/exposures?limit=500", token=ops, status=200)
        # acceptances
        cur = high1
        self.expect("s4-acc-nokey", "POST", "/acceptances", {"deployment_id": "d1", "advisory_id": "A2", "until": cur + 5, "day": cur}, token=t1, status=422)
        self.expect("s4-acc-until-lt", "POST", "/acceptances", {"deployment_id": "d1", "advisory_id": "A2", "until": cur - 1, "day": cur}, token=t1, headers={"Idempotency-Key": "s4-acc-bad1"}, status=422)
        self.expect("s4-acc-unknown-dep", "POST", "/acceptances", {"deployment_id": "d9", "advisory_id": "A2", "until": cur + 5, "day": cur}, token=ops, headers={"Idempotency-Key": "s4-acc-bad2"}, status=404)
        self.expect("s4-acc-other-team", "POST", "/acceptances", {"deployment_id": "d1", "advisory_id": "A2", "until": cur + 5, "day": cur}, token=t2, headers={"Idempotency-Key": "s4-acc-bad3"}, status=404)
        self.expect("s4-acc-unknown-adv", "POST", "/acceptances", {"deployment_id": "d1", "advisory_id": "Z9", "until": cur + 5, "day": cur}, token=ops, headers={"Idempotency-Key": "s4-acc-bad4"}, status=409)
        self.expect("s4-acc-not-exposed", "POST", "/acceptances", {"deployment_id": "d1", "advisory_id": "A3", "until": cur + 5, "day": cur}, token=ops, headers={"Idempotency-Key": "s4-acc-bad5"}, status=409)
        self.expect("s4-acc-forbidden", "POST", "/acceptances", {"deployment_id": "d1", "advisory_id": "A2", "until": cur + 5, "day": cur}, token=scanner, headers={"Idempotency-Key": "s4-acc-bad6"}, status=403)
        if cur > 0:
            self.expect("s4-acc-stale", "POST", "/acceptances", {"deployment_id": "d1", "advisory_id": "A2", "until": cur + 5, "day": cur - 1}, token=ops, headers={"Idempotency-Key": "s4-acc-bad7"}, status=409)
        acc_body = {"deployment_id": "d1", "advisory_id": "A2", "until": cur + 5, "day": cur}
        self.expect("s4-acc-d1-A2", "POST", "/acceptances", acc_body, token=t1, headers={"Idempotency-Key": "s4-acc-d1-A2"}, status=201)
        self.expect("s4-acc-d1-A2-replay", "POST", "/acceptances", acc_body, token=t1, headers={"Idempotency-Key": "s4-acc-d1-A2"}, status=201)
        self.expect("s4-acc-d1-A2-reuse", "POST", "/acceptances", {**acc_body, "until": cur + 6}, token=t1, headers={"Idempotency-Key": "s4-acc-d1-A2"}, status=409)
        self.expect("s4-acc-exp", "GET", "/exposures?limit=500", token=ops, status=200)
        self.expect("s4-acc-sum", "GET", "/summary", token=ops, status=200)
        if cur > 0:
            self.expect("s4-acc-exp-prev", "GET", "/exposures?limit=500&as_of=%d" % (cur - 1), token=ops, status=200)
            self.expect("s4-acc-sum-prev", "GET", "/summary?as_of=%d" % (cur - 1), token=ops, status=200)
        self.expect("s4-acc-exp-cur-asof", "GET", "/exposures?limit=500&as_of=%d" % cur, token=ops, status=200)
        # move past the acceptance and check expiry by as_of
        self.expect("s4-acc-bump", "POST", "/deployments/d1/changes", {"day": cur + 6, "criticality": 3}, token=ops, headers={"Idempotency-Key": "s4-acc-bump"}, status=200)
        self.bump(cur + 6)
        self.expect("s4-acc-exp-after", "GET", "/exposures?limit=500", token=ops, status=200)
        self.expect("s4-acc-exp-at-until", "GET", "/exposures?limit=500&as_of=%d" % (cur + 5), token=ops, status=200)
        self.expect("s4-acc-exp-after-asof", "GET", "/exposures?limit=500&as_of=%d" % (cur + 6), token=ops, status=200)
        self.expect("s4-acc-sum-after", "GET", "/summary", token=ops, status=200)
        # overlapping/later acceptance
        self.expect("s4-acc-d1-A2-later", "POST", "/acceptances", {"deployment_id": "d1", "advisory_id": "A2", "until": cur + 10, "day": cur + 6}, token=t1, headers={"Idempotency-Key": "s4-acc-d1-A2-later"}, status=201)
        self.expect("s4-acc-d1-A1-ops", "POST", "/acceptances", {"deployment_id": "d1", "advisory_id": "A1", "until": cur + 12, "day": cur + 6}, token=ops, headers={"Idempotency-Key": "s4-acc-d1-A1"}, status=201)
        self.expect("s4-acc-exp-overlap", "GET", "/exposures?limit=500", token=ops, status=200)
        self.expect("s4-acc-sum-overlap", "GET", "/summary", token=ops, status=200)
        # plan on a day where d1's windows include and both open d1 exposures are accepted
        pday = cur + 6
        while pday % 7 not in (3, 6):
            pday += 1
        long_day = pday - 1 if pday - 1 >= cur + 6 else cur + 6
        self.expect("s4-acc-d1-A2-long", "POST", "/acceptances", {"deployment_id": "d1", "advisory_id": "A2", "until": pday + 2, "day": long_day}, token=t1, headers={"Idempotency-Key": "s4-acc-d1-A2-long"}, status=201)
        self.expect("s4-acc-d1-A1-long", "POST", "/acceptances", {"deployment_id": "d1", "advisory_id": "A1", "until": pday + 2, "day": long_day}, token=ops, headers={"Idempotency-Key": "s4-acc-d1-A1-long"}, status=201)
        self.expect("s4-plan-accepted", "POST", "/plans", {"day": pday, "slots": 2}, token=ops, headers={"Idempotency-Key": "s4-plan-acc"}, status=201, kind="plan")
        self.bump(pday)
        self.expect("s4-after-plan-exp", "GET", "/exposures?limit=500", token=ops, status=200)
        self.expect("s4-after-plan-sum", "GET", "/summary", token=ops, status=200)

    def report(self):
        if self.failed is None:
            print(json.dumps({"seed": self.seed, "status": "match", "steps": len(self.steps)}))
            return 0
        print(json.dumps(self.failed, indent=2, sort_keys=True))
        return 1


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", required=True)
    parser.add_argument("--product", required=True)
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--stage", type=int, default=2)
    parser.add_argument("--log", default=None)
    args = parser.parse_args()
    driver = Driver(args.model, args.product, args.seed, args.stage, args.log)
    driver.run()
    sys.exit(driver.report())


if __name__ == "__main__":
    main()
