/**
 * Apply one MFA authority per Cyrenza Organization.
 *
 * Keep the Auth0 tenant-wide MFA policy set to Never. This Action then reads
 * the Organization metadata written by Cyrenza during firm provisioning.
 */
exports.onExecutePostLogin = async (event, api) => {
  if (!event.organization) {
    api.access.deny("Cyrenza Organization membership is required.");
    return;
  }

  const mfaOwner = event.organization.metadata?.mfa_owner;
  if (mfaOwner === "identity_provider") {
    api.multifactor.enable("none");
    return;
  }
  if (mfaOwner === "auth0") {
    api.multifactor.enable("any", { allowRememberBrowser: true });
    return;
  }

  api.access.deny("The firm's MFA policy is not configured.");
};
