/**
 * Whether this browser is using the server's read-only public demo.
 *
 * The web app has no login, so with a public-demo server every request is anonymous and the
 * server allows only reading, queries and unsaved simulations on the demo world. The UI uses this
 * to hide actions the server would refuse (403); the server enforces the rules either way.
 */
export interface Access {
  publicDemo: boolean;
  demoWorldId: string | null;
}

export const FULL_ACCESS: Access = { publicDemo: false, demoWorldId: null };

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

export function accessOf(
  health: { public_demo?: string; demo_world_id?: string } | undefined,
  hasCredentials: boolean,
): Access {
  // A browser that sends credentials (today: VITE_DEV_USER) is not an anonymous visitor.
  if (hasCredentials || !health || health.public_demo !== "enabled") return FULL_ACCESS;
  const id = health.demo_world_id;
  return { publicDemo: true, demoWorldId: id && UUID.test(id) ? id : null };
}

export const DEMO_AI_NOTE =
  "AI questions are not available in the public demo. Use the quick queries above: they run the same spatial engine and show the evidence.";

export const DEMO_READ_ONLY_NOTE =
  "Public demo: read only. You can explore the synthetic factory, run spatial queries and run simulations; results are not saved and the world cannot be changed.";
