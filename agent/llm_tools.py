"""The three read-only tools exposed to the LangGraph investigator.

These dispatch to EvidenceStore's fixed, bounded, sanitized file reads.
The tool arguments cannot express shell commands, URLs, paths or mutations.
"""
from .workflow import reachable

TOOL_NAMES = ("query_logs", "get_recent_changes", "get_metrics")


class InvestigationTools:
    def __init__(self, store, selected):
        self.store = store
        self.selected = selected
        self.calls = 0
        self.used = set()
        graph = store.first("config").get("dependencies", [])
        self.components = {c.get("id") for c in store.first("config").get("components", [])
                           if isinstance(c.get("id"), str)}
        for alert in selected:
            comp = alert["data"].get("component")
            self.components.add(comp)
            self.components.update(reachable(graph, comp, "upstream"))
            self.components.update(reachable(graph, comp, "downstream"))

    def query_logs(self, service="*", time_range="batch"):
        """Read execution logs and stage history for this incident batch."""
        if service != "*" and service not in self.components:
            raise ValueError("Unknown component")
        if time_range != "batch":
            raise ValueError("Only the current incident batch is available")
        logs = self.store.read("logs")
        runs = self.store.read("run")
        return [r for r in logs if service == "*" or r["data"].get("component") == service] + runs

    def get_recent_changes(self):
        """Read recorded change events, repository snapshot metadata and history."""
        return sum((self.store.read(k) for k in ("changes", "code", "history")), [])

    def get_metrics(self, service="*"):
        """Read batch measurements, independent source totals, schema and metadata."""
        if service != "*" and service not in self.components:
            raise ValueError("Unknown component")
        # Metrics in this adapter are batch-level, not per-service timeseries.
        return sum((self.store.read(k) for k in ("metrics", "manifest", "source", "report", "observations")), [])

    def dispatch(self, request):
        if not isinstance(request, dict):
            self.store.flags.append({"kind": "blocked_tool_request"})
            return []
        name = request.get("tool")
        if name not in TOOL_NAMES:
            self.store.flags.append({"kind": "blocked_tool_request"})
            self.store.trace.append({"event":"model_tool_request","status":"blocked"})
            return []
        if self.calls >= 6:
            return []
        self.calls += 1
        try:
            if name == "query_logs":
                values = self.query_logs(request.get("service","*"), request.get("time_range","batch"))
            elif name == "get_metrics":
                values = self.get_metrics(request.get("service","*"))
            else:
                values = self.get_recent_changes()
            status = "ok"
            self.used.add(name)
        except (ValueError, TypeError):
            values, status = [], "blocked"
            self.store.flags.append({"kind":"blocked_tool_arguments","tool":name})
        self.store.trace.append({"event":"agent_tool_call","tool":name,"status":status,
                                 "evidence_ids":[r["id"] for r in values]})
        return values
