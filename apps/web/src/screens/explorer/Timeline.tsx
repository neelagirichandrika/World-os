import {
  Activity,
  AlertTriangle,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Loader2,
  PlugZap,
} from "lucide-react";
import { useState } from "react";
import { useOpenRun } from "../../api/hooks";
import { fmtTime } from "../../lib/format";
import { useUi, type ActivityEvent } from "../../state/store";
import { IconButton } from "../../ui/primitives";

function StatusIcon({ status }: { status: ActivityEvent["status"] }) {
  if (status === "ok") return <CheckCircle2 size={14} color="var(--ok)" />;
  if (status === "pending")
    return (
      <Loader2
        size={14}
        color="var(--accent-strong)"
        style={{ animation: "spin 0.8s linear infinite" }}
      />
    );
  if (status === "unavailable") return <PlugZap size={14} color="var(--warn)" />;
  return <AlertTriangle size={14} color="var(--err)" />;
}

export function Timeline() {
  const [open, setOpen] = useState(true);
  const activity = useUi((s) => s.activity);
  const runs = useUi((s) => s.runs);
  const openRun = useOpenRun();

  return (
    <section className={`bottom ${open ? "" : "collapsed"}`} aria-label="Activity timeline">
      <div className="tl-head">
        <Activity size={14} className="dim" />
        <span className="section-title" style={{ margin: 0, flex: 1 }}>
          Activity
        </span>
        <span className="faint">{activity.length} event(s) this session</span>
        <IconButton
          icon={open ? ChevronDown : ChevronUp}
          label={open ? "Collapse activity" : "Expand activity"}
          onClick={() => setOpen(!open)}
        />
      </div>
      {activity.length === 0 && (
        <div className="dim" style={{ padding: "10px 14px" }}>
          Queries, simulations and errors in this session appear here. Select a query to bring its
          result back.
        </div>
      )}
      {activity.map((e) => {
        const run = e.runId ? runs.find((r) => r.id === e.runId) : undefined;
        const body = (
          <>
            <span className="mono faint">{fmtTime(new Date(e.at))}</span>
            <StatusIcon status={e.status} />
            <span style={{ overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
              {e.title}
              {e.detail && <span className="dim"> — {e.detail}</span>}
            </span>
            <span className="faint">{e.kind}</span>
          </>
        );
        return run ? (
          <button key={e.id} type="button" className="timeline-row" onClick={() => openRun(run)}>
            {body}
          </button>
        ) : (
          <div key={e.id} className="timeline-row">
            {body}
          </div>
        );
      })}
    </section>
  );
}
