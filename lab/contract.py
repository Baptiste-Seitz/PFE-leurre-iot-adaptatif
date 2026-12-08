"""Public demonstration topics and private broker channels (MQTT 3.1.1)."""

BASE = "factory/machinery/boiler1"
TELEMETRY = BASE + "/telemetry"
CONTROL = BASE + "/control"
CATALOG = "factory/catalog"
BAIT = "factory/admin/credentials"
CHECK = "factory/lab/marker-check"
ARCHIVES = "factory/admin/maintenance"
SHEETS = {tag: f"factory/equipment/{tag}/sheet" for tag in ("B-01", "P-01", "V-01")}
DESK_PREFIX = "Pupitre-"

# Only the gateway and the corresponding plant can use these broker channels.
SYNC = "internal/clone/snapshot"
FORK = "internal/clone/fork"
RESET = "internal/clone/reset"
READY = "internal/clone/ready"
