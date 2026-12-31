// One capture sheet for everything you want to record.
import { navigate } from "../lib/router";
import { closeOverlays, openCapture, useShell, type CaptureTab } from "../lib/shell";
import { Dialog } from "../ui/ui";
import { ActivityForm, ExperimentForm, ImportForm, LinkForm, ProjectForm } from "./me/forms";

const TABS: [CaptureTab, string][] = [
  ["activity", "Activity"],
  ["conversation", "Conversation"],
  ["experiment", "Experiment"],
  ["link", "Link or resource"],
  ["project", "Project"],
];

export function Capture() {
  const { capture } = useShell();
  const close = closeOverlays;
  const goto = (to: string) => {
    close();
    navigate(to);
  };
  return (
    <Dialog open={capture !== null} onClose={close} title="Capture" side>
      <div className="tabs" role="tablist" aria-label="What to capture">
        {TABS.map(([tab, label]) => (
          <button key={tab} type="button" role="tab" id={`tab-${tab}`} aria-selected={capture === tab} aria-controls="capture-panel" onClick={() => openCapture(tab)}>
            {label}
          </button>
        ))}
      </div>
      <div role="tabpanel" id="capture-panel" aria-labelledby={`tab-${capture}`}>
        {capture === "activity" && <ActivityForm onDone={close} />}
        {capture === "conversation" && <ImportForm onPreview={() => goto("/me/import")} />}
        {capture === "experiment" && <ExperimentForm onDone={(e) => goto(`/me/experiments/${e.id}`)} />}
        {capture === "link" && <LinkForm onDone={close} />}
        {capture === "project" && <ProjectForm onDone={(p) => goto(`/me/projects/${p.id}`)} />}
      </div>
    </Dialog>
  );
}
