const $ = (id) => document.getElementById(id);
const code = $("code"), gutter = $("gutter"), review = $("review"), editorWrap = $("editorWrap");
const analyzeBtn = $("analyze"), editBtn = $("edit");
let uploadedFilename = null;

const EXAMPLE = `import os
import json

def add_item(item, items=[]):
    items.append(item)
    return items

def average(values):
    total = 0
    for v in values:
        total += v
    return total / len(values)

def run(user_input):
    try:
        result = eval(user_input)
    except:
        pass
    list = [1, 2, 3]
    if result == None:
        return 0
    return result
`;

function esc(s) {
  return String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}

function updateGutter() {
  const n = code.value.split("\n").length;
  gutter.textContent = Array.from({ length: n }, (_, i) => i + 1).join("\n");
  gutter.scrollTop = code.scrollTop;
}
code.addEventListener("input", updateGutter);
code.addEventListener("scroll", () => (gutter.scrollTop = code.scrollTop));

$("example").addEventListener("click", () => {
  $("language").value = "python";
  uploadedFilename = null;
  code.value = EXAMPLE;
  showEditor();
  updateGutter();
});

function showEditor() {
  editorWrap.hidden = false;
  review.hidden = true;
  editBtn.hidden = true;
  $("example").hidden = false;
}

editBtn.addEventListener("click", showEditor);

fetch("/api/health").then((r) => r.json()).then((h) => {
  $("engine").textContent = `AI engine: ${h.provider} · ${h.model}`;
}).catch(() => ($("engine").textContent = "Server not reachable"));

analyzeBtn.addEventListener("click", async () => {
  analyzeBtn.disabled = true;
  analyzeBtn.textContent = "Analyzing…";
  try {
    const res = await fetch("/api/analyze", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        code: code.value,
        language: $("language").value,
        filename: uploadedFilename,
        use_ai: $("useAi").checked,
      }),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.error || "Analysis failed.");
    render(data);
  } catch (e) {
    $("empty").hidden = true;
    $("summary").hidden = false;
    $("scoreBox").hidden = true;
    $("counts").innerHTML = "";
    $("overall").textContent = "";
    const n = $("notice");
    n.hidden = false;
    n.textContent = e.message;
  } finally {
    analyzeBtn.disabled = false;
    analyzeBtn.textContent = "Analyze code";
  }
});

function render(data) {
  const lines = code.value.split("\n");
  const byLine = {};
  data.findings.forEach((f) => (byLine[f.line] ||= []).push(f));
  const rank = { error: 0, warning: 1, info: 2 };

  let html = "";
  lines.forEach((text, i) => {
    const n = i + 1, notes = byLine[n];
    const worst = notes ? notes.reduce((a, b) => (rank[a.severity] <= rank[b.severity] ? a : b)).severity : "";
    html += `<div class="row ${worst}"><span class="ln">${n}</span><pre>${esc(text) || " "}</pre></div>`;
    if (notes) {
      html += `<div class="notes">` + notes.map((f) => `
        <div class="note">
          <div class="head"><span class="sev ${f.severity}">${f.severity}</span>
            <span class="src ${f.source}">${f.source === "ai" ? "AI review" : "Rule check"} · ${esc(f.category)}</span></div>
          <div>${esc(f.message)}</div>
          ${f.suggestion ? `<p class="fix"><b>Fix:</b> ${esc(f.suggestion)}</p>` : ""}
        </div>`).join("") + `</div>`;
    }
  });
  if (!data.findings.length) html += `<p class="clean">No issues found.</p>`;
  review.innerHTML = html;

  editorWrap.hidden = true;
  review.hidden = false;
  editBtn.hidden = false;
  $("example").hidden = true;

  $("empty").hidden = true;
  $("summary").hidden = false;
  $("scoreBox").hidden = data.score == null;
  if (data.score != null) $("score").textContent = data.score;
  $("counts").innerHTML = ["error", "warning", "info"]
    .map((s) => `<li class="${s}">${data.counts[s]} ${s}${data.counts[s] === 1 ? "" : "s"}</li>`).join("");
  const n = $("notice");
  n.hidden = !data.notice;
  n.textContent = data.notice || "";
  $("overall").textContent = data.summary || (data.ai ? "The AI model gave no summary." : "AI review was turned off. Showing rule checks only.");
}

$("logoutBtn").addEventListener("click", async () => {
  await fetch("/api/logout", { method: "POST" });
  window.location.replace("/login");
});

$("upload").addEventListener("click", () => $("fileInput").click());
$("fileInput").addEventListener("change", async () => {
  const file = $("fileInput").files[0];
  if (!file) return;
  const form = new FormData();
  form.append("file", file);
  try {
    const res = await fetch("/api/upload", { method: "POST", body: form });
    const data = await res.json();
    if (!res.ok) throw new Error(data.error || "Upload failed.");
    code.value = data.code;
    $("language").value = data.language;
    uploadedFilename = data.filename;
    showEditor();
    updateGutter();
  } catch (error) {
    alert(error.message);
  } finally {
    $("fileInput").value = "";
  }
});

$("historyBtn").addEventListener("click", loadHistory);
$("historyClose").addEventListener("click", () => $("historyBackdrop").hidden = true);
$("historyBackdrop").addEventListener("click", (event) => {
  if (event.target === $("historyBackdrop")) $("historyBackdrop").hidden = true;
});

async function loadHistory() {
  $("historyBackdrop").hidden = false;
  $("historyList").innerHTML = "<p>Loading…</p>";
  const res = await fetch("/api/history");
  const data = await res.json();
  if (!res.ok) {
    $("historyList").innerHTML = `<p>${esc(data.error || "Could not load history.")}</p>`;
    return;
  }
  if (!data.items.length) {
    $("historyList").innerHTML = "<p>No analyses saved yet.</p>";
    return;
  }
  $("historyList").innerHTML = data.items.map((item) => `
    <article class="history-item">
      <div class="history-main">
        <div class="history-name">${esc(item.filename || "Pasted code")}</div>
        <div class="history-meta">${esc(item.language)} · ${item.score == null ? "No AI score" : `${item.score}/100`} · ${esc(new Date(item.created_at).toLocaleString())}</div>
      </div>
      <div class="history-actions">
        <button class="ghost" type="button" data-open="${item.id}">Open</button>
        <button class="ghost" type="button" data-delete="${item.id}">Delete</button>
      </div>
    </article>`).join("");
}

$("historyList").addEventListener("click", async (event) => {
  const openId = event.target.dataset.open;
  const deleteId = event.target.dataset.delete;
  if (openId) {
    const res = await fetch(`/api/history/${openId}`);
    const item = await res.json();
    if (!res.ok) return alert(item.error || "Could not open history.");
    code.value = item.code;
    $("language").value = item.language;
    uploadedFilename = item.filename;
    const counts = { error: 0, warning: 0, info: 0 };
    item.findings.forEach((finding) => {
      if (Object.hasOwn(counts, finding.severity)) counts[finding.severity]++;
    });
    render({
      findings: item.findings,
      counts,
      summary: item.summary || "Saved analysis loaded from history.",
      score: item.score,
      ai: item.score == null ? null : {},
      notice: null,
    });
    updateGutter();
    $("historyBackdrop").hidden = true;
  }
  if (deleteId) {
    await fetch(`/api/history/${deleteId}`, { method: "DELETE" });
    loadHistory();
  }
});

updateGutter();
