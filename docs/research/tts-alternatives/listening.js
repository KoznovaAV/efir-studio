"use strict";

const el = (id) => document.getElementById(id);
const catalog = window.EFIR_VOICES;
if (!catalog) {
  el("empty").hidden = false;
} else {
  startStudy(catalog);
}

function startStudy(data) {
  const key = "efir-listening:" + data.id;
  let scores = {};
  let preferences = {};
  let savedCase = "";
  try {
    const stored = JSON.parse(localStorage.getItem(key) || "{}");
    scores = stored.scores || {};
    preferences = stored.preferences || {};
    savedCase = stored.case || "";
    for (const name of ["scope", "arm", "visibility", "transcribe"]) {
      if (stored[name] && Array.from(el(name).options).some((option) => option.value === stored[name])) {
        el(name).value = stored[name];
      }
    }
  } catch {
    el("save-status").textContent = "Браузер недоступен для автосохранения. Экспортируйте оценки перед закрытием.";
  }

  const groupKey = () => [el("scope").value, el("arm").value, el("case").value].join(":");
  const level = (name, value) => {
    const select = document.createElement("select");
    select.append(new Option("—", ""));
    for (let score = 1; score <= 5; score += 1) select.append(new Option(score, score));
    select.value = value || "";
    select.dataset.field = name;
    return select;
  };
  const label = (name, control) => {
    const wrapper = document.createElement("label");
    wrapper.append(document.createTextNode(name), control);
    return wrapper;
  };
  const field = (name, value, type) => {
    const input = document.createElement(type === "text" ? "textarea" : "input");
    input.dataset.field = name;
    if (type === "checkbox") {
      input.type = type;
      input.checked = Boolean(value);
    } else {
      input.rows = 2;
      input.value = value || "";
    }
    return input;
  };
  const titleFor = (sample, index) => el("visibility").value === "open" ?
    sample.label : "Вариант " + (index + 1);
  const answer = () => ({schema: 1, study: data.id, scores, preferences,
    case: el("case").value, scope: el("scope").value, arm: el("arm").value,
    visibility: el("visibility").value, transcribe: el("transcribe").value});

  function persist() {
    try {
      localStorage.setItem(key, JSON.stringify(answer()));
      el("save-status").textContent = "Оценки сохранены в этом браузере.";
    } catch {
      el("save-status").textContent = "Автосохранение недоступно. Экспортируйте оценки в JSON.";
    }
  }

  function matches(sample) {
    return sample.arm === el("arm").value &&
      (el("scope").value === "quick" ? sample.quick : sample.full);
  }

  function refreshCases(preferredCase) {
    const selected = data.cases.filter((item) => item.samples.some(matches));
    el("case").replaceChildren(...selected.map((item) => new Option(item.id + " · " + item.group, item.id)));
    if (selected.some((item) => item.id === preferredCase)) el("case").value = preferredCase;
    render();
  }

  function updateProgress() {
    const samples = data.cases.flatMap((item) => item.samples.filter(matches));
    const rated = samples.filter((sample) => {
      const rating = scores[sample.id];
      return rating && rating.natural && rating.diction && rating.expression;
    }).length;
    el("progress").textContent = "Оценено " + rated + " из " + samples.length + " записей.";
  }

  function render() {
    const selected = data.cases.find((item) => item.id === el("case").value);
    const options = el("case");
    const transcription = el("transcribe").value === "on";
    el("phrase").textContent = selected ?
      (transcription ? "Запишите услышанное, затем переключитесь на показ текста." : selected.text) :
      "В выбранном наборе нет записей.";
    el("prev").disabled = options.selectedIndex < 1;
    el("next").disabled = options.selectedIndex < 0 || options.selectedIndex === options.length - 1;
    el("samples").replaceChildren();
    el("preferred").replaceChildren(new Option("Нет выбора", ""));
    const variants = selected ? selected.samples.filter(matches) : [];
    variants.forEach((sample, index) => {
      const rating = scores[sample.id] || {};
      const card = document.createElement("article");
      card.className = "sample";
      const heading = document.createElement("h3");
      heading.textContent = titleFor(sample, index);
      const audio = document.createElement("audio");
      audio.controls = true;
      audio.preload = "none";
      audio.src = sample.file;
      audio.setAttribute("aria-label", heading.textContent);
      audio.addEventListener("play", () => {
        el("samples").querySelectorAll("audio").forEach((other) => {
          if (other !== audio) other.pause();
        });
      });
      const ratingFields = document.createElement("div");
      ratingFields.className = "ratings";
      ratingFields.append(label("Естественность", level("natural", rating.natural)),
        label("Дикция", level("diction", rating.diction)),
        label("Выразительность", level("expression", rating.expression)));
      card.append(heading, audio, ratingFields,
        label("Ошибка ударения", field("stress", rating.stress, "checkbox")),
        label("Дефект произношения", field("pronunciation", rating.pronunciation, "checkbox")),
        label("Критическая смысловая ошибка", field("critical", rating.critical, "checkbox")),
        label("Подача подходит для озвучки", field("ready", rating.ready, "checkbox")),
        label("Услышанный текст", field("transcript", rating.transcript, "text")),
        label("Комментарий и таймкод", field("notes", rating.notes, "text")));
      if (selected.id.startsWith("H")) {
        card.append(label("Услышанное ударение (например, з+амок)",
          field("heard_stress", rating.heard_stress, "text")));
      }
      card.addEventListener("input", (event) => {
        const target = event.target;
        const name = target.dataset.field;
        if (!name) return;
        scores[sample.id] = {...scores[sample.id], [name]: target.type === "checkbox" ? target.checked : target.value};
        persist();
        updateProgress();
      });
      el("samples").append(card);
      el("preferred").append(new Option(titleFor(sample, index), sample.id));
    });
    el("preferred").value = preferences[groupKey()] || "";
    updateProgress();
  }

  for (const name of ["scope", "arm"]) {
    el(name).addEventListener("change", () => { refreshCases(el("case").value); persist(); });
  }
  for (const name of ["case", "visibility", "transcribe"]) {
    el(name).addEventListener("change", () => { render(); persist(); });
  }
  for (const [id, offset] of [["prev", -1], ["next", 1]]) {
    el(id).addEventListener("click", () => {
      el("case").selectedIndex += offset;
      render();
      persist();
    });
  }
  el("preferred").addEventListener("change", () => {
    preferences[groupKey()] = el("preferred").value;
    persist();
  });
  el("export").addEventListener("click", () => {
    const url = URL.createObjectURL(new Blob([JSON.stringify(answer(), null, 2)], {type: "application/json"}));
    const link = document.createElement("a");
    link.href = url;
    link.download = "efir-voice-scores.json";
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 500);
  });
  el("import").addEventListener("change", async () => {
    const uploaded = el("import").files[0];
    if (!uploaded) return;
    try {
      const input = JSON.parse(await uploaded.text());
      if (input.schema !== 1 || input.study !== data.id || !input.scores || !input.preferences) {
        throw new Error("wrong study");
      }
      scores = {...scores, ...input.scores};
      preferences = {...preferences, ...input.preferences};
      render();
      persist();
    } catch {
      el("save-status").textContent = "Файл оценок относится к другому набору или повреждён.";
    } finally {
      el("import").value = "";
    }
  });
  el("study").hidden = false;
  refreshCases(savedCase);
}
