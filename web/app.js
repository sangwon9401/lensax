// Jarvis Glass 시뮬레이터: 실제 안경 대신 브라우저에서 HUD와 알림 흐름을 확인한다.
const $ = (id) => document.getElementById(id);
let userId = null, sock = null, meetingId = null, hudTimer = null;

const api = async (path, opts = {}) => {
  const r = await fetch(path, { headers: { "Content-Type": "application/json" }, ...opts });
  if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail || r.statusText);
  return r.json();
};
const post = (path, body) => api(path, { method: "POST", body: JSON.stringify(body) });
const hhmm = (iso) => iso ? new Date(iso).toTimeString().slice(0, 5) : "--:--";
const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));

function speak(text) {
  if (!$("tts").checked || !("speechSynthesis" in window)) return;
  speechSynthesis.cancel();
  const u = new SpeechSynthesisUtterance(text.replace(/\(출처:.*?\)/g, ""));
  u.lang = "ko-KR"; speechSynthesis.speak(u);
}
function hud(text, ms = 15000) {
  const el = $("hud-main");
  el.textContent = text; el.classList.remove("hidden");
  clearTimeout(hudTimer); hudTimer = setTimeout(() => el.classList.add("hidden"), ms);
}
function toast(ev) {
  const el = document.createElement("div");
  el.className = `toast ${ev.type}`;
  el.innerHTML = `<b>${esc(ev.title)}</b>${esc(ev.body)}`;
  $("toasts").prepend(el);
  while ($("toasts").children.length > 3) $("toasts").lastChild.remove();
  setTimeout(() => el.remove(), 12000);
}
const out = (x) => { $("out").textContent = typeof x === "string" ? x : JSON.stringify(x, null, 2); };

setInterval(() => { $("clock").textContent = new Date().toTimeString().slice(0, 5); }, 1000);

async function init() {
  const users = await api("/api/users");
  $("user").innerHTML = users.map((u) => `<option value="${u.id}">${esc(u.name)} · ${esc(u.department)}</option>`).join("");
  const h = await api("/api/health");
  $("llm").textContent = `LLM: ${h.llm.mode}${h.llm.ok ? "" : " (오류)"} · 문서 ${h.docs}조각 · STT ${h.stt ? "on" : "off"}`;
}

function renderToday(b) {
  const sec = (title, arr, fn) => arr.length ? `<div class="small muted" style="margin-top:8px">${title}</div>` + arr.map(fn).join("") : "";
  $("today").innerHTML =
    sec("집중할 일", b.focus, (f) => `<div class="item"><span class="t">★ ${esc(f)}</span></div>`) +
    sec("회의", b.meetings, (m) => `<div class="item"><span class="tag">${hhmm(m.at)}</span><span class="t">${esc(m.title)}</span>
        <button onclick="startFrom('${esc(m.title)}')">회의 시작</button></div>`) +
    sec("회신 필요", b.needs_reply, (i) => `<div class="item"><span class="tag">${i.source}</span><span class="t">${esc(i.title)} <span class="muted">· ${esc(i.sender)}</span></span>
        <button onclick="draft('${i.id}')">답장 초안</button></div>`) +
    sec("할 일 (JIRA)", b.tasks, (t) => `<div class="item"><span class="tag">P${t.priority} · ${esc(t.meta.due || "")}</span><span class="t">${esc(t.title)}</span></div>`);
  const next = b.meetings[0];
  $("next-meeting").textContent = next ? `NEXT ${hhmm(next.at)} ${next.title}` : "";
}

async function wear() {
  userId = $("user").value;
  if (sock) sock.close();
  sock = new WebSocket(`${location.protocol === "https:" ? "wss" : "ws"}://${location.host}/ws/${userId}`);
  sock.onopen = () => { $("status").textContent = "착용 중"; $("status").classList.add("on"); };
  sock.onclose = () => { $("status").textContent = "연결 끊김"; $("status").classList.remove("on"); };
  sock.onmessage = (m) => {
    const ev = JSON.parse(m.data); toast(ev);
    if (ev.type === "meeting_reminder") speak(ev.title);
  };
  const b = await api(`/api/briefing/${userId}`);
  renderToday(b);
  hud("GOOD MORNING, " + b.user.name + "\n\n" + b.spoken + "\n\n" + b.focus.map((f) => "▸ " + f).join("\n"), 30000);
  speak(b.spoken);
  out(b.spoken);
}

async function ask(question) {
  if (!userId) return alert("먼저 안경을 착용하세요");
  if (!question) return;
  out("생각 중…");
  const r = await post("/api/ask", { user_id: userId, question, meeting_id: meetingId });
  hud(r.answer); speak(r.answer);
  out(r.answer + "\n\n— 출처 —\n" + r.sources.map((s) => `${s.doc} › ${s.heading} (${s.score})`).join("\n"));
}

window.draft = async (itemId) => {
  out("답장 초안 작성 중…");
  const r = await post("/api/reply-draft", { user_id: userId, item_id: itemId });
  out(`[${r.item.title}] 답장 초안\n\n${r.draft}\n\n— 참고 —\n` + r.sources.map((s) => s.doc + " › " + s.heading).join("\n"));
  hud("답장 초안이 준비되었습니다. 확인 후 전송하세요.", 6000);
};

window.startFrom = (title) => { $("mTitle").value = title; startMeeting(); };
async function startMeeting() {
  if (!userId) return alert("먼저 안경을 착용하세요");
  const r = await post("/api/meetings", { user_id: userId, title: $("mTitle").value || "회의" });
  meetingId = r.id;
  $("meeting-title").textContent = r.title; $("meeting-count").textContent = "";
  $("meeting-bar").classList.remove("hidden");
  $("utter").disabled = false; $("mEnd").disabled = false; $("mStart").disabled = true;
  hud("회의 기록을 시작합니다. 필요한 정보가 나오면 띄워드릴게요.", 5000);
}
async function addUtter() {
  const text = $("utter").value.trim();
  if (!text || !meetingId) return;
  $("utter").value = "";
  const r = await post(`/api/meetings/${meetingId}/segments`, { speaker: $("speaker").value || "참석자", text });
  $("meeting-count").textContent = `· ${r.count}개 발화`;
}
async function endMeeting() {
  out("회의록 작성 중…");
  const r = await post(`/api/meetings/${meetingId}/end`, {});
  out(r.minutes);
  hud("회의록이 작성되었습니다.", 6000); speak("회의록이 작성되었습니다.");
  meetingId = null;
  $("meeting-bar").classList.add("hidden");
  $("utter").disabled = true; $("mEnd").disabled = true; $("mStart").disabled = false;
}

// 누르고 말하기 → 서버의 로컬 STT
let rec = null, chunks = [];
async function micDown() {
  try {
    const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    rec = new MediaRecorder(stream); chunks = [];
    rec.ondataavailable = (e) => chunks.push(e.data);
    rec.onstop = async () => {
      stream.getTracks().forEach((t) => t.stop());
      const fd = new FormData(); fd.append("file", new Blob(chunks, { type: "audio/webm" }), "voice.webm");
      const r = await fetch("/api/stt", { method: "POST", body: fd });
      const j = await r.json();
      if (!r.ok) return out(j.detail);
      if (meetingId) { $("utter").value = j.text; addUtter(); } else { $("q").value = j.text; ask(j.text); }
    };
    rec.start(); $("mic").textContent = "⏺";
  } catch (e) { out("마이크 사용 불가: " + e.message); }
}
function micUp() { if (rec && rec.state === "recording") { rec.stop(); $("mic").textContent = "🎤"; } }

$("wear").onclick = () => wear().catch((e) => out(e.message));
$("askBtn").onclick = () => ask($("q").value.trim()).catch((e) => out(e.message));
$("q").onkeydown = (e) => { if (e.key === "Enter") $("askBtn").click(); };
$("mStart").onclick = () => startMeeting().catch((e) => out(e.message));
$("mEnd").onclick = () => endMeeting().catch((e) => out(e.message));
$("utter").onkeydown = (e) => { if (e.key === "Enter") addUtter().catch((e) => out(e.message)); };
$("mic").onmousedown = micDown; $("mic").onmouseup = micUp; $("mic").onmouseleave = micUp;
$("inject").onclick = async () => {
  if (!userId) return alert("먼저 안경을 착용하세요");
  await post("/api/demo/inject", { to: [userId], source: "mail", sender: "박리드", title: "[긴급] 결제 승인 실패율 상승",
    body: "방금 승인 실패율이 다시 올라가고 있습니다. 확인 부탁드립니다.", needs_reply: true });
};
$("camOn").onchange = async (e) => {
  const v = $("cam");
  if (e.target.checked) {
    try { v.srcObject = await navigator.mediaDevices.getUserMedia({ video: true }); }
    catch (err) { out("카메라 사용 불가: " + err.message); e.target.checked = false; }
  } else if (v.srcObject) { v.srcObject.getTracks().forEach((t) => t.stop()); v.srcObject = null; }
};

init().catch((e) => out("허브 연결 실패: " + e.message));
