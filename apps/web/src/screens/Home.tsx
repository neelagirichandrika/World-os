import { useQuery } from "@tanstack/react-query";
import {
  Activity,
  AlertTriangle,
  Boxes,
  CheckCircle2,
  FlaskConical,
  FolderOpen,
  Plus,
  Upload,
} from "lucide-react";
import { useMemo, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { api } from "../api/client";
import { useAccess, useFeatures, useHealth, useWorlds } from "../api/hooks";
import { DEMO_READ_ONLY_NOTE } from "../lib/access";
import type { World } from "../api/types";
import { fmtDate, fmtTime, shortId } from "../lib/format";
import { getRecent } from "../lib/recent";
import { useUi } from "../state/store";
import {
  Badge,
  Button,
  Empty,
  ErrorNotice,
  InfoNotice,
  Loading,
  Unavailable,
} from "../ui/primitives";
import { ImportDialog, NewWorldDialog } from "./ImportDialogs";

function WorldRow({ world }: { world: World }) {
  const navigate = useNavigate();
  const caps = world.capabilities;
  return (
    <div
      className="world-row"
      role="link"
      tabIndex={0}
      onClick={() => navigate(`/worlds/${world.id}`)}
      onKeyDown={(e) => e.key === "Enter" && navigate(`/worlds/${world.id}`)}
      aria-label={`Open ${world.name}`}
    >
      <div>
        <div className="name">{world.name}</div>
        <div className="sub">
          <span className="mono">{shortId(world.id)}</span>
          <span>v{world.version}</span>
          <span>created {fmtDate(world.created_at)}</span>
        </div>
      </div>
      <div className="row wrap" style={{ justifyContent: "flex-end" }}>
        {world.metadata?.synthetic === true && <Badge tone="violet">synthetic</Badge>}
        <Badge tone={world.status === "ready" ? "ok" : undefined}>{world.status}</Badge>
        {caps?.entities && <Badge tone="accent">entities</Badge>}
        {caps?.collision && <Badge>collision</Badge>}
      </div>
    </div>
  );
}

export function Home() {
  const worlds = useWorlds();
  const health = useHealth();
  const access = useAccess();
  const { features, loaded } = useFeatures();
  const activity = useUi((s) => s.activity);
  const [dialog, setDialog] = useState<"new" | "import" | null>(null);

  const recent = useMemo(() => {
    const byId = new Map((worlds.data ?? []).map((w) => [w.id, w]));
    return getRecent()
      .map((id) => byId.get(id))
      .filter((w): w is World => Boolean(w));
  }, [worlds.data]);

  const firstWorld = worlds.data?.[0];
  const sims = useQuery({
    queryKey: ["simulations", firstWorld?.id],
    queryFn: ({ signal }) => api.listSimulations((firstWorld as World).id, signal),
    enabled: features.simulationList && Boolean(firstWorld),
    retry: false,
  });

  const backend: [string, boolean][] = [
    ["Spatial queries", true],
    ["AI queries", features.aiQuery],
    ["Simulations", features.simulations],
    ["Asset import", features.assetUpload],
    ["Rename / version history", features.worldRename && features.versionHistory],
    ["Sharing", features.share],
  ];

  return (
    <div className="home">
      <div className="home-inner">
        <section className="hero">
          <div style={{ flex: 1, minWidth: 300 }}>
            <h1 className="poster">Spatial intelligence for 3D environments</h1>
            <p>
              Explore a world, ask where things are, and check the answers against deterministic
              spatial computation. Results always come from the backend engine.
            </p>
          </div>
          {access.publicDemo ? (
            <div className="row">
              {access.demoWorldId && (
                <Link className="btn primary" to={`/worlds/${access.demoWorldId}`}>
                  Open the demo factory
                </Link>
              )}
            </div>
          ) : (
            <div className="row">
              <Button icon={Upload} onClick={() => setDialog("import")}>
                Import world
              </Button>
              <Button variant="primary" icon={Plus} onClick={() => setDialog("new")}>
                New workspace
              </Button>
            </div>
          )}
        </section>

        {access.publicDemo && (
          <div style={{ marginBottom: 18 }} data-testid="public-demo-banner">
            <InfoNotice title="Public demo (read only)">{DEMO_READ_ONLY_NOTE}</InfoNotice>
          </div>
        )}

        <div className="home-grid">
          <div className="stack" style={{ gap: 22 }}>
            <section className="panel" aria-labelledby="library">
              <div className="panel-head">
                <FolderOpen size={15} className="dim" />
                <h2 id="library" style={{ flex: 1 }}>
                  World library
                </h2>
                {worlds.data && <Badge>{worlds.data.length}</Badge>}
              </div>
              {worlds.isPending && <Loading label="Loading worlds…" />}
              {worlds.isError && (
                <div style={{ padding: 14 }}>
                  <ErrorNotice error={worlds.error} title="Could not load the world library" />
                  <div style={{ marginTop: 10 }}>
                    <Button small onClick={() => void worlds.refetch()}>
                      Retry
                    </Button>
                  </div>
                </div>
              )}
              {worlds.isSuccess && worlds.data.length === 0 && (
                <Empty icon={Boxes} title="No worlds yet">
                  Create an empty workspace or import the synthetic demonstration factory to try the
                  explorer.
                  <div className="row" style={{ justifyContent: "center", marginTop: 10 }}>
                    <Button variant="primary" onClick={() => setDialog("import")}>
                      Import demo factory
                    </Button>
                  </div>
                </Empty>
              )}
              {worlds.isSuccess && worlds.data.map((w) => <WorldRow key={w.id} world={w} />)}
            </section>

            <section className="panel" aria-labelledby="recent">
              <div className="panel-head">
                <h2 id="recent">Recent environments</h2>
              </div>
              {recent.length === 0 ? (
                <div className="dim" style={{ padding: "14px" }}>
                  Worlds you open appear here.
                </div>
              ) : (
                <div className="recents">
                  {recent.map((w) => (
                    <Link key={w.id} to={`/worlds/${w.id}`} className="chip-link">
                      <Boxes size={14} className="dim" />
                      {w.name}
                    </Link>
                  ))}
                </div>
              )}
            </section>
          </div>

          <div className="stack" style={{ gap: 22 }}>
            <section className="panel" aria-labelledby="sims">
              <div className="panel-head">
                <FlaskConical size={15} className="dim" />
                <h2 id="sims">Recent simulations</h2>
              </div>
              <div style={{ padding: 14 }}>
                {!features.simulationList ? (
                  <Unavailable feature="Simulation history" endpoint="GET /worlds/{id}/simulations">
                    {loaded
                      ? "The backend does not expose simulations yet. Runs will be listed here once it does."
                      : "Checking backend capabilities…"}
                  </Unavailable>
                ) : sims.isPending ? (
                  <Loading label="Loading simulations…" />
                ) : sims.isError ? (
                  <ErrorNotice error={sims.error} />
                ) : sims.data.length === 0 ? (
                  <span className="dim">No simulations have been run.</span>
                ) : (
                  sims.data.slice(0, 5).map((s) => (
                    <div key={s.scenario_id} className="row dim">
                      <span className="mono">{shortId(s.scenario_id)}</span>{" "}
                      {s.modifications.length} modification(s) · {fmtDate(s.created_at)}
                    </div>
                  ))
                )}
              </div>
            </section>

            <section className="panel" aria-labelledby="activity">
              <div className="panel-head">
                <Activity size={15} className="dim" />
                <h2 id="activity">System activity</h2>
              </div>
              <div className="section">
                <div className="row" style={{ marginBottom: 8 }}>
                  <span
                    className={`status-dot ${health.isSuccess ? "ok" : health.isError ? "err" : ""}`}
                  />
                  <span>
                    {health.isSuccess
                      ? `API online · environment ${health.data.env}`
                      : health.isError
                        ? "API unreachable"
                        : "Connecting…"}
                  </span>
                </div>
                <div className="stack" style={{ gap: 5 }}>
                  {backend.map(([label, ok]) => (
                    <div key={label} className="row dim">
                      {ok ? (
                        <CheckCircle2 size={14} color="var(--ok)" />
                      ) : (
                        <AlertTriangle size={14} color="var(--warn)" />
                      )}
                      <span style={{ flex: 1 }}>{label}</span>
                      <span className="faint">
                        {loaded ? (ok ? "available" : "backend pending") : "…"}
                      </span>
                    </div>
                  ))}
                </div>
              </div>
              {activity.length === 0 ? (
                <div className="dim" style={{ padding: 14 }}>
                  No activity in this session yet.
                </div>
              ) : (
                activity.slice(0, 6).map((a) => (
                  <div key={a.id} className="activity-item">
                    {a.status === "ok" ? (
                      <CheckCircle2 size={14} color="var(--ok)" />
                    ) : (
                      <AlertTriangle
                        size={14}
                        color={a.status === "error" ? "var(--err)" : "var(--warn)"}
                      />
                    )}
                    <div style={{ minWidth: 0 }}>
                      <div>{a.title}</div>
                      {a.detail && <div className="dim">{a.detail}</div>}
                    </div>
                    <span className="mono faint">{fmtTime(new Date(a.at))}</span>
                  </div>
                ))
              )}
            </section>
          </div>
        </div>
      </div>
      {dialog === "new" && <NewWorldDialog onClose={() => setDialog(null)} />}
      {dialog === "import" && <ImportDialog onClose={() => setDialog(null)} />}
    </div>
  );
}
