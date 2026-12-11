const byId = (id) => document.getElementById(id);

const loginForm = byId("login-form");
const loginMessage = byId("login-message");
const uploadForm = byId("upload-form");
const uploadMessage = byId("upload-message");
const documentList = byId("document-list");
const reviewQueue = byId("review-queue");
const reviewMessage = byId("review-message");

const MAX_FILE_BYTES = 5 * 1024 * 1024;
let accessToken = "";
let listRequest = 0;

function showSignIn(message = "") {
  document.querySelector("dialog.review-report[open]")?.close();
  accessToken = "";
  listRequest += 1;
  loginForm.reset();
  byId("known-applications").replaceChildren();
  byId("admin-rows").replaceChildren();
  byId("admin-message").textContent = "";
  byId("admin-panel").hidden = true;
  byId("register-panel").hidden = true;
  byId("switch-account").hidden = true;
  uploadForm.reset();
  byId("pdf-file").disabled = false;
  documentList.replaceChildren();
  reviewQueue.replaceChildren();
  byId("account-email").textContent = "";
  byId("account-role").textContent = "";
  byId("list-message").textContent = "";
  uploadMessage.textContent = "";
  reviewMessage.textContent = "";
  byId("upload-button").disabled = false;
  byId("applicant-documents").hidden = true;
  byId("reviewer-panel").hidden = true;
  byId("account-panel").hidden = true;
  byId("login-panel").hidden = false;
  loginMessage.textContent = message;
  byId("email").focus();
}

byId("switch-account").addEventListener("click", () => showSignIn());

async function sessionFetch(path, token, options = {}) {
  const response = await fetch(path, {
    ...options,
    headers: { ...options.headers, Authorization: "Bearer " + token },
  });
  if (token !== accessToken) return null;
  if (response.status === 401) {
    showSignIn("Your session expired. Please sign in again.");
    return null;
  }
  return response;
}

loginForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  const button = byId("submit-button");
  button.disabled = true;
  loginMessage.textContent = "Signing in…";

  try {
    const response = await fetch("/api/login", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        email: byId("email").value.trim(),
        password: byId("password").value,
      }),
    });

    if (!response.ok) {
      loginMessage.textContent = response.status === 401
        ? "The email or password is incorrect."
        : "Sign-in is unavailable. Please try again.";
      return;
    }

    const session = await response.json();
    const profileResponse = await fetch("/api/me", {
      headers: { Authorization: "Bearer " + session.access_token },
    });
    if (!profileResponse.ok) {
      loginMessage.textContent = "Could not load your account. Please sign in again.";
      return;
    }

    const profile = await profileResponse.json();
    accessToken = session.access_token;
    byId("password").value = "";
    loginMessage.textContent = "";
    byId("account-email").textContent = profile.email;
    byId("account-role").textContent = profile.role;
    byId("login-panel").hidden = true;
    byId("account-panel").hidden = false;
    byId("switch-account").hidden = false;
    byId("admin-panel").hidden = profile.role !== "Admin";
    byId("account-heading").textContent = profile.role + " workspace";
    byId("applicant-documents").hidden = profile.role !== "Applicant";
    byId("reviewer-panel").hidden = profile.role !== "Reviewer";
    byId("account-heading").focus();

    if (profile.role === "Applicant") await loadDocuments();
    if (profile.role === "Reviewer") await loadReviewQueue();
    if (profile.role === "Admin") await loadAdminUsers();
  } catch {
    loginMessage.textContent = "Could not reach DocVerify. Check that Docker is running.";
  } finally {
    button.disabled = false;
  }
});

async function loadDocuments() {
  const token = accessToken;
  const request = ++listRequest;
  const message = byId("list-message");
  message.textContent = "Loading documents…";
  try {
    const response = await sessionFetch("/api/documents", token);
    if (!response || request !== listRequest) return;
    if (!response.ok) throw new Error();

    const documents = await response.json();
    if (request !== listRequest) return;
    const options = Array.from(new Set(documents.map(doc => doc.application_title))).map(title => {
      const option = document.createElement("option");
      option.value = title;
      return option;
    });
    byId("known-applications").replaceChildren(...options);
    documentList.replaceChildren();
    for (const doc of documents) {
      const item = document.createElement("li");
      const name = documentLabel(doc);
      const status = document.createElement("strong");
      status.textContent = doc.review_status;
      status.className = "badge " + doc.review_status.toLowerCase();
      item.append(name, " ", status);
      documentList.append(item);
    }
    message.textContent = documents.length ? "" : "You haven’t uploaded a document yet.";
  } catch {
    if (request === listRequest) message.textContent = "Could not load your documents.";
  }
}

const filePicker = byId("pdf-file");
const selection = byId("selected-files");

const categoryPicker = byId("document-type");
const fileHelp = byId("file-help");
const defaultFileHelp = fileHelp.textContent;

function updateFileLimit() {
  const single = categoryPicker.value === "IELTS certificate";
  if (single && filePicker.files.length > 1) {
    filePicker.value = "";
    uploadMessage.textContent = "Select one file for the IELTS certificate.";
    renderSelection();
  }
  filePicker.multiple = !single;
  fileHelp.textContent = single
    ? "Choose one IELTS certificate per application. PDF, JPG or PNG, up to 5 MiB and 25 megapixels per image."
    : defaultFileHelp;
}
categoryPicker.addEventListener("change", updateFileLimit);
updateFileLimit();

function renderSelection() {
  selection.replaceChildren();
  const files = Array.from(filePicker.files);
  if (!files.length) selection.textContent = "No files selected";
  files.forEach((file, index) => {
    const row = document.createElement("div");
    row.className = "selected-row";
    const name = document.createElement("span");
    name.textContent = file.name;
    if (file.size > MAX_FILE_BYTES) name.textContent += " — exceeds 5 MiB";
    const remove = document.createElement("button");
    remove.type = "button";
    remove.textContent = "Remove";
    remove.setAttribute("aria-label", "Remove " + file.name);
    remove.addEventListener("click", () => {
      const remaining = new DataTransfer();
      Array.from(filePicker.files).forEach((entry, position) => {
        if (position !== index) remaining.items.add(entry);
      });
      filePicker.files = remaining.files;
      uploadMessage.textContent = "";
      renderSelection();
      const buttons = selection.querySelectorAll("button");
      (buttons[Math.min(index, buttons.length - 1)] || filePicker).focus();
    });
    row.append(name, remove);
    selection.append(row);
  });
}
filePicker.addEventListener("change", () => {
  uploadMessage.textContent = "";
  renderSelection();
});
uploadForm.addEventListener("reset", () => {
  byId("selected-files").textContent = "No files selected";
  queueMicrotask(updateFileLimit);
});

uploadForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  const files = Array.from(byId("pdf-file").files);
  if (!files.length || files.length > 10) {
    uploadMessage.textContent = "Choose between 1 and 10 files.";
    return;
  }
  const invalid = files.find(file => !/\.(pdf|jpe?g|png)$/i.test(file.name) || file.size > MAX_FILE_BYTES);
  if (invalid) {
    uploadMessage.textContent = invalid.name + ": choose a PDF, JPG or PNG of 5 MiB or less.";
    return;
  }

  const token = accessToken;
  const body = new FormData();
  const title = byId("application-title").value.trim();
  body.append("application", title);
  body.append("document_type", byId("document-type").value);
  body.append("notes", byId("document-notes").value);
  for (const file of files) body.append("files", file);
  filePicker.disabled = true;
  selection.querySelectorAll("button").forEach(button => { button.disabled = true; });
  byId("upload-button").disabled = true;
  uploadMessage.textContent = "Uploading…";

  try {
    const response = await sessionFetch("/api/documents/batch", token, { method: "POST", body });
    if (!response) return;
    if (!response.ok) {
      const error = await response.json().catch(() => ({}));
      if (token === accessToken) {
        uploadMessage.textContent = typeof error.detail === "string"
          ? error.detail : "Upload failed (" + response.status + ").";
      }
      return;
    }
    uploadForm.reset();
    byId("application-title").value = title;
    uploadMessage.textContent = files.length === 1 ? files[0].name + " uploaded." : files.length + " documents uploaded.";
    await loadDocuments();
  } catch {
    if (token === accessToken) {
      uploadMessage.textContent = "Connection interrupted. Check your list before uploading again.";
    }
  } finally {
    if (token === accessToken) {
      filePicker.disabled = false;
      byId("upload-button").disabled = false;
      renderSelection();
    }
  }
});

async function loadReviewQueue() {
  const token = accessToken;
  reviewMessage.textContent = "Loading pending reviews…";
  try {
    const response = await sessionFetch("/api/reviewer/documents", token);
    if (!response) return;
    if (!response.ok) throw new Error();

    const documents = await response.json();
    if (token !== accessToken) return;
    reviewQueue.replaceChildren();
    for (const doc of documents) {
      const item = document.createElement("li");
      const name = documentLabel(doc);

      const button = document.createElement("button");
      button.type = "button";
      button.textContent = "Open file";
      button.setAttribute("aria-label", "Open " + doc.original_filename);
      button.addEventListener("click", () => openReviewerPdf(doc.id));

      const actions = document.createElement("div");
      actions.className = "actions";
const reportButton = document.createElement("button");
reportButton.type = "button";
reportButton.textContent = "View report";
reportButton.setAttribute("aria-label", "View report for " + doc.original_filename);
reportButton.addEventListener("click", () => showReviewerReport(doc, reportButton));

actions.append(button, reportButton);
      for (const decision of ["Approved", "Rejected"]) {
        const action = document.createElement("button");
        action.textContent = decision === "Approved" ? "Approve" : "Reject";
        action.className = decision === "Rejected" ? "reject" : "approve";
        action.addEventListener("click", () => decide(doc, decision, item));
        actions.append(action);
      }
      item.append(name, actions);
      reviewQueue.append(item);
    }
    reviewMessage.textContent = documents.length ? "" : "No documents are awaiting review.";
  } catch {
    if (token === accessToken) reviewMessage.textContent = "Could not load the review queue.";
  }
}

async function openReviewerPdf(documentId) {
  const token = accessToken;
  const tab = window.open("about:blank", "_blank");
  if (!tab) {
    reviewMessage.textContent = "Allow pop-ups for DocVerify, then click Open file again.";
    return;
  }

  tab.opener = null;
  tab.document.title = "Opening file";
  tab.document.body.textContent = "Loading file…";
  reviewMessage.textContent = "";
  let pdfUrl;

  try {
    const response = await sessionFetch("/api/reviewer/documents/" + documentId + "/file", token, {
      headers: { Accept: "application/pdf, image/jpeg, image/png" },
    });
    if (!response || tab.closed) {
      tab.close();
      return;
    }
    if (!response.ok) throw new Error("Could not open the file (" + response.status + ").");

    const pdf = await response.blob();
    if (token !== accessToken || tab.closed) {
      tab.close();
      return;
    }
    if (!["application/pdf", "image/jpeg", "image/png"].includes(pdf.type.split(";")[0])) {
      throw new Error("The server returned an unexpected file type.");
    }

    pdfUrl = URL.createObjectURL(pdf);
    tab.location.replace(pdfUrl);
    const cleanup = window.setInterval(() => {
      if (tab.closed) {
        URL.revokeObjectURL(pdfUrl);
        window.clearInterval(cleanup);
      }
    }, 1000);
  } catch (error) {
    tab.close();
    if (pdfUrl) URL.revokeObjectURL(pdfUrl);
    if (token === accessToken) reviewMessage.textContent = error.message || "Could not open the file.";
  }
}

function documentLabel(doc) {
  const label = document.createElement("div");
  label.className = "doc";
  const filename = document.createElement("strong");
  filename.textContent = doc.original_filename;
  const owner = document.createElement("span");
  owner.className = "owner";
  owner.textContent = "Applicant: " + (doc.applicant_name || doc.applicant_email || "Name unavailable");
  const metadata = document.createElement("span");
  metadata.className = "owner";
  metadata.textContent = [doc.application_title, doc.document_type].join(" · ");
  label.append(filename, owner, metadata);
  if (doc.notes) {
    const notes = document.createElement("span");
    notes.textContent = doc.notes;
    label.append(notes);
  }
  return label;
}

function confirmDecision(filename, decision) {
  const dialog = document.getElementById("decision-dialog");
  const submit = document.getElementById("decision-submit");
  const action = decision === "Approved" ? "Approve" : "Reject";
  document.getElementById("decision-title").textContent = action + " this document?";
  document.getElementById("decision-file").textContent = filename;
  submit.textContent = action + " document";
  submit.dataset.action = action.toLowerCase();
  dialog.returnValue = "";
  dialog.showModal();
  return new Promise(resolve => {
    dialog.addEventListener("close", () => resolve(dialog.returnValue === "confirm"), { once: true });
  });
}

async function decide(doc, decision, item) {
  const token = accessToken;
  if (!await confirmDecision(doc.original_filename, decision)) return;
  if (token !== accessToken || !item.isConnected) return;
  const buttons = item.querySelectorAll("button");
  buttons.forEach(button => { button.disabled = true; });
  try {
    const response = await sessionFetch("/api/reviewer/documents/" + doc.id + "/decision", token, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ decision }),
    });
    if (!response || token !== accessToken) return;
    if (!response.ok && response.status !== 409) throw new Error();
    item.remove();
    reviewMessage.textContent = response.ok
      ? doc.original_filename + ": " + decision + "."
      : "This submission was already reviewed.";
    if (!reviewQueue.children.length) reviewMessage.textContent += " No pending reviews.";
  } catch {
    if (token === accessToken) reviewMessage.textContent = "Could not confirm the decision. Check the queue before retrying.";
  } finally {
    buttons.forEach(button => { button.disabled = false; });
  }
}

function roleEditor(user, token, message) {
  const controls = document.createElement("div");
  controls.className = "role-editor";
  const select = document.createElement("select");
  select.setAttribute("aria-label", "Role for " + user.email);
  for (const role of ["Applicant", "Reviewer", "Admin"]) select.add(new Option(role, role));
  select.value = user.role;
  const save = document.createElement("button");
  save.type = "button";
  save.textContent = "Save";
  save.disabled = true;
  select.addEventListener("change", () => { save.disabled = select.value === user.role; });
  save.addEventListener("click", async () => {
    const role = select.value;
    if (!window.confirm("Change " + user.email + " from " + user.role + " to " + role + "?")) return;
    select.disabled = true;
    save.disabled = true;
    try {
      const response = await sessionFetch("/api/admin/users/" + user.id + "/role", token, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ role }),
      });
      if (!response) return;
      if (!response.ok) {
        const error = await response.json();
        throw new Error(typeof error.detail === "string" ? error.detail : "Could not save role.");
      }
      const updated = await response.json();
      if (token !== accessToken) return;
      user.role = updated.role;
      select.value = updated.role;
      message.textContent = user.email + " now has the " + updated.role + " role.";
    } catch (error) {
      if (token === accessToken) message.textContent = error.message || "Could not save role.";
    } finally {
      select.disabled = false;
      save.disabled = select.value === user.role;
    }
  });
  controls.append(select, save);
  return controls;
}

async function loadAdminUsers() {
  const token = accessToken;
  const message = byId("admin-message");
  message.textContent = "Loading users…";
  try {
    const response = await sessionFetch("/api/admin/users", token);
    if (!response) return;
    if (!response.ok) throw new Error();
    const users = await response.json();
    if (token !== accessToken) return;
    const rows = byId("admin-rows");
    rows.replaceChildren();
    for (const user of users) {
      const row = rows.insertRow();
      row.insertCell().textContent = user.id;
      row.insertCell().textContent = user.email;
      const cell = row.insertCell();
      if (user.email === byId("account-email").textContent) {
        cell.textContent = user.role;
      } else {
        cell.append(roleEditor(user, token, message));
      }
    }
    message.textContent = users.length ? "" : "No registered users.";
  } catch {
    if (token === accessToken) message.textContent = "Could not load the registered users.";
  }
}

const registerForm = byId("register-form");
byId("show-register").addEventListener("click", () => {
  registerForm.reset();
  byId("register-message").textContent = "";
  byId("register-email").value = byId("email").value.trim();
  byId("password").value = "";
  byId("login-panel").hidden = true;
  byId("register-panel").hidden = false;
  byId("register-name").focus();
});
byId("back-to-login").addEventListener("click", () => {
  registerForm.reset();
  showSignIn();
});
registerForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  const email = byId("register-email").value.trim();
  const name = byId("register-name").value.trim();
  const message = byId("register-message");
  if (!name) {
    message.textContent = "Enter your name.";
    byId("register-name").focus();
    return;
  }
  byId("register-submit").disabled = true;
  byId("back-to-login").disabled = true;
  message.textContent = "Creating account…";
  try {
    const response = await fetch("/api/register", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ email, full_name: name, password: byId("register-password").value }),
    });
    if (!response.ok) {
      message.textContent = response.status === 409
        ? "This email is already registered. Sign in to continue."
        : "Could not register. Check your name, email and password.";
      return;
    }
    registerForm.reset();
    showSignIn("Account created. Sign in to continue.");
    byId("email").value = email;
    byId("password").focus();
  } catch {
    message.textContent = "Could not reach DocVerify.";
  } finally {
    byId("register-submit").disabled = false;
    byId("back-to-login").disabled = false;
  }
});

function renderReviewerReport(container, saved) {
  function add(parent, tag, text) {
    const node = document.createElement(tag);
    node.textContent = text;
    parent.append(node);
    return node;
  }

  const report = saved.report;
  const labels = {
    credential_revocation: "Credential revocation",
    document_category: "Document category",
    transcript_completeness: "Transcript completeness",
    institution_recognition: "Institution recognition",
    grade_conversion: "Grade conversion",
    english_language_requirement: "English language requirement",
  };
  const priority = { Rejected: 0, "Needs Review": 1, Verified: 2 };
  const checks = [...report.checks].sort(
    (a, b) => (priority[a.status] ?? 3) - (priority[b.status] ?? 3)
  );

  container.replaceChildren();
  container.className = "rr-workspace";
  const metrics = add(container, "div", "");
  metrics.className = "rr-metrics";
  const verdict = add(metrics, "strong", report.overall_status);
  verdict.dataset.status = report.overall_status;
  const coverage = add(metrics, "span", report.confidence_score + "% evidence coverage");
  coverage.title = report.supported_checks + " of " + report.applicable_checks + " applicable checks have both citations.";

  const nav = add(container, "nav", "");
  nav.className = "rr-nav";
  nav.setAttribute("aria-label", "Report sections");
  const label = add(container, "label", "Report section");
  const select = add(label, "select", "");
  function option(value, text, status) {
    add(select, "option", status ? text + " — " + status : text).value = value;
    const button = add(nav, "button", text);
    button.type = "button";
    button.value = value;
    if (status) add(button, "small", status);
    button.addEventListener("click", () => {
      select.value = value;
      display();
    });
  }
  option("overview", "Summary");
  checks.forEach((check, index) => {
    option(String(index), labels[check.check] || check.check, check.status);
  });
  option("metadata", "Technical details");

  const panel = add(container, "section", "");
  panel.className = "rr-pane";
  panel.tabIndex = 0;
  panel.setAttribute("aria-label", "Selected report section");

  function display() {
    for (const button of nav.children) {
      button.setAttribute("aria-pressed", String(button.value === select.value));
    }
    panel.replaceChildren();
    if (select.value === "overview") {
      add(panel, "h3", "Summary");
      add(panel, "p", report.summary);
      add(panel, "small", coverage.title);
    } else if (select.value === "metadata") {
      add(panel, "h3", "Technical details");
      add(panel, "p", "Configured model: " + saved.model_name);
      add(panel, "p", "Report prompt version: " + saved.prompt_version);
      add(panel, "p", "Generated: " + new Date(saved.generated_at).toLocaleString());
    } else {
      const check = checks[Number(select.value)];
      add(panel, "h3", labels[check.check] || check.check);
      add(panel, "p", check.explanation);
      const source = check.knowledge_citation;
      if (source) {
        add(panel, "small", `Rule ${source.source_id} · Version ${source.source_version} · Chunk ${source.chunk_number}`);
      }
      const citations = check.document_citation
        ? [["Document", check.document_citation]]
        : Object.entries(check.document_citations || {});
      for (const [field, citation] of citations) {
        const excerpt = add(panel, "blockquote", "");
        add(excerpt, "small", field.replaceAll("_", " ") + " · Page " + citation.page);
        add(excerpt, "div", citation.quote);
      }
    }
    panel.scrollTop = 0;
  }
  select.addEventListener("change", display);
  display();
}

function showReviewerReport(doc, trigger) {
  const token = accessToken;
  const dialog = document.createElement("dialog");
  dialog.className = "review-report";
  dialog.setAttribute("aria-label", "Verification report for " + doc.original_filename);

  const title = document.createElement("h2");
  title.textContent = "Verification report";
  const filename = document.createElement("p");
  filename.textContent = doc.original_filename;

  const message = document.createElement("p");
  message.setAttribute("role", "status");
  const content = document.createElement("div");

  const generate = document.createElement("button");
  generate.type = "button";
  generate.textContent = "Generate report";
  generate.hidden = true;

  const close = document.createElement("button");
  close.type = "button";
  close.textContent = "Close";
  close.addEventListener("click", () => dialog.close());

  const heading = document.createElement("div");
  heading.className = "rr-header";
  const identity = document.createElement("div");
  identity.append(title, filename);
  heading.append(identity, close);
  dialog.append(heading, message, content, generate);
  document.body.append(dialog);
  dialog.addEventListener("close", () => {
    dialog.remove();
    if (trigger.isConnected) trigger.focus();
  }, { once: true });
  dialog.showModal();

  async function load(method) {
    generate.disabled = true;
    message.textContent = method === "POST" ? "Generating report…" : "Loading report…";

    try {
      const url = `/api/reviewer/documents/${doc.id}/report`;
      const response = await sessionFetch(url, token, { method });
      if (!dialog.open) return;
      if (!response || token !== accessToken) {
        dialog.close();
        return;
      }

      if (!response.ok) {
        const error = await response.json().catch(() => ({}));
        throw new Error(error.detail || `Report request failed (${response.status}).`);
      }

      const saved = await response.json();
      if (!dialog.open || token !== accessToken) return;

      generate.hidden = saved !== null;
      if (saved === null) {
        message.textContent = "No report has been generated for this document.";
      } else {
        message.textContent = "";
        renderReviewerReport(content, saved);
      }
    } catch (error) {
      if (dialog.open && token === accessToken) {
        message.textContent = error.message || "Could not load the verification report.";
      }
    } finally {
      generate.disabled = false;
    }
  }

  generate.addEventListener("click", () => load("POST"));
  load("GET");
}
