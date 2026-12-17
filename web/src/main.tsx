import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { Gate } from "@/pages/Gate";
import { Legal } from "@/pages/Legal";
import { Viewer } from "@/pages/Viewer";
import { legalDoc } from "@/shared/legal";
import { applyTheme, savedTheme } from "@/shared/palette";
import "@/shared/i18n";
import "@/shared/styles/global.scss";

// /privacy and /terms are documents, open without logging in (shared/legal.ts); any other path is the app
// (the theme the viewer would set is set here: the document has no viewer around it)
const doc = legalDoc(location.pathname);
if (doc) applyTheme(savedTheme());

createRoot(document.getElementById("root")!).render(
  <StrictMode>{doc ? <Legal doc={doc} /> : <Gate>{(account) => <Viewer account={account} />}</Gate>}</StrictMode>,
);
