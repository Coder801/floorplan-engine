import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { Gate } from "@/pages/Gate";
import { Legal } from "@/pages/Legal";
import { Upload } from "@/pages/Upload";
import { Viewer } from "@/pages/Viewer";
import { isUploadPath } from "@/shared/intake";
import { legalDoc } from "@/shared/legal";
import { applyTheme, savedTheme } from "@/shared/palette";
import "@/shared/i18n";
import "@/shared/styles/global.scss";

// /privacy and /terms are documents, open without logging in (shared/legal.ts); any other path is the app
// /upload — a project without an account (pages/Upload), open too
// (the theme the viewer would set is set here: the document has no viewer around it)
const doc = legalDoc(location.pathname);
const uploading = isUploadPath(location.pathname);
if (doc || uploading) applyTheme(savedTheme());

createRoot(document.getElementById("root")!).render(
  <StrictMode>{doc ? <Legal doc={doc} /> : uploading ? <Upload /> : <Gate>{(account) => <Viewer account={account} />}</Gate>}</StrictMode>,
);
