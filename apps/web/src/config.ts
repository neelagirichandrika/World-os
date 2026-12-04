/** Runtime configuration. Everything comes from Vite env variables (see .env.example). */
export const config = {
  /** Base URL of the WORLDOS API including the version prefix. */
  apiBase:
    (import.meta.env.VITE_API_BASE_URL as string | undefined)?.replace(/\/$/, "") ?? "/api/v1",
  /**
   * Local development only: sent as X-Dev-User so the dev-mode backend treats requests as that
   * user. Ignored by a production backend. Real auth (Cognito) plugs into `authHeaders()`.
   */
  devUser: (import.meta.env.VITE_DEV_USER as string | undefined) || undefined,
};

export function authHeaders(): Record<string, string> {
  const headers: Record<string, string> = {};
  if (config.devUser) headers["X-Dev-User"] = config.devUser;
  return headers;
}
