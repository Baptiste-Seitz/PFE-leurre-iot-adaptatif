module.exports = {
    uiPort: 1880,
    flowFile: "/opt/lab/flows.json",
    httpAdminRoot: false,
    disableEditor: true,
    functionExternalModules: false,
    externalModules: {
        palette: { allowInstall: false, allowUpdate: false },
        modules: { allowInstall: false }
    },
    logging: { console: { level: "warn", metrics: false, audit: false } }
};
