"""The service: one state, one store, one lock around both."""

import hashlib
import sqlite3
import threading

from . import bodies, commands, history, queries, transfer, validation, versions
from .state import accepted_until  # noqa: F401
from .errors import ApiError, conflict, invalid, not_found
from .state import State
from .storage import Store, canonical
from .tokens import digest

PAST_DAYS = 400  # past-day summaries kept between writes
LATE = 14  # how many days below the highest a scan may be dated
WAS_KNOWN = 8  # states as known on an earlier day, kept between writes


class Service:
    def __init__(self, database):
        self.store = Store(database)
        self.lock = threading.Lock()
        # An export can be hundreds of megabytes, so one is built at a time and shared by
        # every request that finds the content unchanged.
        self.exporting = threading.Lock()
        self.version = 0  # counts committed changes
        self.exported = None  # (version, document)
        self.past = (-1, {})  # (version, {day: summary}) of past-day summaries
        self.was = {}  # (version, first request not known yet) -> State
        self._reload()

    def _reload(self):
        state = State()
        state.apply(self.store.load())
        self.state = state

    # -- callers ----------------------------------------------------------

    def authenticate(self, authorization, allowed):
        """The caller behind a bearer token, if it may make this call."""
        scheme, _, token = (authorization or "").partition(" ")
        held = None
        if scheme.lower() == "bearer" and token.strip():
            held = self._find_token(token.strip())
        if held is None or not held["active"]:
            raise ApiError(401, "unauthenticated", "missing or unknown token")
        if held["role"] not in allowed:
            raise ApiError(403, "forbidden", "not allowed")
        return held

    def _find_token(self, header_text):
        # Header bytes arrive decoded as latin-1; a client may have sent UTF-8.
        raw = header_text.encode("latin-1", "replace")
        for encoding in ("utf-8", "latin-1"):
            try:
                found = self.state.tokens.get(digest(raw.decode(encoding)))
            except UnicodeError:
                continue
            if found is not None:
                return found
        return None

    # -- reads ------------------------------------------------------------

    def visible_deployment(self, caller, deployment_id):
        found = self.state.deployments.get(deployment_id)
        if found is None or (caller["role"] == "team" and found.team_id != caller["team_id"]):
            raise not_found("unknown deployment")
        return found

    def _as_of(self, query):
        """The day an `as_of` parameter names, or None without one."""
        text = query.get("as_of")
        if text is None:
            return None
        if text.isascii() and text.isdigit() and len(text.lstrip("0")) <= 30:
            day = int(text)
            if self.state.floor <= day <= self.state.day:
                return day
        raise invalid("as_of must be a day that can be read")

    def _known(self, query, as_of):
        """The state as it was known at the end of the day `known` names, or the current one."""
        text = query.get("known")
        if text is None:
            return self.state
        if as_of is None or not (text.isascii() and text.isdigit() and len(text.lstrip("0")) <= 30):
            raise invalid("known needs as_of and a day")
        day = int(text)
        if not max(as_of, self.state.imported) <= day <= self.state.day:
            raise invalid("known must be a day from as_of to the highest accepted day")
        later = next((seq for seq, high in self.state.marks if high > day), None)
        if later is None:
            return self.state
        key = (self.version, later)
        if key not in self.was:
            if len(self.was) >= WAS_KNOWN:
                self.was.clear()
            replay = State()
            replay.apply(
                row for row in self.store.load()
                if not (row[0] in ("ev", "mark") and int(row[1]) >= later)
            )
            self.was[key] = replay
        return self.was[key]

    def get_deployment(self, authorization, deployment_id, query):
        with self.lock:
            caller = self.authenticate(authorization, ("ops", "team"))
            self.visible_deployment(caller, deployment_id)
            return queries.deployment(self.state, deployment_id, self._as_of(query))

    def get_advisory(self, authorization, advisory_id):
        with self.lock:
            self.authenticate(authorization, ("ops",))
            self._require_advisory(advisory_id)
            return queries.advisory(self.state, advisory_id)

    def get_exposures(self, authorization, query):
        with self.lock:
            caller = self.authenticate(authorization, ("ops", "team"))
            limit, after = _page(query)
            ecosystem = query.get("ecosystem")
            if ecosystem is not None and ecosystem not in versions.ECOSYSTEMS:
                raise invalid("unknown ecosystem")
            as_of = self._as_of(query)
            state = self._known(query, as_of)
            deployment_id = query.get("deployment_id")
            if deployment_id is not None:
                self.visible_deployment(caller, deployment_id)
            team_id = caller["team_id"] if caller["role"] == "team" else None
            return queries.exposures(state, team_id, deployment_id, ecosystem, limit, after, as_of)

    def get_summary(self, authorization, query):
        with self.lock:
            self.authenticate(authorization, ("ops",))
            as_of = self._as_of(query)
            state = self._known(query, as_of)
            if state is not self.state:
                return queries.summary(state, as_of)
            if as_of is None:
                return queries.summary(self.state)
            version, days = self.past
            if version != self.version:
                version, days = self.past = self.version, {}
            if as_of not in days:
                if len(days) >= PAST_DAYS:
                    days.clear()
                days[as_of] = queries.summary(self.state, as_of)
            return dict(days[as_of])

    def _require_advisory(self, advisory_id):
        if advisory_id not in self.state.advisories:
            raise not_found("unknown advisory")

    # -- writes -----------------------------------------------------------

    def write(self, operation, target, path, authorization, key, raw):
        """Run one retriable POST. Returns (status, answer text).

        Order: token, permission, path ids, body, repeated key, stale day, state.
        """
        command, check, roles = WRITES[operation]
        try:
            body, unreadable = validation.parse_json(raw), None
        except ApiError as error:
            body, unreadable = None, error.message

        with self.lock:
            held = self.authenticate(authorization, roles)
            if operation in ("exploited", "amend", "withdraw"):
                self._require_advisory(target)
            elif operation in ("scan", "change"):
                self.visible_deployment(held, target)
            if unreadable is not None:
                raise invalid(unreadable)
            if operation == "amend":
                check(body, self.state.advisories[target].ecosystem)
            else:
                check(body)
            if key is None or not 1 <= len(key) <= 200:
                raise invalid("Idempotency-Key must be 1 to 200 characters")

            caller = held["role"] if held["team_id"] is None else f"team:{held['team_id']}"
            if operation in ("freeze", "accept"):
                target = held  # which deployments it may name depends on who asks
            fingerprint = hashlib.sha256(canonical(body).encode("ascii")).hexdigest()
            earlier = self.store.reply(caller, key)
            if earlier is not None:
                if earlier[0] != path or earlier[1] != fingerprint:
                    raise conflict("idempotency_key_reuse")
                return earlier[2], earlier[3]

            late = False
            try:
                day = body["day"]
                if operation == "scan":
                    late = day < self.state.day
                    if day < max(self.state.day - LATE, self.state.imported):
                        raise conflict("stale_time", "day is too old for a scan")
                elif day < self.state.day:
                    raise conflict("stale_time", "day is older than one already accepted")
                status, answer, records = command(self.state, body, target)
                seq = self.state.seq + 1
                records = [(kind, key if kind != "ev" else f"{seq:012d}", value) for kind, key, value in records]
                if day > self.state.day:
                    records.append(("mark", f"{seq:012d}", day))
                records += [("meta", "seq", seq), ("meta", "day", max(day, self.state.day))]
            except ApiError as refusal:
                status, answer, records = refusal.status, refusal.body(), []
            text = canonical(answer)
            self.store.commit(records, (caller, key, path, fingerprint, status, text))
            self._changed()
            try:
                if late and records:
                    self._reload()  # it belongs before requests already applied
                else:
                    self.state.apply(records)
            except Exception:
                self._reload()
                raise
            return status, text

    # -- state transfer ---------------------------------------------------

    def reset(self, raw):
        body = validation.parse_json(raw)
        bodies.reset(body)
        records = [("meta", "day", 0)]
        records += [("team", team["team_id"], {}) for team in body["teams"]]
        holders = [(team["token"], "team", team["team_id"]) for team in body["teams"]]
        holders += [(body[f"{role}_token"], role, None) for role in ("feed", "scanner", "ops")]
        records += [
            ("token", digest(token), {"role": role, "team_id": team_id, "active": True})
            for token, role, team_id in holders
        ]
        records += [
            (
                "deployment",
                entry["deployment_id"],
                {
                    "team_id": entry["team_id"],
                    "criticality": entry["criticality"],
                    "windows": entry["windows"],
                    "packages": {},
                    "last_scan_day": None,
                },
            )
            for entry in body["deployments"]
        ]
        state = State()
        state.apply(records)
        with self.lock:
            self.store.replace(records, [])
            self._changed()
            self.state = state

    def _changed(self):
        self.version += 1
        self.exported = None
        self.past = (-1, {})
        self.was = {}

    def export(self):
        with self.exporting:
            version, ready = self.version, self.exported
            if ready is None or ready[0] != version:
                ready = self.exported = version, transfer.export(*self.store.snapshot())
            return ready[1]

    def load_export(self, raw):
        state, records, replies = transfer.restore(raw)
        with self.lock:
            try:
                self.store.replace(records, replies)
            except (ValueError, TypeError, OverflowError, sqlite3.DataError):
                raise invalid("not an export of this service") from None
            self._changed()
            self.state = state


# operation: (command, body check, the roles that may make it)
WRITES = {
    "release": (commands.release, bodies.release, ("feed",)),
    "yank": (commands.yank, bodies.yank, ("feed",)),
    "advisory": (commands.advisory, bodies.advisory, ("feed",)),
    "exploited": (commands.exploited, bodies.exploited, ("feed",)),
    "amend": (commands.amend, bodies.amendment, ("feed",)),
    "withdraw": (commands.withdraw, bodies.withdrawal, ("feed",)),
    "accept": (commands.accept, bodies.acceptance, ("ops", "team")),
    "scan": (commands.scan, bodies.scan, ("scanner",)),
    "change": (commands.change, bodies.change, ("ops",)),
    "freeze": (commands.freeze, bodies.freeze, ("ops", "team")),
    "token": (commands.new_token, bodies.token, ("ops",)),
    "plan": (commands.plan, bodies.plan, ("ops",)),
}


def _page(query):
    limit_text = query.get("limit", "100")
    if not (limit_text.isascii() and limit_text.isdigit() and len(limit_text) <= 20):
        raise invalid("limit must be 1 to 500")
    limit = int(limit_text)
    if not 1 <= limit <= 500:
        raise invalid("limit must be 1 to 500")
    after = query.get("after")
    if after is None:
        return limit, None
    parts = after.split("/")
    if len(parts) != 2 or not all(validation.is_id(part) for part in parts):
        raise invalid("after must be <deployment_id>/<advisory_id>")
    return limit, (parts[0], parts[1])
