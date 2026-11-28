const { STAGE_ROLES } = require("./domain");

function envKeyName(role) {
  return `${role.toUpperCase()}_API_KEY`;
}

function authorizeStage(stage, requestKey, options = {}) {
  if (options.authDisabled) return;

  const role = STAGE_ROLES[stage];
  const variable = envKeyName(role);
  const expected = options.apiKeys?.[role] ?? process.env[variable];
  if (!expected) {
    const error = new Error(`${variable} is not configured`);
    error.status = 503;
    throw error;
  }
  if (!requestKey || requestKey !== expected) {
    const error = new Error(`valid ${role} x-api-key required for ${stage}`);
    error.status = 403;
    throw error;
  }
}

function authorizeRead(requestKey, options = {}) {
  if (options.authDisabled) return;

  const expected = options.apiKeys?.auditor ?? process.env.AUDITOR_API_KEY;
  if (!expected) {
    const error = new Error("AUDITOR_API_KEY is not configured");
    error.status = 503;
    throw error;
  }
  if (!requestKey || requestKey !== expected) {
    const error = new Error("valid auditor x-api-key required");
    error.status = 403;
    throw error;
  }
}

module.exports = { authorizeRead, authorizeStage };
