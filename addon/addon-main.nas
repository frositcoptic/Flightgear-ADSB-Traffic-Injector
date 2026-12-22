#
# Live ADS-B Traffic add-on
#
# Creates the /addons/live-traffic property subtree used by the companion
# Python bridge and provides the in-sim status dialog.
#

var STATUS_ROOT = "/addons/live-traffic";

var init_properties = func() {
    var root = props.globals.getNode(STATUS_ROOT, 1);
    root.getNode("enabled", 1).setBoolValue(0);
    root.getNode("connected", 1).setBoolValue(0);
    root.getNode("status", 1).setStringValue("Waiting for bridge...");
    root.getNode("source", 1).setStringValue("not running");
    root.getNode("aircraft-count", 1).setIntValue(0);
    root.getNode("last-update", 1).setStringValue("--:--:--");
    root.getNode("last-error", 1).setStringValue("");
    root.getNode("user-latitude-deg", 1).setDoubleValue(0);
    root.getNode("user-longitude-deg", 1).setDoubleValue(0);
};

var main = func(addon) {
    init_properties();

    var connected = props.globals.getNode(STATUS_ROOT ~ "/connected", 1);
    var status = props.globals.getNode(STATUS_ROOT ~ "/status", 1);
    var error_node = props.globals.getNode(STATUS_ROOT ~ "/last-error", 1);

    setlistener(connected, func(node) {
        if (node.getBoolValue()) {
            status.setStringValue("Connected");
            logprint(LOG_INFO, "Live ADS-B Traffic: bridge connected");
        } else {
            status.setStringValue("Waiting for bridge...");
            logprint(LOG_INFO, "Live ADS-B Traffic: bridge disconnected");
        }
    }, 0, 0);

    setlistener(error_node, func(node) {
        var msg = node.getStringValue();
        if (msg != "") {
            logprint(LOG_WARN, "Live ADS-B Traffic: " ~ msg);
        }
    }, 0, 0);

    logprint(LOG_INFO, "Live ADS-B Traffic loaded from " ~ addon.basePath);
};
