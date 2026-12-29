"""The read-only tools exposed to the LangGraph investigator.

These dispatch to EvidenceStore's fixed, bounded, sanitized file reads.
The tool arguments cannot express shell commands, URLs, paths or mutations.
"""
from .workflow import reachable
from .evidence import instant

# Each view is projected by EvidenceStore before service/time filtering.
VIEWS = {
    "query_logs": ("logs", "run"),
    "get_recent_changes": ("changes", "code", "history"),
    "get_metrics": ("metrics", "manifest", "source", "report", "observations"),
    "get_dependencies": ("config",),
    "get_config": ("config", "changes", "observations"),
    "get_deployments": ("code", "changes"),
    "get_schema": ("config", "source", "observations"),
    "get_data_quality": ("source", "manifest", "observations"),
    "get_api_history": ("observations",),
    "get_service_health": ("observations",),
    "get_execution_history": ("run", "history"),
    "get_diagnostics": ("logs", "code", "observations"),
}
SOURCES = {
    "get_config": {"config", "iam"}, "get_schema": {"catalog"},
    "get_data_quality": {"profiler"}, "get_api_history": {"gateway"},
    "get_service_health": {"provider", "host", "network", "scheduler"},
    "get_diagnostics": {"runtime", "query_engine"},
}
TOOL_NAMES = tuple(VIEWS)


class InvestigationTools:
    def __init__(self, store, selected):
        self.store = store
        self.selected = selected
        self.calls = 0
        self.used = set()
        self.seen = set()
        # Keep model-visible results separate from the reader's whole-file cache.
        self.visible = {r["id"]: r for r in selected + store.retrieved.get("config", [])}
        graph = store.first("config").get("dependencies", [])
        self.components = {c.get("id") for c in store.first("config").get("components", [])
                           if isinstance(c.get("id"), str)}
        for alert in selected:
            comp = alert["data"].get("component")
            self.components.add(comp)
            self.components.update(reachable(graph, comp, "upstream"))
            self.components.update(reachable(graph, comp, "downstream"))

    def _validate_scope(self, name, service, start, end):
        if name not in VIEWS or (service != "*" and service not in self.components):
            raise ValueError("Unknown view or component")
        lower = instant(start) if start is not None else None
        upper = instant(end) if end is not None else None
        if lower and upper and lower > upper:
            raise ValueError("Reversed interval")
        return lower, upper

    def view(self, name, service="*", start=None, end=None):
        """Return matching scoped rows. Batch-wide aggregates require wildcard service."""
        lower, upper = self._validate_scope(name, service, start, end)
        result = []
        for kind in VIEWS[name]:
            for row in self.store.read(kind):
                data = row["data"]
                if kind == "observations" and name in SOURCES and data.get("source_kind") not in SOURCES[name]:
                    continue
                if service != "*" and data.get("component") != service:
                    if kind == "config":
                        edges = [e for e in data.get("dependencies", [])
                                 if service in (e.get("upstream"), e.get("downstream"))]
                        nodes = [n for n in data.get("components", []) if n.get("id") == service]
                        row = dict(row, data=dict(components=nodes, dependencies=edges))
                    elif kind == "run":
                        steps = [s for s in data["steps"] if s["component"] == service]
                        if not steps:
                            continue
                        row = dict(row, data={"steps": steps})
                    else:
                        continue
                if lower or upper:
                    stamp = data.get("timestamp") or data.get("started_at")
                    if not stamp or (lower and instant(stamp) < lower) or (upper and instant(stamp) > upper):
                        continue
                result.append(row)
        return result

    def query_logs(self, service="*", time_range="batch"):
        if time_range != "batch":
            raise ValueError("Only the current incident batch is available")
        return self.view("query_logs", service)

    def get_recent_changes(self):
        return self.view("get_recent_changes")

    def get_metrics(self, service="*"):
        return self.view("get_metrics", service)

    def dispatch(self, request):
        if not isinstance(request, dict):
            self.store.flags.append({"kind": "blocked_tool_request"})
            return []
        name = request.get("tool")
        if not isinstance(name, str) or name not in TOOL_NAMES:
            self.store.flags.append({"kind": "blocked_tool_request"})
            self.store.trace.append({"event":"model_tool_request","status":"blocked"})
            return []
        if self.calls >= 6:
            return []
        try:
            if set(request) - {"tool","service","time_range","start","end"} or any(
                    not isinstance(v, str) or not v for v in request.values()):
                raise ValueError("Unexpected argument")
            key = (name, request.get("service","*"), request.get("start"), request.get("end"))
            if request.get("time_range", "batch") != "batch":
                raise ValueError("Unsupported range")
            if key in self.seen:
                return []
            if (name, "*", None, None) in self.seen:
                # Check filters even when the batch read already covers them.
                self._validate_scope(*key)
                return []
            values = self.view(*key)
            for row in values:
                self.visible[row["id"]] = row
            status = "ok"
            self.used.add(name)
            self.seen.add(key)
        except (ValueError, TypeError, OverflowError):
            values, status = [], "blocked"
            self.store.flags.append({"kind":"blocked_tool_arguments","tool":name})
        self.calls += 1
        self.store.trace.append({"event":"agent_tool_call","tool":name,"status":status,
                                 "evidence_ids":[r["id"] for r in values]})
        return values
