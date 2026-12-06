import type { IconName } from "./components/Icon";

/* Who is using the console decides what they see. The backend decides what they may do
 * (atlas/manager/rbac.py); this file only shapes the view. The map is the same for everyone. */

export type Look = "officer" | "operations" | "briefing" | "field" | "full";

export interface NavItem { path: string; label: string; icon: IconName; title: string }

export interface RoleView {
  role: string;
  label: string;          // what the person is called
  look: Look;
  home: string;           // first page
  nav: NavItem[];
  blurb: string;          // one line on what this view is for
}

const MAP: NavItem = { path: "map", label: "Map", icon: "map", title: "Situation map" };

export const VIEWS: Record<string, RoleView> = {
  district_officer: {
    role: "district_officer", label: "District officer", look: "officer", home: "situation",
    blurb: "The whole district at a glance: what is happening, what needs your decision, what is confirmed.",
    nav: [
      { path: "situation", label: "Situation", icon: "overview", title: "The district now" },
      MAP,
      { path: "decisions", label: "Decisions", icon: "decision", title: "Decisions waiting for you" },
      { path: "field-reports", label: "Field reports", icon: "camera", title: "Reports and photos from the field" },
      { path: "alerts", label: "Alerts", icon: "alert", title: "Public alerts and situation reports" },
      { path: "incidents", label: "Incidents", icon: "incident", title: "Incident assessment and response gaps" },
      { path: "ask", label: "Ask ATLAS", icon: "ask", title: "Ask ATLAS" },
    ],
  },
  evacuation_lead: {
    role: "evacuation_lead", label: "Evacuation lead", look: "operations", home: "operations",
    blurb: "Teams, people and roads: who is moving where, which shelters are filling, which roads are blocked.",
    nav: [
      { path: "operations", label: "Operations", icon: "team", title: "Evacuation operations" },
      MAP,
      { path: "missions", label: "Missions", icon: "road", title: "Teams and missions" },
      { path: "field-reports", label: "Road reports", icon: "camera", title: "Road reports from the field" },
    ],
  },
  report_reader: {
    role: "report_reader", label: "Report reader", look: "briefing", home: "briefing",
    blurb: "The situation as a briefing you can read top to bottom and print.",
    nav: [
      { path: "briefing", label: "Briefing", icon: "report", title: "Situation briefing" },
      MAP,
      { path: "alerts", label: "Alerts issued", icon: "alert", title: "Public alerts and situation reports" },
    ],
  },
  field_officer: {
    role: "field_officer", label: "Field officer", look: "field", home: "field",
    blurb: "Send a photo of what you see. A person at the district confirms it before ATLAS acts on it.",
    nav: [{ path: "field", label: "Report", icon: "camera", title: "Report from the field" }],
  },
};

/** Roles without a shaped view (admin, commander, developer, ...) get the full console. */
export const viewFor = (role: string | undefined): RoleView | null => (role ? VIEWS[role] ?? null : null);

/* In open demo mode everyone is an admin, so the console offers "view as" to show each person's view.
 * It changes only what is shown, never what the caller may do; the banner says so. */
const KEY = "atlas-view-as";
export const viewAs = {
  get: (): string => { try { return localStorage.getItem(KEY) ?? ""; } catch { return ""; } },
  set: (role: string) => { try { if (role) localStorage.setItem(KEY, role); else localStorage.removeItem(KEY); } catch { /* private window */ } },
};
