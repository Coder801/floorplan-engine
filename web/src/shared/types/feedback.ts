// --- Product feedback (POST /api/feedback, decision 2026-11-12) ----------------------------------
// About the service itself, not about a work task. Sent as multipart; the context is a JSON string

export type FeedbackKind = "bug" | "idea" | "other";

// Where the user was when writing: attached by the page itself, not typed
export interface FeedbackContext {
  sheet: string | null;   // the open tab: a sheet name, "overview", "estimate", "work", a wall
  path: string;           // the address after the host: /#kv42
  version: string;        // the product version and build (shared/version.ts)
  viewport: string;       // "1440×900@2"
  user_agent: string;
}

export interface FeedbackBody {
  kind: FeedbackKind;
  text: string;
  context: FeedbackContext;
  project?: string | null;  // the project key, if a project is open
  photos?: File[];          // screenshots, up to FEEDBACK_PHOTOS
}
