const state = {
  mode: "rfe",
  revision: 7,
  inputCaptured: false,
  published: false,
  rfeStage: "intent",
  rfeInputTouched: false,
  stratOpened: false,
  stratKey: "",
  feature: {
    title: "Automated upgrade validation",
    rfeKey: "RHAIRFE-1234",
    stratKey: "RHAISTRAT-42",
    summary: "Review the cloned Business Need, add Staff Engineer / SME Input, and refine the generated strategy.",
  },
};

const $ = (id) => document.getElementById(id);

function setGuide(targetId, message, { card = false, action = false } = {}) {
  document.querySelectorAll(".guide-target").forEach((element) => element.classList.remove("guide-target"));
  $("primary-action").classList.toggle("guided-action", action);
  $("input-card").classList.toggle("guide-target", card);
  if (targetId) $(targetId).classList.add("guide-target");
  $("guide-text").textContent = message;
}

function refreshGuide() {
  if (state.mode === "rfe") {
    if (state.rfeStage === "intent") {
      const complete = state.rfeInputTouched && $("rfe-inputs").checkValidity();
      setGuide(complete ? null : "rfe-problem", complete ? "Inputs complete — click Confirm business intent" : "Type the user problem first", { card: !complete, action: complete });
    } else if (state.rfeStage === "review") {
      setGuide(null, "Click Run RFE review to start assessment", { action: true });
    } else if (state.rfeStage === "reviewed") {
      setGuide(null, "Check the findings, then approve submission", { action: true });
    } else {
      setGuide(null, "Click Clone RFE → STRAT to continue the handoff", { action: true });
    }
    return;
  }
  if (!state.stratOpened) setGuide("strat-key", "Search or select a RHAISTRAT ticket", { card: true, action: false });
  else if (state.inputCaptured) setGuide(null, "Input captured — click Regenerate strategy", { action: true });
  else setGuide("sme-input", "Type Staff Engineer / SME Input here", { card: true, action: false });
}

function openStrat(key, fromRfe = false) {
  const normalized = key.trim().toUpperCase();
  if (!/^RHAISTRAT-[0-9]+$/.test(normalized)) {
    $("strat-key").focus();
    showToast("Enter a STRAT ticket such as RHAISTRAT-1234");
    return;
  }
  state.stratKey = normalized;
  state.feature.stratKey = normalized;
  state.stratOpened = true;
  state.inputCaptured = false;
  state.published = false;
  $("strat-key").value = normalized;
  $("recent-strats").value = normalized === "RHAISTRAT-42" || normalized === "RHAISTRAT-38" ? normalized : "";
  switchMode("strat", false);
  addActivity(`<strong>${normalized}</strong> opened${fromRfe ? " from the approved RFE clone" : " for review"}`);
  addMessage(fromRfe ? `The approved RFE was cloned into ${normalized}. Its Business Need is fixed; add Staff Engineer / SME Input to begin refinement.` : `I reconstructed ${normalized}. Review its current Jira, artifact, and review state before adding input.`, false);
  showToast(`${normalized} opened for review`);
}

const featureFixtures = {
  upgrade: { title: "Automated upgrade validation", rfeKey: "RHAIRFE-1234", stratKey: "RHAISTRAT-42", mode: "strat", summary: "Review the cloned Business Need, add Staff Engineer / SME Input, and refine the generated strategy." },
  observability: { title: "Model serving observability", rfeKey: "RHAIRFE-1235", stratKey: "", cloneKey: "RHAISTRAT-43", mode: "rfe", rfeStage: "submitted", summary: "Review the approved RFE before cloning it into the initial STRAT." },
  workbench: { title: "Project and workbench environments", rfeKey: "RHAIRFE-1236", stratKey: "", mode: "rfe", rfeStage: "review", summary: "Review the RFE findings and refine the business need before submission." },
};

function showWorkspace() {
  $("landing-page").hidden = true;
  $("workspace-view").hidden = false;
  $("back-to-features").hidden = false;
}

function showLanding() {
  $("workspace-view").hidden = true;
  $("landing-page").hidden = false;
  $("back-to-features").hidden = true;
}

function openFeature(featureId) {
  state.feature = { ...featureFixtures[featureId] };
  state.rfeStage = state.feature.rfeStage || "intent";
  state.rfeInputTouched = false;
  state.inputCaptured = false;
  state.published = false;
  state.stratKey = state.feature.stratKey;
  state.stratOpened = state.feature.mode === "strat" && Boolean(state.feature.stratKey);
  showWorkspace();
  switchMode(state.feature.mode, false);
  addActivity(`<strong>${state.feature.title}</strong> opened from Features`);
  showToast(`${state.feature.title} opened`);
}

function startNewFeature() {
  state.feature = { title: "New feature", rfeKey: "DRAFT · RFE", stratKey: "", cloneKey: "RHAISTRAT-99", summary: "Capture a business need, review it as a PM, and submit it before the STRAT clone." };
  state.rfeStage = "intent";
  state.rfeInputTouched = false;
  state.inputCaptured = false;
  state.published = false;
  state.stratKey = "";
  state.stratOpened = false;
  showWorkspace();
  switchMode("rfe", false);
  ["rfe-problem", "rfe-customers", "rfe-justification", "rfe-success"].forEach((id) => { $(id).value = ""; });
  $("rfe-labels").value = "";
  $("rfe-priority").value = "Normal";
  $("rfe-shape").value = "One focused business need";
  refreshGuide();
  addMessage("Start with the business problem. I’ll help shape one focused RFE, then guide you through review before submission.", false);
  showToast("New feature started");
}

function showToast(message) {
  const toast = $("toast");
  toast.textContent = message;
  toast.classList.add("show");
  window.clearTimeout(showToast.timeout);
  showToast.timeout = window.setTimeout(() => toast.classList.remove("show"), 2800);
}

function addActivity(html, marker = "done") {
  const list = $("activity-list");
  const item = document.createElement("div");
  item.className = "activity-item";
  item.innerHTML = `<span class="activity-marker ${marker}">${marker === "done" ? "✓" : "…"}</span><div><p>${html}</p><span>just now · mock coordinator event</span></div>`;
  list.prepend(item);
}

function addMessage(text, human = true) {
  const message = document.createElement("div");
  message.className = `message ${human ? "human-message" : "agent-message"}`;
  message.innerHTML = `<div class="message-avatar ${human ? "human-avatar" : "agent-avatar"}">${human ? "" : "✦"}</div><div><p class="message-author">${human ? "James Tanner" : "Front-door coordinator"} <span>Just now</span></p><p>${text}</p></div>`;
  $("conversation").append(message);
  message.scrollIntoView({ behavior: "smooth", block: "nearest" });
}

function updateStratAfterInput(reply) {
  state.inputCaptured = true;
  state.revision += 1;
  $("revision").textContent = `r${state.revision}`;
  $("item-status").textContent = "Ready to refine";
  $("item-status").previousElementSibling.style.background = "#3fa66d";
  $("banner-text").textContent = "The decision is captured. Regenerate to apply it to the strategy projection.";
  $("latest-message").textContent = "The decision is recorded. I can now regenerate the strategy and rerun the affected reviews.";
  $("strategy-copy").textContent = "Build an upgrade-validation workflow that provisions representative clusters, executes preflight and post-upgrade checks, and records evidence for each supported topology. GA must include disconnected validation; EA1 will document the limitation and collect directional evidence.";
  $("finding-copy").innerHTML = "<strong>Scope:</strong> GA disconnected coverage is now explicit. The evidence package and retention period remain open for Staff Engineer input.";
  $("finding-chip").textContent = "1 open finding";
  $("finding-chip").className = "finding-chip warning";
  $("action-title").textContent = "Regeneration is the next valid action";
  $("action-subtitle").textContent = "The captured decision must be applied before review or publication.";
  $("primary-action").innerHTML = "Regenerate strategy <span>→</span>";
  $("save-button").textContent = "Input captured";
  $("save-button").disabled = true;
  updateWorkflow(true);
  $("decision-count").textContent = "1";
  $("decision-list").firstElementChild.className = "decision-item accepted";
  $("decision-list").firstElementChild.innerHTML = `<span class="decision-status">✓</span><div><p>Disconnected support target</p><span>James Tanner · just now</span></div>`;
  refreshGuide();
  addMessage(reply);
  addActivity("<strong>Decision captured</strong>: disconnected support is GA-only");
  showToast("Decision captured in the mock session");
}

function updateRfeAction() {
  const actions = {
    intent: ["Drafting intent", "Business intent is the next valid action", "Confirm the captured business inputs before assessment begins.", "Confirm business intent <span>→</span>"],
    review: ["Ready for review", "RFE review is the next valid action", "Assessment runs rubric scoring, feasibility, and revision when findings need attention.", "Run RFE review <span>→</span>"],
    reviewed: ["Review complete", "Submission is the next valid action", "The RFE has a review result; submission remains a consequential Jira action.", "Approve & submit RFE <span>→</span>"],
    submitted: ["Submitted to RHAIRFE", "Clone the RFE into STRAT", "The approved RFE becomes the immutable Business Need input for the initial STRAT clone.", "Clone RFE → STRAT <span>→</span>"],
  };
  const [status, title, subtitle, action] = actions[state.rfeStage];
  $("item-status").textContent = status;
  $("action-title").textContent = title;
  $("action-subtitle").textContent = subtitle;
  $("primary-action").innerHTML = action;
  $("save-button").textContent = state.rfeStage === "intent" ? "Save intent" : "Inputs captured";
}

function setWorkflowStep(index, stateName) {
  const step = document.querySelectorAll(".workflow-step")[index];
  const icon = step.querySelector(".step-icon");
  const state = step.querySelector(".step-state");
  step.classList.toggle("complete", stateName === "done");
  step.classList.toggle("active", stateName === "now");
  icon.textContent = stateName === "done" ? "✓" : String(index + 1);
  state.textContent = stateName === "done" ? "Done" : stateName === "now" ? "Now" : stateName === "next" ? "Next" : stateName === "waiting" ? "Waiting" : "Locked";
}

function updateWorkflow(strat) {
  const steps = strat
    ? ["Pull + inspect", "SME input", "Refine", "Review", "Push / sign off"]
    : ["Capture intent", "Generate RFE", "Review / revise", "Feasibility", "Submit / clone STRAT"];
  ["step-one-label", "step-current", "step-three-label", "step-four-label", "step-five-label"].forEach((id, index) => { $(id).textContent = steps[index]; });
  if (strat) {
    const stratStates = !state.stratOpened ? ["now", "waiting", "waiting", "waiting", "locked"] : state.inputCaptured ? ["done", "done", "now", "waiting", "locked"] : ["done", "now", "next", "waiting", "locked"];
    stratStates.forEach((stepState, index) => setWorkflowStep(index, stepState));
    return;
  }
  const rfeStates = {
    intent: ["now", "next", "waiting", "waiting", "locked"],
    review: ["done", "done", "now", "waiting", "locked"],
    reviewed: ["done", "done", "done", "done", "now"],
    submitted: ["done", "done", "done", "done", "done"],
  }[state.rfeStage];
  rfeStates.forEach((stepState, index) => setWorkflowStep(index, stepState));
}

function switchMode(mode, announce = true) {
  state.mode = mode;
  document.querySelectorAll(".journey-tab").forEach((tab) => {
    const active = tab.dataset.mode === mode;
    tab.classList.toggle("active", active);
    tab.setAttribute("aria-selected", active);
  });
  const strat = mode === "strat";
  const stratLoaded = strat && state.stratOpened;
  $("rfe-inputs").hidden = strat;
  $("strat-lookup").hidden = !strat;
  $("strat-inputs").hidden = !stratLoaded;
  $("input-title").textContent = !strat ? "Shape the business need" : stratLoaded ? "Add technical direction before refinement" : "Open an existing STRAT";
  $("workspace-title").textContent = strat ? "STRAT review" : "RFE creation";
  $("item-key").textContent = stratLoaded ? state.stratKey : strat ? "SELECT TICKET" : state.feature.rfeKey;
  $("item-title").textContent = state.feature.title;
  $("item-summary").textContent = !strat ? state.feature.summary : stratLoaded ? state.feature.summary : "Search for a RHAISTRAT ticket to reconstruct its current Jira, artifact, and review state.";
  $("item-status").textContent = !strat ? "Drafting intent" : !stratLoaded ? "Select STRAT" : (state.inputCaptured ? "Ready to refine" : "Needs SME input");
  $("item-status").previousElementSibling.style.background = !strat || !stratLoaded ? "#e4a327" : "#e4a327";
  $("document-title").textContent = strat ? "STRAT review" : "RFE projection";
  $("document-heading").textContent = !strat ? state.feature.title : stratLoaded ? state.feature.title : "Search for a STRAT ticket to begin";
  $("step-current").textContent = strat ? "SME input" : "Business intent";
  $("primary-section-label").textContent = strat ? "Strategy" : "RFE draft";
  $("secondary-section-label").textContent = strat ? "Scope & testability" : "Assessment preview";
  $("revision").textContent = stratLoaded ? `r${state.revision}` : !strat ? "draft" : "—";
  $("business-need").textContent = !strat ? `Describe the business need for ${state.feature.title}. Keep this input focused on user outcomes and evidence.` : stratLoaded ? `The approved Business Need for ${state.feature.title} is fixed input for refinement.` : "Open a RHAISTRAT ticket to load its immutable Business Need and generated Strategy.";
  $("strategy-copy").textContent = !strat ? `Create an RFE for ${state.feature.title}, review it as a Product Manager, and submit it before the initial STRAT clone.` : stratLoaded ? `The generated Strategy projection for ${state.feature.title} will be refined from Staff Engineer / SME Input.` : "The generated Strategy projection will appear after a STRAT ticket is selected.";
  $("open-question").textContent = !strat ? "Which environments and release milestones must the first version support?" : stratLoaded ? "What is the minimum evidence package required for a disconnected upgrade to be considered valid?" : "Which STRAT ticket should this workspace review?";
  $("action-title").textContent = !strat ? "Business intent is the next valid action" : !stratLoaded ? "Open an existing STRAT" : (state.inputCaptured ? "Regeneration is the next valid action" : "SME input is the next valid action");
  $("action-subtitle").textContent = !strat ? "The coordinator will turn confirmed intent into an assessed RFE." : !stratLoaded ? "Search or select a RHAISTRAT ticket before adding review input." : "Refine and review will unlock after the input is captured.";
  $("save-button").textContent = !strat ? "Save intent" : !stratLoaded ? "Select a ticket" : "Save input";
  $("save-button").disabled = strat && !stratLoaded;
  $("primary-action").innerHTML = !strat ? "Confirm business intent <span>→</span>" : !stratLoaded ? "Open STRAT <span>→</span>" : (state.inputCaptured ? "Regenerate strategy <span>→</span>" : "Add SME input <span>→</span>");
  $("guardrail-banner").querySelector("strong").textContent = !strat ? "One boundary is needed before assessment." : !stratLoaded ? "Select a STRAT ticket to reconstruct state." : "One decision is needed before refine.";
  $("banner-text").textContent = !strat ? "Define the release boundary before assessment can begin." : !stratLoaded ? "Enter or select a RHAISTRAT ticket number. Nothing is loaded until you open it." : (state.inputCaptured ? "The decision is captured. Regenerate to apply it to the strategy projection." : "Confirm whether disconnected environments are required at EA1 or GA.");
  updateWorkflow(strat);
  if (!strat) updateRfeAction();
  refreshGuide();
  if (announce) showToast(strat ? (stratLoaded ? `${state.stratKey} opened for review` : "Search for a STRAT ticket to begin") : "Started a new RFE workspace");
}

document.querySelectorAll(".journey-tab").forEach((tab) => tab.addEventListener("click", () => {
  if (tab.dataset.mode === "strat") {
    state.stratOpened = false;
    state.inputCaptured = false;
    state.published = false;
  } else {
    state.rfeStage = "intent";
    state.rfeInputTouched = false;
  }
  switchMode(tab.dataset.mode);
}));

document.querySelectorAll("#rfe-inputs input, #rfe-inputs select, #rfe-inputs textarea").forEach((field) => field.addEventListener("input", () => {
  state.rfeInputTouched = true;
  refreshGuide();
}));

$("sme-input").addEventListener("input", refreshGuide);

document.querySelectorAll(".quick-reply").forEach((button) => button.addEventListener("click", () => {
  if (state.mode === "strat") {
    updateStratAfterInput(button.dataset.reply);
    return;
  }
  addMessage(button.dataset.reply);
  $("item-status").textContent = "Intent captured";
  $("item-status").previousElementSibling.style.background = "#3fa66d";
  $("banner-text").textContent = "The release boundary is captured. Confirm the intent when the draft is ready for assessment.";
  $("latest-message").textContent = "The boundary is recorded. Confirm the intent when you want me to begin the RFE assessment.";
  state.rfeInputTouched = true;
  refreshGuide();
  addActivity("<strong>Release boundary</strong> captured from conversation");
  showToast("Release boundary captured in the mock RFE");
}));

$("composer-form").addEventListener("submit", (event) => {
  event.preventDefault();
  const input = $("message-input");
  const text = input.value.trim();
  if (!text) return;
  addMessage(text);
  input.value = "";
  addActivity("<strong>Human input</strong> added to the session");
  showToast("Message added to the mock conversation");
});

$("strat-lookup").addEventListener("submit", (event) => {
  event.preventDefault();
  openStrat($("strat-key").value);
});

$("recent-strats").addEventListener("change", (event) => {
  if (event.target.value) $("strat-key").value = event.target.value;
});

$("primary-action").addEventListener("click", () => {
  if (state.mode === "rfe") {
    if (state.rfeStage === "intent") {
      if (!$('rfe-inputs').checkValidity()) { $('rfe-inputs').reportValidity(); return; }
      state.rfeStage = "review";
      $("business-need").textContent = `${$("rfe-problem").value} Affected customers: ${$("rfe-customers").value}.`;
      $("strategy-copy").textContent = "The RFE draft captures the business need, affected customers, evidence-based justification, success criteria, and a single focused request boundary.";
      $("banner-text").textContent = "The draft is ready for rubric scoring, technical feasibility review, and revision if findings need attention.";
      $("latest-message").textContent = "The business inputs are captured. The next step is the source review flow: assessment, feasibility, and revision when needed.";
      updateRfeAction();
      updateWorkflow(false);
      refreshGuide();
      addActivity("<strong>RFE draft</strong> generated from confirmed business inputs");
      addMessage("The business need is captured without prescribing implementation. I’ll run the RFE review flow next.", false);
      showToast("RFE draft created — review is now available");
    } else if (state.rfeStage === "review") {
      state.rfeStage = "reviewed";
      $("item-status").previousElementSibling.style.background = "#3fa66d";
      $("finding-chip").textContent = "Review complete";
      $("finding-chip").className = "finding-chip";
      $("finding-copy").innerHTML = "<strong>RFE review:</strong> rubric assessment and technical feasibility completed. Any unresolved findings must be addressed before submission.";
      $("banner-text").textContent = "The RFE has a review result. Confirm submission only after checking the findings and the exact draft revision.";
      updateRfeAction();
      updateWorkflow(false);
      refreshGuide();
      addActivity("<strong>RFE review</strong> completed: rubric + feasibility");
      addMessage("Review completed. The RFE is ready for an explicit submission decision; no Jira write has occurred.", false);
      showToast("RFE review completed in the mock session");
    } else if (state.rfeStage === "reviewed") {
      state.rfeStage = "submitted";
      $("item-status").previousElementSibling.style.background = "#3fa66d";
      $("banner-text").textContent = "RHAIRFE submission is simulated. The approved RFE is now the immutable Business Need input for the initial STRAT clone.";
      updateRfeAction();
      updateWorkflow(false);
      refreshGuide();
      addActivity("<strong>RFE submission</strong> approved for Jira");
      addMessage("The RFE is marked submitted in this prototype. The next lifecycle action is to clone it into its initial STRAT.", false);
      showToast("RFE submission approved — STRAT handoff is ready");
    } else {
      openStrat(state.feature.cloneKey || state.feature.stratKey || "RHAISTRAT-42", true);
    }
    return;
  }
  if (!state.stratOpened) {
    openStrat($("strat-key").value);
    return;
  }
  if (!state.inputCaptured) {
    if ($("sme-input").value.trim()) updateStratAfterInput($('sme-input').value.trim());
    else { $("sme-input").focus(); showToast("Add Staff Engineer / SME Input before refinement"); }
    return;
  }
  if (!state.published) {
    state.published = true;
    $("item-status").textContent = "Reviewed · needs attention";
    $("action-title").textContent = "Push for CI re-evaluation is the next valid action";
    $("action-subtitle").textContent = "This mock strategy has findings, so signoff is unavailable until CI review passes.";
    $("primary-action").innerHTML = "Push for CI review <span>→</span>";
    $("guardrail-banner").querySelector("strong").textContent = "Review completed with findings.";
    $("banner-text").textContent = "The strategy must be pushed to CI for re-evaluation; signoff is reserved for rubric-pass strategies.";
    addActivity("<strong>Refine and review</strong> completed for the exact projection");
    addMessage("The refined projection has findings, so this path is needs-attention. Push it back for CI re-evaluation before signoff.", false);
    showToast("Mock strategy review completed — needs attention");
  } else {
    addActivity("<strong>Strategy push</strong> approved by James Tanner", "waiting");
    showToast("No Jira write performed — this is a prototype");
  }
});

$("save-button").addEventListener("click", () => {
  if (state.mode === "strat") {
    if ($("sme-input").value.trim()) updateStratAfterInput($('sme-input').value.trim());
    else { $("sme-input").focus(); showToast("Add Staff Engineer / SME Input before saving"); }
  } else showToast("Business intent saved to the mock session");
});

$("diff-button").addEventListener("click", () => showToast("Diff view is represented by the highlighted generated sections in this iteration"));
$("authority-button").addEventListener("click", () => showToast("Authority classes: human input, authoritative context, generated projection, workflow state"));
$("answer-button").addEventListener("click", () => { $("message-input").value = "The minimum evidence package should include preflight results, post-upgrade health, and retained logs."; $("message-input").focus(); });
$("refresh-button").addEventListener("click", () => { addActivity("<strong>External state</strong> refreshed — no drift detected"); showToast("Mock Jira and artifact state refreshed"); });
document.querySelector(".dismiss-button").addEventListener("click", (event) => event.currentTarget.closest(".guardrail-banner").remove());
  $("user-menu").addEventListener("click", () => showToast("Mock identity: James Tanner · future SSO boundary"));

document.querySelectorAll(".feature-row").forEach((row) => row.addEventListener("click", () => openFeature(row.dataset.feature)));
$("create-feature-button").addEventListener("click", startNewFeature);
$("back-to-features").addEventListener("click", showLanding);

function filterFeatures() {
  const query = $("feature-search").value.trim().toLowerCase();
  const rows = [...document.querySelectorAll(".feature-row")];
  const visibleRows = rows.filter((row) => {
    const matches = !query || row.textContent.toLowerCase().includes(query);
    row.hidden = !matches;
    return matches;
  });
  const hasResults = visibleRows.length > 0;
  $("feature-table-wrap").hidden = !hasResults;
  $("feature-empty-state").hidden = hasResults;
  $("clear-feature-search").hidden = !query;
  $("feature-count").textContent = query
    ? `${visibleRows.length} of ${rows.length} features · Jira remains the workflow system of record`
    : `${rows.length} features · Jira remains the workflow system of record`;
}

$("feature-search").addEventListener("input", filterFeatures);
$("feature-search").addEventListener("keydown", (event) => {
  if (event.key === "Escape") {
    $("feature-search").value = "";
    filterFeatures();
  }
});
$("clear-feature-search").addEventListener("click", () => {
  $("feature-search").value = "";
  filterFeatures();
  $("feature-search").focus();
});

// The first screen is the feature portfolio; creation and review happen inside a selected feature.
showLanding();
