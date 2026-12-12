/**
 * Authentication constants.
 *
 * Neither the session cookie nor the CSRF cookie is read by the frontend. Both
 * are host-only, and the profiles host cannot see cookies set for the projects
 * host, so the CSRF token is fetched from the API and held in memory instead.
 */

/**
 * Endpoint whose GET response carries the current CSRF token in `csrfToken`.
 * It is the same endpoint the log-in form uses, so it needs no authentication.
 */
export const CSRF_TOKEN_ENDPOINT = "users/log-in";
