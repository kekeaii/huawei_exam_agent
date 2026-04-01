const state = {
  problems: [],
  currentProblem: null,
  chatMessages: [],
};

const problemList = document.getElementById("problemList");
const problemTitle = document.getElementById("problemTitle");
const problemMeta = document.getElementById("problemMeta");
const problemBody = document.getElementById("problemBody");
const sourceLink = document.getElementById("sourceLink");
const codeEditor = document.getElementById("codeEditor");
const languageSelect = document.getElementById("languageSelect");
const judgeResult = document.getElementById("judgeResult");
const chatMessages = document.getElementById("chatMessages");
const chatInput = document.getElementById("chatInput");
const difficultyFilter = document.getElementById("difficultyFilter");

async function request(url, options = {}) {
  const response = await fetch(url, {
    headers: { "Content-Type": "application/json" },
    ...options,
  });
  const data = await response.json();
  if (!response.ok) {
    throw new Error(data.error || "request failed");
  }
  return data;
}

function renderProblems() {
  problemList.innerHTML = "";
  for (const problem of state.problems) {
    const button = document.createElement("button");
    button.className = "problem-item" + (state.currentProblem?.id === problem.id ? " active" : "");
    button.innerHTML = `
      <p class="small">${problem.id} · ${problem.difficulty}</p>
      <h4>${problem.title}</h4>
      <p class="tags">${problem.topics.join(" / ")}</p>
    `;
    button.addEventListener("click", () => selectProblem(problem.id));
    problemList.appendChild(button);
  }
}

function renderProblem() {
  const p = state.currentProblem;
  if (!p) {
    problemTitle.textContent = "Huawei Exam Agent";
    problemMeta.textContent = "请选择一道题";
    problemBody.innerHTML = "";
    return;
  }
  problemTitle.textContent = `${p.id} · ${p.title}`;
  problemMeta.textContent = `${p.difficulty} · ${p.topics.join(" / ")} · ${p.source_name}`;
  sourceLink.href = p.source_url;
  sourceLink.textContent = "打开牛客来源";
  problemBody.innerHTML = `
    <h4>题目描述</h4>
    <p>${p.prompt}</p>
    <h4>输入描述</h4>
    <p>${p.input_format}</p>
    <h4>输出描述</h4>
    <p>${p.output_format}</p>
    <h4>约束提示</h4>
    <p>${p.constraints}</p>
    <h4>示例</h4>
    ${p.examples.map((item) => `<pre>输入:\n${item.input}\n输出:\n${item.output}\n说明:\n${item.explanation}</pre>`).join("")}
    <h4>训练提醒</h4>
    <p>${p.note}</p>
  `;
  const starter = p.starter_code?.[languageSelect.value] || "";
  codeEditor.value = starter;
  judgeResult.className = "judge-result empty";
  judgeResult.textContent = "提交后显示判题与讲评";
}

function renderChat() {
  chatMessages.innerHTML = "";
  for (const item of state.chatMessages) {
    const node = document.createElement("div");
    node.className = `message ${item.role}`;
    node.textContent = item.content;
    chatMessages.appendChild(node);
  }
  chatMessages.scrollTop = chatMessages.scrollHeight;
}

async function loadProblems() {
  const difficulty = difficultyFilter.value;
  const query = difficulty ? `?difficulty=${encodeURIComponent(difficulty)}` : "";
  const data = await request(`/api/problems${query}`);
  state.problems = data.problems;
  if (!state.currentProblem && state.problems.length) {
    state.currentProblem = state.problems[0];
  }
  renderProblems();
  renderProblem();
}

async function selectProblem(problemId) {
  const data = await request(`/api/problems/${problemId}`);
  state.currentProblem = data.problem;
  state.chatMessages = [];
  renderProblems();
  renderProblem();
  renderChat();
}

async function submitCode() {
  if (!state.currentProblem) return;
  judgeResult.className = "judge-result";
  judgeResult.textContent = "LLM 判题中...";
  try {
    const data = await request("/api/submit", {
      method: "POST",
      body: JSON.stringify({
        problem_id: state.currentProblem.id,
        language: languageSelect.value,
        code: codeEditor.value,
      }),
    });
    const result = data.result;
    judgeResult.className = `judge-result ${String(result.verdict || "").toLowerCase()}`;
    judgeResult.textContent = [
      `Verdict: ${result.verdict}`,
      `Summary: ${result.summary}`,
      "",
      "Mistakes:",
      ...(result.mistakes || []).map((item) => `- ${item}`),
      "",
      "Improvements:",
      ...(result.improvements || []).map((item) => `- ${item}`),
      "",
      `Confidence: ${result.confidence}`,
      `Model: ${result.model || ""}`,
    ].join("\n");
  } catch (error) {
    judgeResult.className = "judge-result error";
    judgeResult.textContent = `提交失败: ${error.message}`;
  }
}

async function sendChat() {
  if (!state.currentProblem || !chatInput.value.trim()) return;
  state.chatMessages.push({ role: "user", content: chatInput.value.trim() });
  renderChat();
  const outgoing = [...state.chatMessages];
  const text = chatInput.value.trim();
  chatInput.value = "";
  try {
    const data = await request("/api/chat", {
      method: "POST",
      body: JSON.stringify({
        problem_id: state.currentProblem.id,
        language: languageSelect.value,
        code: codeEditor.value,
        messages: outgoing,
      }),
    });
    state.chatMessages.push({ role: "assistant", content: data.reply });
  } catch (error) {
    state.chatMessages.push({ role: "assistant", content: `请求失败: ${error.message}` });
  }
  renderChat();
}

async function randomChallenge() {
  const data = await request("/api/challenge", {
    method: "POST",
    body: JSON.stringify({ count: 3, difficulty: difficultyFilter.value || null }),
  });
  state.problems = data.problems;
  state.currentProblem = state.problems[0] || null;
  state.chatMessages = [];
  renderProblems();
  renderProblem();
  renderChat();
}

document.getElementById("submitButton").addEventListener("click", submitCode);
document.getElementById("sendChat").addEventListener("click", sendChat);
document.getElementById("refreshProblems").addEventListener("click", loadProblems);
document.getElementById("randomChallenge").addEventListener("click", randomChallenge);
document.getElementById("clearChat").addEventListener("click", () => {
  state.chatMessages = [];
  renderChat();
});
languageSelect.addEventListener("change", renderProblem);
difficultyFilter.addEventListener("change", loadProblems);

loadProblems().catch((error) => {
  judgeResult.className = "judge-result error";
  judgeResult.textContent = `初始化失败: ${error.message}`;
});
