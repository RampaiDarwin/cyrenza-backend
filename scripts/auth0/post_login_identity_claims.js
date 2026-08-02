/**
 * Auth0 Post Login Action for Cyrenza's canonical identity claim.
 *
 * Deploy this Action with the Node 22 runtime and bind it to Post Login.
 * Authorization remains in Cyrenza; this claim carries identity attributes only.
 */
exports.onExecutePostLogin = async (event, api) => {
  const namespace = "https://api.cyrenza.com/identity";

  api.accessToken.setCustomClaim(namespace, {
    email: event.user.email || "",
    email_verified: event.user.email_verified === true,
    given_name: event.user.given_name || "",
    family_name: event.user.family_name || "",
    name: event.user.name || "",
    picture: event.user.picture || "",
    connection: event.connection?.name || "",
  });
};
