import "@fontsource-variable/inter/index.css";
import "@fontsource-variable/newsreader/index.css";
import { Component, StrictMode, type ReactNode } from "react";
import { createRoot } from "react-dom/client";
import { App } from "./app";
import "./styles.css";

// A rendering bug in one view should say so, not leave a blank page.
class Boundary extends Component<{ children: ReactNode }, { error: Error | null }> {
  state = { error: null as Error | null };
  static getDerivedStateFromError(error: Error) {
    return { error };
  }
  render() {
    if (!this.state.error) return this.props.children;
    return (
      <div className="page page-narrow" role="alert">
        <h1>Richard hit a display error</h1>
        <p>Your data is untouched. Reload the page; if it happens again, note what you were opening.</p>
        <p className="mono small">{this.state.error.message}</p>
        <button type="button" className="btn btn-primary" onClick={() => location.assign("/")}>
          Reload
        </button>
      </div>
    );
  }
}

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <Boundary>
      <App />
    </Boundary>
  </StrictMode>,
);
