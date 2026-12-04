import { useQueryClient } from "@tanstack/react-query";
import { Boxes, FileBox, Sparkles } from "lucide-react";
import { useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { api } from "../api/client";
import { useFeatures, keys } from "../api/hooks";
import { DEMO_ENTITY_COUNT, DEMO_ZONE_COUNT, loadSyntheticFactory } from "../lib/demo";
import { useUi } from "../state/store";
import { Dialog } from "../ui/Dialog";
import { Badge, Button, ErrorNotice, Field, Spinner } from "../ui/primitives";

export function NewWorldDialog({ onClose }: { onClose: () => void }) {
  const [name, setName] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const navigate = useNavigate();
  const qc = useQueryClient();
  const log = useUi((s) => s.log);

  async function create() {
    setBusy(true);
    setError(null);
    try {
      const world = await api.createWorld({ name });
      await qc.invalidateQueries({ queryKey: keys.worlds });
      log({ kind: "world", status: "ok", title: `Created workspace "${world.name}"` });
      navigate(`/worlds/${world.id}`);
    } catch (err) {
      setError(err);
      setBusy(false);
    }
  }

  return (
    <Dialog
      title="New workspace"
      onClose={onClose}
      footer={
        <>
          <Button onClick={onClose}>Cancel</Button>
          <Button
            variant="primary"
            icon={Boxes}
            disabled={busy || name.trim().length === 0}
            onClick={() => void create()}
          >
            {busy ? "Creating…" : "Create workspace"}
          </Button>
        </>
      }
    >
      <p className="dim" style={{ margin: 0 }}>
        An empty world with a metric coordinate frame (meters, Y-up). Add entities and zones from
        its Manage page, or import a model.
      </p>
      <Field label="Workspace name">
        <input
          className="input"
          value={name}
          maxLength={200}
          placeholder="e.g. Plant 2, hall B"
          onChange={(e) => setName(e.target.value)}
          onKeyDown={(e) => e.key === "Enter" && name.trim() && !busy && void create()}
        />
      </Field>
      {error != null && <ErrorNotice error={error} title="Could not create the workspace" />}
    </Dialog>
  );
}

export function ImportDialog({ onClose }: { onClose: () => void }) {
  const { features } = useFeatures();
  const [progress, setProgress] = useState<[number, number] | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [uploading, setUploading] = useState(false);
  const fileInput = useRef<HTMLInputElement>(null);
  const navigate = useNavigate();
  const qc = useQueryClient();
  const log = useUi((s) => s.log);

  async function uploadGlb(file: File) {
    setError(null);
    setUploading(true);
    let worldId: string | null = null;
    try {
      const name =
        file.name
          .replace(/\.(glb|gltf)$/i, "")
          .slice(0, 200)
          .trim() || "Imported model";
      const world = await api.createWorld({ name });
      worldId = world.id;
      const kind = /\.gltf$/i.test(file.name) ? "gltf" : "glb";
      const result = await api.importModel(world.id, file, kind);
      await qc.invalidateQueries({ queryKey: keys.worlds });
      log({
        kind: "world",
        status: "ok",
        title: `Imported "${file.name}" as "${world.name}"`,
        detail: `${result.entities_created} objects, ${result.skipped} skipped`,
      });
      navigate(`/worlds/${world.id}`);
    } catch (err) {
      // Do not leave an empty world behind when the file was rejected.
      if (worldId) await api.deleteWorld(worldId).catch(() => undefined);
      await qc.invalidateQueries({ queryKey: keys.worlds });
      setError(err);
      setUploading(false);
      log({
        kind: "error",
        status: "error",
        title: "GLB import failed",
        detail: err instanceof Error ? err.message : String(err),
      });
    }
  }

  async function loadDemo() {
    setError(null);
    setProgress([0, 1]);
    try {
      const world = await loadSyntheticFactory((d, t) => setProgress([d, t]));
      await qc.invalidateQueries({ queryKey: keys.worlds });
      log({
        kind: "world",
        status: "ok",
        title: `Imported synthetic factory as "${world.name}"`,
        detail: `${DEMO_ENTITY_COUNT} entities, ${DEMO_ZONE_COUNT} zones`,
      });
      navigate(`/worlds/${world.id}`);
    } catch (err) {
      setError(err);
      setProgress(null);
      log({
        kind: "error",
        status: "error",
        title: "Demo import failed",
        detail: err instanceof Error ? err.message : String(err),
      });
    }
  }

  return (
    <Dialog
      title="Import world"
      onClose={onClose}
      footer={<Button onClick={onClose}>Close</Button>}
    >
      <div className="option">
        <div className="ico">
          <Sparkles size={18} />
        </div>
        <div>
          <div style={{ fontWeight: 600 }}>
            Synthetic demonstration factory <Badge tone="violet">synthetic</Badge>
          </div>
          <div className="dim">
            Invented 40 m × 30 m factory: {DEMO_ENTITY_COUNT} entities and {DEMO_ZONE_COUNT} zones,
            written through the real API so you can explore and query it.
          </div>
          {progress && (
            <div className="row dim" style={{ marginTop: 8 }}>
              <Spinner /> Writing {progress[0]} / {progress[1]}
            </div>
          )}
        </div>
        <Button variant="primary" disabled={progress !== null} onClick={() => void loadDemo()}>
          Import
        </Button>
      </div>

      <div className={features.assetUpload ? "option" : "option disabled"}>
        <div className="ico">
          <FileBox size={18} />
        </div>
        <div>
          <div style={{ fontWeight: 600 }}>GLB or glTF environment</div>
          <div className="dim">
            {features.assetUpload
              ? "Creates a world with one object per mesh node, using the node's real bounds. Accepts .glb, or a .gltf with its data embedded (no separate .bin or texture files). The file is checked and read in a restricted worker; objects whose names suggest a type (machine, exit, rack...) get that type with confidence 0.6, the rest stay unknown."
              : "This backend does not expose POST /worlds/{id}/assets. A local GLB can still be previewed inside a world from Explorer → Layers."}
          </div>
          {uploading && (
            <div className="row dim" style={{ marginTop: 8 }}>
              <Spinner /> Checking and importing…
            </div>
          )}
          <input
            ref={fileInput}
            type="file"
            accept=".glb,.gltf,model/gltf-binary,model/gltf+json"
            aria-label="Choose a GLB or glTF file"
            hidden
            data-testid="glb-input"
            onChange={(e) => {
              const file = e.target.files?.[0];
              e.target.value = "";
              if (file) void uploadGlb(file);
            }}
          />
        </div>
        <Button
          variant="primary"
          disabled={!features.assetUpload || uploading}
          onClick={() => fileInput.current?.click()}
        >
          Upload
        </Button>
      </div>
      {error != null && <ErrorNotice error={error} title="Import failed" />}
    </Dialog>
  );
}
