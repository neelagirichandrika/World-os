import { ChevronRight, Compass, FlaskConical, Settings2 } from "lucide-react";
import { Link, NavLink, Outlet, useParams } from "react-router-dom";
import { useHealth, useWorld } from "../api/hooks";
import { Badge, Logo } from "./primitives";

export function Shell() {
  const { worldId } = useParams();
  const health = useHealth();
  const world = useWorld(worldId);

  const tab = ({ isActive }: { isActive: boolean }) => (isActive ? "active" : undefined);
  return (
    <div className="shell">
      <header className="topbar">
        <Link to="/" className="brand" aria-label="WORLDOS home">
          <Logo size={34} />
          <span className="brand-text" aria-hidden="true">
            <span className="wordmark">worldos</span>
            <span className="brand-sub">spatial intelligence</span>
          </span>
        </Link>
        {worldId && (
          <>
            <div className="crumbs">
              <ChevronRight size={14} />
              <Link to="/" className="dim">
                Worlds
              </Link>
              <ChevronRight size={14} />
              <span className="current">
                {world.data?.name ?? (world.isError ? "Unavailable" : "Loading…")}
              </span>
              {world.data && (
                <Badge tone={world.data.status === "ready" ? "ok" : undefined}>
                  {world.data.status}
                </Badge>
              )}
              {world.data?.metadata?.synthetic === true && (
                <Badge tone="violet">synthetic demo</Badge>
              )}
            </div>
            <nav className="navtabs" aria-label="World workspaces">
              <NavLink to={`/worlds/${worldId}`} end className={tab}>
                <Compass size={15} /> Explorer
              </NavLink>
              <NavLink to={`/worlds/${worldId}/simulate`} className={tab}>
                <FlaskConical size={15} /> Simulate
              </NavLink>
              <NavLink to={`/worlds/${worldId}/manage`} className={tab}>
                <Settings2 size={15} /> Manage
              </NavLink>
            </nav>
          </>
        )}
        <div className="spacer" />
        <span
          className="row dim"
          title={
            health.isError
              ? "API unreachable"
              : `API ${health.data?.status ?? "…"} (${health.data?.env ?? ""})`
          }
        >
          <span className={`status-dot ${health.isSuccess ? "ok" : health.isError ? "err" : ""}`} />
          {health.isSuccess ? "API online" : health.isError ? "API offline" : "Connecting…"}
        </span>
      </header>
      <main style={{ minHeight: 0 }}>
        <Outlet />
      </main>
    </div>
  );
}
